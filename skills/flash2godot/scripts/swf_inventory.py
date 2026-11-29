#!/usr/bin/env python3
"""Inventory a SWF file with the Python standard library, without executing anything.

Reads FWS (plain), CWS (zlib) and ZWS (LZMA) files and prints one JSON object: version,
text encoding, stage size in pixels (twips / 20), frame rate and count, tag counts by name
(main timeline and sprites), the document class (SymbolClass id 0), SymbolClass, ExportAssets
and ImportAssets names, DefineSound entries (raw format byte; effective format, rate, bits and
channels; sample count; for MP3 SeekSamples, then data_bytes and sha256 of the MPEG frames
after it, the bytes to copy out), sound stream heads per timeline (MP3 LatencySeek, blocks up
to the next head), video streams, font definitions (DefineFont to DefineFont4, one row each,
with the name and info records that share their ID; unmatched records listed apart), DoABC/DoABC2
blocks, AVM1 action counts, and FileAttributes.

AVM1 code is counted in every container this script reads: DoAction and DoInitAction tags,
button actions (DefineButton, DefineButton2) and clip event actions (PlaceObject2,
PlaceObject3), on the main timeline and in sprites. avm1.containers_read names them; a handler
counts when its action list holds an action; avm1.unread counts button and clip tags that could
not be read to their end (each also has a problem): treat those as unknown, not as empty. Zero
counts say nothing about containers that are not listed.

Bytecode is parsed as data only. The DoABC string pool and the AVM1 action strings
(ConstantPool, Push, GetURL) are scanned for URLs and file-like names, marked "heuristic":
names built at run time are missed and some matches are dead code. Use this as a second,
independent reader next to your decompiler.

SWF 5 and earlier name no code page: their strings are read as --legacy-encoding (default
latin-1, which keeps every byte; text_encoding.assumed is then true). A string that does not
decode is printed with \\x escapes and reported.

Lists are capped at --max-items (default 20; each carries its full "count" and "truncated"),
and strings over 200 characters are shortened. For everything in full: --max-items 0

Exit codes: 0 parsed, no problem in the fields read (most tag bodies are only counted); 1 parsed
with problems (the first 50 in "problems", all counted in "problem_count", offsets in the
uncompressed file; JSON still printed), also when the stream does not decompress or its LZMA
decoder needs more than --max-lzma-memory; 2 usage error, no JSON (missing or non-regular file,
not a SWF, file or declared size over --max-bytes, bad option or code page).
"""
import argparse
import hashlib
import json
import lzma
import os
import re
import struct
import sys
import zlib
from collections import Counter

_TAGS = """0 End 1 ShowFrame 2 DefineShape 4 PlaceObject 5 RemoveObject 6 DefineBits 7 DefineButton
8 JPEGTables 9 SetBackgroundColor 10 DefineFont 11 DefineText 12 DoAction 13 DefineFontInfo 14 DefineSound
15 StartSound 17 DefineButtonSound 18 SoundStreamHead 19 SoundStreamBlock 20 DefineBitsLossless
21 DefineBitsJPEG2 22 DefineShape2 23 DefineButtonCxform 24 Protect 26 PlaceObject2 28 RemoveObject2
32 DefineShape3 33 DefineText2 34 DefineButton2 35 DefineBitsJPEG3 36 DefineBitsLossless2 37 DefineEditText
39 DefineSprite 41 ProductInfo 43 FrameLabel 45 SoundStreamHead2 46 DefineMorphShape 48 DefineFont2
56 ExportAssets 57 ImportAssets 58 EnableDebugger 59 DoInitAction 60 DefineVideoStream 61 VideoFrame
62 DefineFontInfo2 63 DebugID 64 EnableDebugger2 65 ScriptLimits 66 SetTabIndex 69 FileAttributes
70 PlaceObject3 71 ImportAssets2 72 DoABC 73 DefineFontAlignZones 74 CSMTextSettings 75 DefineFont3
76 SymbolClass 77 Metadata 78 DefineScalingGrid 82 DoABC2 83 DefineShape4 84 DefineMorphShape2
86 DefineSceneAndFrameLabelData 87 DefineBinaryData 88 DefineFontName 89 StartSound2 90 DefineBitsJPEG4
91 DefineFont4 93 EnableTelemetry 94 PlaceObject4"""
TAGS = {int(code): name for code, name in zip(*[iter(_TAGS.split())] * 2)}
EXACT = {9, 56, 57, 60, 69, 71, 76}  # tags read field by field to their last byte
SOUND_FORMATS = {0: "pcm-native-endian", 1: "adpcm", 2: "mp3", 3: "pcm-little-endian",
                 4: "nellymoser-16khz", 5: "nellymoser-8khz", 6: "nellymoser", 11: "speex"}
SOUND_RATES = (5512.5, 11025, 22050, 44100)
FIXED_RATES = {4: 16000, 5: 8000, 11: 16000}  # Nellymoser 16 kHz, 8 kHz and Speex ignore the rate bits
MONO, CODECS = {4, 5, 6, 11}, {1, 2, 4, 5, 6, 11}  # Nellymoser and Speex are mono; all but PCM decode to 16 bits
VIDEO_CODECS = {2: "sorenson-h263", 3: "screen-video", 4: "vp6", 5: "vp6-alpha", 6: "screen-video-2"}
PUSH_SIZES = {1: 4, 2: 0, 3: 0, 4: 1, 5: 1, 6: 8, 7: 4, 8: 1, 9: 2}
FILTER_SIZES = {0: 23, 1: 9, 2: 15, 3: 27, 6: 80}  # DropShadow, Blur, Glow, Bevel, ColorMatrix: bytes after the ID
AVM1_READ = ["DoAction", "DoInitAction", "DefineButton", "DefineButton2", "PlaceObject2", "PlaceObject3"]
AVM1_COUNTS = ("DoAction", "DoInitAction", "do_action_bytes", "button_handlers", "button_handler_bytes",
               "buttons_with_handlers", "clip_handlers", "clip_handler_bytes", "clips_with_handlers", "unread")
URL = re.compile(r"(?i)\b(?:https?|rtmp[a-z]?|ftp|file)://[^\s\"'<>\\]+")
FILE_LIKE = re.compile(r"(?i)^[\w./\-]{1,200}\.(?:swf|xml|mp3|wav|flv|f4v|mp4|png|jpe?g|gif|json|txt|"
                       r"php|aspx?|css|ttf|otf|fnt|pex|atf)$")
CLIP, MAX_PROBLEMS = 200, 50


class SwfError(Exception):
    """A malformed SWF; args are the problems found so far."""


class Reader:
    """Bounds-checked little-endian reader; .bad counts strings that did not decode."""

    def __init__(self, data, encoding="utf-8"):
        self.data, self.encoding, self.pos, self.bad = data, encoding, 0, 0

    def left(self): return len(self.data) - self.pos

    def take(self, n):
        if n < 0 or n > self.left():
            raise SwfError(f"read past end at byte {self.pos} of the tag")
        self.pos += n
        return self.data[self.pos - n:self.pos]

    def u8(self): return self.take(1)[0]
    def u16(self): return struct.unpack("<H", self.take(2))[0]
    def s16(self): return struct.unpack("<h", self.take(2))[0]
    def u32(self): return struct.unpack("<I", self.take(4))[0]
    def rest(self): return self.take(self.left())

    def text(self, n, strip_nul=True):
        raw = self.take(n)
        try:
            value = raw.decode(self.encoding)
        except UnicodeDecodeError:
            self.bad, value = self.bad + 1, raw.decode(self.encoding, "backslashreplace")
        return value.rstrip("\0") if strip_nul else value  # SWF names often carry a trailing NUL

    def cstr(self):
        end = self.data.find(b"\0", self.pos)
        if end < 0:
            raise SwfError(f"unterminated string at byte {self.pos} of the tag")
        value, self.pos = self.text(end - self.pos), end + 1
        return value

    def varint(self, u30=True):  # ABC u30, u32 or s32: at most five bytes; the player reads no further
        value = 0
        for shift in range(0, 35, 7):
            byte = self.u8()
            value |= (byte & 0x7F) << shift
            if byte < 0x80:
                break
        if u30 and value >> 30:
            raise SwfError(f"u30 value {value} out of range before byte {self.pos} of the ABC")
        return value & 0xFFFFFFFF


def decompress(raw, max_bytes, lzma_memory):
    """Return the declared length, the body after the 8-byte header, and notes on the framing."""
    if len(raw) < 8 or raw[:3] not in (b"FWS", b"CWS", b"ZWS"):
        raise ValueError("not a SWF (signature is not FWS, CWS or ZWS)")
    sig, version, length = raw[:3], raw[3], struct.unpack_from("<I", raw, 4)[0]
    if not 8 <= length <= max_bytes:
        raise ValueError(f"declared size {length} is under 8 bytes or over --max-bytes {max_bytes}")
    expected, minimum = length - 8, {b"FWS": 1, b"CWS": 6, b"ZWS": 13}[sig]
    notes = [f"{sig.decode()} needs SWF {minimum} or later, header says {version}"] if version < minimum else []
    try:
        if sig == b"FWS":
            body, dec = raw[8:], None
        elif sig == b"CWS":
            dec = zlib.decompressobj()
            body = dec.decompress(raw[8:], expected + 1)
        else:  # ZWS: UI32 compressed size, 5 LZMA property bytes, LZMA stream
            if len(raw) < 17:
                raise SwfError("ZWS header truncated")
            packed = struct.unpack_from("<I", raw, 8)[0]
            if packed != len(raw) - 17:
                notes.append(f"ZWS compressed size field says {packed}, file holds {len(raw) - 17}")
            # LZMA-alone header with "size unknown", so a stream that runs past the declared size shows
            dec = lzma.LZMADecompressor(lzma.FORMAT_ALONE, memlimit=lzma_memory)  # dictionary, not output
            body = dec.decompress(raw[12:17] + b"\xff" * 8 + raw[17:], expected + 1)
    except (zlib.error, lzma.LZMAError, EOFError) as error:
        raise SwfError(f"decompression failed: {error}")
    if len(body) > expected:
        notes.append(f"{'file' if dec is None else 'compressed stream'} holds more than the declared {length} bytes")
        body = body[:expected]
    elif sig == b"CWS" and len(body) == expected and not dec.eof:
        notes.append("zlib stream has no end (checksum missing or stream cut)")
    if dec is not None and dec.eof and dec.unused_data:
        notes.append(f"bytes after the compressed stream: {len(dec.unused_data)}")
    return length, body, notes


class Bits:
    """Big-endian bit fields taken from a Reader a byte at a time, so it ends byte-aligned."""

    def __init__(self, r): self.r, self.byte, self.held = r, 0, 0

    def ub(self, n):
        value = 0
        for _ in range(n):
            if not self.held:
                self.byte, self.held = self.r.u8(), 8
            self.held -= 1
            value = value << 1 | self.byte >> self.held & 1
        return value


def skip_matrix(r):  # MATRIX: optional scale and rotate pairs, then the translate pair, each with its bit width
    bits = Bits(r)
    for _ in range(2):
        if bits.ub(1):
            bits.ub(2 * bits.ub(5))
    bits.ub(2 * bits.ub(5))


def skip_cxform_alpha(r):  # CXFORMWITHALPHA: HasAddTerms, HasMultTerms, Nbits, then four terms per set
    bits = Bits(r)
    sets = bits.ub(1) + bits.ub(1)
    bits.ub(4 * sets * bits.ub(4))


def skip_filters(r):  # FILTERLIST; an unknown filter ID leaves the rest of the tag unreadable
    for _ in range(r.u8()):
        fid = r.u8()
        if fid in FILTER_SIZES:
            r.take(FILTER_SIZES[fid])
        elif fid in (4, 7):  # GradientGlow, GradientBevel: colours and ratios, then fixed fields
            r.take(5 * r.u8() + 19)
        elif fid == 5:  # Convolution: a MatrixX by MatrixY matrix of floats
            r.take(13 + 4 * r.u8() * r.u8())
        else:
            raise SwfError(f"unknown filter ID {fid}; the fields after it cannot be read")


def rect(data):  # UB[5] Nbits, then Xmin, Xmax, Ymin, Ymax as SB[Nbits], padded to a byte
    nbits = data[0] >> 3 if data else 0
    nbytes = (5 + 4 * nbits + 7) // 8
    if len(data) < nbytes + 4:
        raise SwfError("header truncated (stage RECT, frame rate and count)")
    bits = int.from_bytes(data[:nbytes], "big") >> (nbytes * 8 - 5 - 4 * nbits)
    values = [bits >> (nbits * (3 - i)) & ((1 << nbits) - 1) for i in range(4)]
    return [v - (1 << nbits) if nbits and v >> (nbits - 1) else v for v in values], nbytes


def abc_strings(r):
    """Yield the ABC string pool; length-prefixed UTF-8, kept as is (a NUL is data)."""
    r.take(4)  # minor and major version
    for _ in range(2):  # int and uint pools: u30 count, then 32-bit variable-length values
        for _ in range(max(r.varint() - 1, 0)):
            r.varint(u30=False)
    r.take(8 * max(r.varint() - 1, 0))  # double pool
    for _ in range(max(r.varint() - 1, 0)):
        yield r.text(r.varint(), strip_nul=False)


def avm1_strings(r):
    while r.left():
        op = r.u8()
        if op == 0:
            break
        if op < 0x80:
            continue
        a = Reader(r.take(r.u16()), r.encoding)
        try:
            if op == 0x88:  # ConstantPool
                yield from [a.cstr() for _ in range(a.u16())]
            elif op == 0x83:  # GetURL: url, target
                yield from [a.cstr(), a.cstr()]
            elif op == 0x96:  # Push: typed values
                while a.left():
                    kind = a.u8()
                    if kind == 0:
                        yield a.cstr()
                    else:
                        a.take(PUSH_SIZES.get(kind, a.left()))
        finally:
            r.bad += a.bad


def sound_format(flags):
    fmt = flags >> 4
    return {"format": SOUND_FORMATS.get(fmt, f"unknown-{fmt}"), "flags": flags,
            "rate": FIXED_RATES.get(fmt, SOUND_RATES[(flags >> 2) & 3]),
            "bits": 16 if flags & 2 or fmt in CODECS else 8, "stereo": bool(flags & 1) and fmt not in MONO}


class Inventory:
    def __init__(self, version, legacy, limit):
        self.version, self.enc, self.limit = version, ("utf-8" if version >= 6 else legacy), limit
        self.info, self.problems, self.problem_count, self.document_class = {}, [], 0, None
        self.counts = {"main": Counter(), "sprites": Counter()}
        self.lists = {k: [] for k in ("symbol_classes", "exports", "imports", "sounds", "sound_streams",
                                      "video_streams", "fonts", "abc")}  # fonts: every definition, capped on output
        self.totals, self.avm1, self.heads = Counter(), dict.fromkeys(AVM1_COUNTS, 0), {}
        self.font_ids, self.font_meta = set(), []
        self.urls, self.files = set(), set()

    def problem(self, text):
        self.problem_count += 1
        if len(self.problems) < MAX_PROBLEMS:
            self.problems.append(text)

    def add(self, key, item):  # in preview mode keep only the first --max-items records
        self.totals[key] += 1
        if not self.limit or len(self.lists[key]) < self.limit:
            self.lists[key].append(item)
        return item

    def si16(self, r, missing):  # a required SI16; None and a problem when the tag ends first
        if r.left() >= 2:
            return r.s16()
        self.problem(missing)

    def scan(self, strings):
        for s in strings:
            self.urls.update(URL.findall(s))
            if FILE_LIKE.match(s):
                self.files.add(s)

    def handler(self, kind, r, actions):  # one button or clip event handler; counted when it holds an action
        if not actions or actions[0] == 0:
            return False
        self.avm1[f"{kind}_handlers"] += 1
        self.avm1[f"{kind}_handler_bytes"] += len(actions)
        a = Reader(actions, self.enc)
        try:
            self.scan(avm1_strings(a))
        finally:
            r.bad += a.bad
        return True

    def button(self, code, r):
        r.u16()  # button ID
        found = False
        if code == 7:  # BUTTONRECORDs up to CharacterEndFlag, then one action list
            while (flags := r.u8()):
                if flags & 0x30:  # filter and blend flags: readers disagree whether DefineButton has those fields
                    raise SwfError("DefineButton record sets the filter or blend-mode flag; its actions are not read")
                r.take(4)  # character ID, depth
                skip_matrix(r)
            found = self.handler("button", r, r.rest())
        else:  # DefineButton2: ActionOffset, counted from its own first byte, leads to the BUTTONCONDACTIONs
            r.u8()  # TrackAsMenu
            offset = r.u16()
            if offset:
                r.take(offset - 2)
            while offset:  # each CondActionSize counts from its own first byte; 0 marks the last record
                size = r.u16()
                record = r.take(size - 2) if size else r.rest()
                if len(record) < 2:
                    raise SwfError(f"BUTTONCONDACTION of {len(record) + 2} bytes has no conditions")
                found = self.handler("button", r, record[2:]) or found
                offset = size
        self.avm1["buttons_with_handlers"] += found

    def place(self, code, r):
        flags, more = r.u8(), (r.u8() if code == 70 else 0)
        r.u16()  # depth; a header cut before it leaves the clip actions unknown (counted as unread)
        if not flags & 0x80:  # PlaceFlagHasClipActions clear: nothing more to read
            return
        if more & 0x10 and not more & 0x08:  # HasImage alone: readers disagree whether a ClassName follows
            raise SwfError("PlaceObject3 sets HasImage without HasClassName; its clip actions are not read")
        if more & 0x08:
            r.cstr()  # PlaceObject3 ClassName
        if flags & 0x02:
            r.u16()  # character ID
        if flags & 0x04:
            skip_matrix(r)
        if flags & 0x08:
            skip_cxform_alpha(r)
        r.take(2 * bool(flags & 0x10))  # ratio
        if flags & 0x20:
            r.cstr()  # instance name
        r.take(2 * bool(flags & 0x40))  # clip depth
        if more & 0x01:
            skip_filters(r)
        r.take(bool(more & 0x02) + bool(more & 0x04) + bool(more & 0x20) + 4 * bool(more & 0x40))
        width = 4 if self.version >= 6 else 2  # CLIPEVENTFLAGS: 16 bits in SWF 5, 32 bits from SWF 6
        r.take(2 + width)  # reserved, AllEventFlags
        found = False
        while True:
            events = r.take(width)
            if not any(events):
                break  # ClipActionEndFlag
            record = r.take(r.u32())
            if width == 4 and events[2] & 0x02:  # ClipEventKeyPress: a key code precedes the actions
                record = record[1:]
            found = self.handler("clip", r, record) or found
        self.avm1["clips_with_handlers"] += found

    def tag(self, code, r, timeline, where):
        add = self.add
        if code == 69:
            f = r.u32()
            self.info["file_attributes"] = {"actionscript3": bool(f & 8), "use_network": bool(f & 1), "use_gpu": bool(f & 32)}
        elif code == 9:
            self.info["background_color"] = "#" + r.take(3).hex()
        elif code == 76:
            if timeline:
                self.problem(f"SymbolClass {where} belongs on the main timeline")
            for _ in range(r.u16()):
                item = add("symbol_classes", {"id": r.u16(), "name": r.cstr()})
                if item["id"] == 0 and not timeline and self.document_class is not None:
                    self.problem(f"document class bound again {where} to {item['name']!r}; kept {self.document_class!r}")
                elif item["id"] == 0 and not timeline:
                    self.document_class = item["name"]
        elif code in (56, 57, 71):
            url = None if code == 56 else r.cstr()
            r.take(2 if code == 71 else 0)
            for _ in range(r.u16()):
                item = {"id": r.u16(), "name": r.cstr()}
                add("exports", item) if code == 56 else add("imports", dict(item, url=url))
        elif code == 14:
            sid, flags, samples = r.u16(), r.u8(), r.u32()
            item, mp3 = {"id": sid, **sound_format(flags), "sample_count": samples}, flags >> 4 == 2
            if mp3:  # MP3SOUNDDATA: SI16 SeekSamples, then MPEG frames
                item["seek_samples"] = self.si16(r, f"MP3 DefineSound {sid} {where} has no SeekSamples")
            data = r.rest()
            item.update(seconds=round(samples / item["rate"], 4), data_bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
            if mp3:
                item["mp3_frame_sync"] = len(data) >= 2 and data[0] == 0xFF and data[1] & 0xE0 == 0xE0
                if (samples or data) and not item["mp3_frame_sync"]:
                    self.problem(f"MP3 DefineSound {sid} {where} does not start with a frame sync")
            add("sounds", item)
        elif code in (18, 45):
            r.u8()  # playback format, advisory
            flags, per_block = r.u8(), r.u16()
            item = {"timeline": timeline, "tag": TAGS[code], **sound_format(flags), "samples_per_block": per_block}
            if flags >> 4 == 2:
                item["latency_seek"] = self.si16(r, f"MP3 {TAGS[code]} {where} has no LatencySeek")
            item["blocks"] = 0
            self.heads[timeline] = add("sound_streams", item)
        elif code == 19:
            if timeline in self.heads:
                self.heads[timeline]["blocks"] += 1
            else:
                self.problem(f"SoundStreamBlock {where} comes before any SoundStreamHead")
        elif code == 60:
            item = dict(zip(("id", "frames", "width", "height"), struct.unpack("<4H", r.take(8))))
            add("video_streams", dict(item, codec=VIDEO_CODECS.get(r.take(2)[1], "unknown")))
        elif code in (10, 48, 75, 91):  # font definitions; one row each, all kept, capped on output
            fid = r.u16()
            if code == 10:  # no name or style of its own: DefineFontInfo supplies them
                item = {"id": fid, "tag": TAGS[code], "name": None, "bold": None, "italic": None,
                        "glyphs": r.u16() // 2 if r.left() >= 2 else 0}  # the first glyph offset / 2
            else:
                flags = r.u8()
                item = {"id": fid, "tag": TAGS[code], "bold": bool(flags & 1), "italic": bool(flags & 2)}
                if code == 91:
                    item.update(name=r.cstr(), has_font_data=bool(flags & 4))
                else:
                    r.u8()  # language code
                    item.update(name=r.text(r.u8()), glyphs=r.u16())
            if fid in self.font_ids:
                self.problem(f"{TAGS[code]} {where} defines font ID {fid} again; its name and info records match the first")
            self.font_ids.add(fid)
            self.lists["fonts"].append(dict(item, metadata=[]))
        elif code in (13, 62, 88):  # name and info records, matched to their definition by ID at the end
            fid = r.u16()
            item = {"id": fid, "tag": TAGS[code], "name": r.cstr() if code == 88 else r.text(r.u8())}
            if code != 88:
                flags = r.u8()
                item.update(bold=bool(flags & 2), italic=bool(flags & 4))
            self.font_meta.append(item)
        elif code in (72, 82):
            flags, name = (r.u32(), r.cstr()) if code == 82 else (None, None)
            abc = r.rest()
            minor, major = struct.unpack_from("<HH", abc) if len(abc) >= 4 else (0, 0)
            add("abc", {"tag": TAGS[code], "name": name, "flags": flags, "abc_bytes": len(abc),
                        "abc_version": f"{major}.{minor}", "sha256": hashlib.sha256(abc).hexdigest()})
            pool = Reader(abc)
            try:
                self.scan(abc_strings(pool))
            finally:
                r.bad += pool.bad
        elif code in (12, 59):
            r.take(2 if code == 59 else 0)  # DoInitAction starts with a sprite id
            self.avm1[TAGS[code]] += 1
            self.avm1["do_action_bytes"] += r.left()
            self.scan(avm1_strings(r))
        elif code in (7, 34, 26, 70):  # button actions and clip event actions
            try:
                (self.button if code in (7, 34) else self.place)(code, r)
            except (SwfError, struct.error, IndexError):
                self.avm1["unread"] += 1
                raise

    def walk(self, data, base, timeline=0, declared=0, in_sprite=False):
        r, frames = Reader(data), 0
        while r.left():
            where = f"at offset {base + r.pos} (timeline {timeline})"
            try:
                header = r.u16()
                code, size = header >> 6, header & 0x3F
                body = r.take(r.u32() if size == 0x3F else size)
            except SwfError:
                self.problem(f"tag {where} overruns its container")
                return
            name = TAGS.get(code, f"Unknown{code}")
            self.counts["sprites" if in_sprite else "main"][name] += 1
            frames += code == 1
            tag = Reader(body, self.enc)
            try:
                if code == 39 and in_sprite:
                    self.problem(f"DefineSprite nested in sprite {timeline} {where}; skipped")
                elif code == 39:
                    sprite, sprite_frames = tag.u16(), tag.u16()
                    self.walk(tag.rest(), base + r.pos - len(body) + 4, sprite, sprite_frames, True)
                else:
                    self.tag(code, tag, timeline, where)
                    if code in EXACT and tag.left():
                        self.problem(f"{name} {where}: unread bytes after its fields: {tag.left()}")
            except (SwfError, struct.error, IndexError) as error:
                self.problem(f"{name} {where}: {error}")
            if tag.bad:
                self.problem(f"{name} {where}: strings that do not decode (printed with \\x escapes): {tag.bad}")
            if code == 0:
                if body or r.left():
                    self.problem(f"End {where}: bytes inside: {len(body)}, after it: {r.left()}")
                break
        else:
            self.problem(f"timeline {timeline} has no End tag")
        if frames != declared:
            self.problem(f"timeline {timeline} has {frames} ShowFrame tags, header declares {declared}")


def clip(value):  # preview mode: shorten long strings anywhere in the output
    if isinstance(value, (dict, list)):
        return {k: clip(v) for k, v in value.items()} if isinstance(value, dict) else [clip(v) for v in value]
    return f"{value[:CLIP]}...[{len(value)} characters]" if isinstance(value, str) and len(value) > CLIP else value


def inventory(path, max_bytes, lzma_memory, limit, legacy):
    if os.path.exists(path) and not os.path.isfile(path):
        raise ValueError(f"{path} is not a regular file")
    with open(path, "rb") as handle:
        raw = handle.read(max_bytes + 1)  # never more than the cap
    if len(raw) > max_bytes:
        raise ValueError(f"file is larger than --max-bytes {max_bytes}")
    length, body, notes = decompress(raw, max_bytes, lzma_memory)
    inv = Inventory(raw[3], legacy or "latin-1", limit)
    for note in notes + ([f"file or stream holds {len(body) + 8} of the {length} declared bytes"]
                         if len(body) + 8 != length else []):
        inv.problem(note)
    try:
        (x0, x1, y0, y1), pos = rect(body)
    except SwfError as error:
        raise SwfError(*inv.problems, str(error))
    rate, frames = struct.unpack_from("<HH", body, pos)
    inv.walk(body[pos + 4:], 8 + pos + 4, 0, frames)
    first, unmatched = {}, []
    for row in inv.lists["fonts"]:
        first.setdefault(row["id"], row)
    for meta in inv.font_meta:  # a name or info record joins the first definition with its ID
        row = first.get(meta["id"])
        if row is None:
            unmatched.append(meta)
            continue
        row["metadata"].append({k: v for k, v in meta.items() if k != "id"})
        if row["tag"] == "DefineFont" and row["name"] is None and "bold" in meta:
            row.update(name=meta["name"], bold=meta["bold"], italic=meta["italic"])
    inv.totals["fonts"] = len(inv.lists["fonts"])  # definitions only, counted before the display cap
    capped = lambda items, count: {"count": count, "items": items[:limit] if limit else items,
                                   "truncated": bool(limit) and count > limit}
    out = {"path": path, "file_bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
           "signature": raw[:3].decode(), "version": raw[3], "uncompressed_bytes": len(body) + 8,
           "text_encoding": {"name": inv.enc, "assumed": raw[3] < 6 and not legacy},
           "stage": {"width": (x1 - x0) / 20, "height": (y1 - y0) / 20, "twips": [x0, x1, y0, y1]},
           "frame_rate": rate / 256, "frame_count": frames, **inv.info,
           "tag_counts": {k: dict(sorted(v.items())) for k, v in inv.counts.items()},
           "document_class": inv.document_class}
    out.update({key: capped(items, inv.totals[key]) for key, items in inv.lists.items()})
    out["font_metadata_unmatched"] = capped(unmatched, len(unmatched))
    out["avm1"] = {"containers_read": AVM1_READ, **inv.avm1}
    out["heuristic_strings"] = {
        "heuristic": True, "note": "string-pool scan only; names built at run time are missed",
        "urls": capped(sorted(inv.urls), len(inv.urls)), "file_like": capped(sorted(inv.files), len(inv.files))}
    out.update(problems=inv.problems, problem_count=inv.problem_count)
    return clip(out) if limit else out


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("swf", help="path to a .swf file (opened read-only)")
    parser.add_argument("--max-items", type=int, default=20, help="cap per list; 0 = no cap and full strings (default 20)")
    parser.add_argument("--max-bytes", type=int, default=1 << 30,
                        help="refuse larger files and declared sizes (default 1 GiB)")
    parser.add_argument("--max-lzma-memory", type=int, default=256 << 20,
                        help="ZWS decoder memory budget, mostly the LZMA dictionary (default 256 MiB)")
    parser.add_argument("--legacy-encoding", help="code page of SWF 5 and earlier, e.g. cp1252 or shift_jis (default latin-1, assumed)")
    args = parser.parse_args()
    if args.max_items < 0 or args.max_bytes < 8 or args.max_lzma_memory < 1:
        parser.error("--max-items must be 0 or more, --max-bytes at least 8, --max-lzma-memory positive")
    try:
        args.legacy_encoding and bytes(range(128, 256)).decode(args.legacy_encoding, "backslashreplace")
    except (LookupError, UnicodeError):  # unknown, or not bytes-to-text (base64_codec, idna)
        parser.error(f"--legacy-encoding {args.legacy_encoding} is not a code page that decodes bytes to text")
    try:
        out = inventory(args.swf, args.max_bytes, args.max_lzma_memory, args.max_items, args.legacy_encoding)
    except (OSError, ValueError) as error:
        print(f"swf_inventory: {error}", file=sys.stderr)
        return 2
    except SwfError as error:
        problems = [str(arg) for arg in error.args]
        print(json.dumps({"path": args.swf, "problems": problems, "problem_count": len(problems)}, indent=2))
        return 1
    print(json.dumps(out, indent=2, ensure_ascii=False))
    for problem in out["problems"][:10]:
        print(f"swf_inventory: problem: {problem}", file=sys.stderr)
    return 1 if out["problem_count"] else 0


if __name__ == "__main__":
    sys.exit(main())
