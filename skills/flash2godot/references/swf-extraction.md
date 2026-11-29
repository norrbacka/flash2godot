# SWF extraction: inventory, decompile, export, verify

Commands assume JPEXS FFDec 26.3.0 run as `ffdec` (section 2), FFmpeg, Python 3 and bash. "Seen in" marks behaviour
observed in one version; check yours. Run every step on every SWF the game loads, not only the main one. With
`-nostdin` and no `-y`, FFmpeg exits 0 without writing when the output exists (seen in FFmpeg 8.1): use fresh paths.

## Contents
1. [Inventory first](#1-inventory-first)
2. [Run FFDec so failures show](#2-run-ffdec-so-failures-show)
3. [Decompile AS3 and AS2](#3-decompile-as3-and-as2)
4. [Find every file the SWF loads](#4-find-every-file-the-swf-loads)
5. [Bitmaps and alpha edges](#5-bitmaps-and-alpha-edges)
6. [Shapes, timelines and filters](#6-shapes-timelines-and-filters)
7. [Fonts and text metrics](#7-fonts-and-text-metrics)
8. [Sounds](#8-sounds)
9. [Video](#9-video)
10. [Check that nothing was lost](#10-check-that-nothing-was-lost)

## 1. Inventory first

### swf_inventory.py: exit codes and fields
`scripts/swf_inventory.py` reads FWS, CWS and ZWS with the standard library and never runs the SWF:

    python3 scripts/swf_inventory.py --max-items 0 -- game.swf > game.inventory.json; echo "exit $?"
    jq '.sounds.items[] | select(.format == "mp3") | {id, seek_samples, sample_count}' game.inventory.json

Exit 0: no problem in the fields it reads (most tag bodies are only counted). Exit 1: JSON printed but `problems` is not
empty (file shorter than its header, a tag overrunning its container, ShowFrame count unlike the header, MP3 without frame
sync): settle each before trusting a count. Exit 2: no JSON; not a SWF, not a file, too large, or a bad option. Every list
is `{count, items, truncated}`; without `--max-items 0` `items` stops at 20. SWF 5 and earlier: add `--legacy-encoding <code page>`.

| Field | Read it as |
|---|---|
| `file_attributes.actionscript3`, `abc` | true, DoABC blocks: AVM2 (AS3); otherwise AVM1 (AS1/AS2) |
| `avm1` | code per container (DoAction, DoInitAction, button and clip handlers); `unread` > 0 is code it could not read. Call a SWF asset-only only when all are 0 |
| `stage`, `frame_rate` | header values; the header rate is not the game's update rate (find the rate setters in code) |
| `document_class`, `symbol_classes`, `exports` | AS3 entry class (SymbolClass id 0); linkage names code reaches by string |
| `imports` | ImportAssets: a shared-library SWF loaded from `url` at run time |
| `sounds.items[]` | `rate`, `sample_count`, MP3 `seek_samples`; `sha256`, `data_bytes` cover only the MPEG frames after SeekSamples |
| `sound_streams.items[]` | one row per stream head per timeline (`timeline` 0 = root, else the sprite id) with its `blocks` |
| `video_streams.items[]`, `fonts.items[]` | `codec` (`vp6`, `vp6-alpha`, `sorenson-h263`, `screen-video`); DefineFont4 `has_font_data: false` = device font |
| `heuristic_strings` | URLs and file names from constant pools: leads only; runtime-built names are absent |

## 2. Run FFDec so failures show

### FFDec exits 0 on a truncated SWF or a tag it cannot parse
Seen in 26.3.0, with `-onerror abort` too: a truncated file exports whatever was readable, silently; an unparseable tag
logs `SEVERE`, shows as `Error (tcl: DefineShape, …)` in `-dumpSWF`, and exports empty. Run the inventory first; check every log:
```sh
#!/bin/sh
# ffdec on PATH: the pinned jar, headless, no state outside $FFDEC_HOME. Run and check every call as
#   timeout 7200 ffdec ARGS > step.log 2>&1 && ! grep -qE 'SEVERE|^[0-9a-f]{8}: +[0-9]+\. Error \(' step.log || exit 1
mkdir -p "$FFDEC_HOME/tmp"
exec java -Djava.awt.headless=true -Xmx6g -Djava.io.tmpdir="$FFDEC_HOME/tmp" -Duser.home="$FFDEC_HOME" -jar "$FFDEC_JAR" "$@"
```

### Command set and flags
```sh
ffdec -dumpSWF game.swf                  # tags with offsets; sprite End tags are not listed
ffdec -swf2xml game.swf tags.xml         # every tag as XML (section 6)
ffdec -onerror abort -export script,image,shape,morphshape,sound,font,font4,text,frame,sprite,button,movie,binaryData,symbolClass OUT game.swf
ffdec -onerror abort -format script:pcode -export script PCODE game.swf
ffdec -onerror abort -selectclass a.b.C -format script:pcodehex -export script PCODEHEX game.swf
ffdec -dumpAS2 game.swf; ffdec -dumpAS3 game.swf    # every AS1/AS2 container; every AS3 script
```
- Options go before the command; comma lists take no spaces; SWF 5 and earlier take `-charset <code page>`. Pin the
  version (another prints different code). Export into a new empty folder each time (stale files stay).
- One kind exports straight into OUT; several kinds get a subfolder each (`images/`, `shapes/`, `sounds/`, `scripts/`,
  `sprites/`, `buttons/`, `movies/`, `fonts/`, `texts/`, `binaryData/`, `symbolClass/symbols.csv` listing SymbolClass
  and ExportAssets names as `6;"TestClip"`). Default limits: 60 s per method, 300 s per script file, 1800 s per export; for a
  large SWF add `-timeout 600 -exportFileTimeout 3600 -exportTimeout 86400`. `-config k=v` alone saves it for good.

## 3. Decompile AS3 and AS2

### §§push, "Not decompiled due to timeout", and when to read p-code instead
FFDec writes `throw new flash.errors.IllegalOperationError("Not decompiled due to timeout");` (AS2: `throw new
Error(…)`; also "due to error") where it gives up on a method, and `§§push(…)`, `§§pop()`, `§§goto(…)` and similar where
it cannot structure bytecode. None of it is game code: read those methods in p-code, raise `-timeout`, export again.

    grep -rlF -e '§§' -e 'Not decompiled due to' -e 'Decompilation skipped' OUT/scripts

Trust the decompiled source for structure, names and line citations; trust p-code for int/uint coercion, truncation,
NaN in comparisons, operator order, odd control flow, code after an unconditional jump (the decompiler drops it), any
"the original crashes here" (look for a clamp), and whenever the two disagree.
```as3
if (mode <= 0) useDefault();     // decompiled form: skipped when mode is NaN
if (!(mode > 0)) useDefault();   // the bytecode (greaterthan; not; iffalse): taken when mode is NaN
```

### AS3: frame scripts, closures, line counts, obfuscated names
- The symbol class constructor registers timeline code with `addFrameScript(0, frame1, 9, frame10)`: 0-based indexes;
  `gotoAndStop` frames are 1-based. p-code names a closure only by method index, which can change: hash closure bodies.
- A literal U+2028 or U+2029 in a string is no line break in the decompiled file, but Python's `str.splitlines()`
  splits there: count citation lines with `text.split("\n")`.
- Invalid identifiers: decompile a copy from `ffdec -renameInvalidIdentifiers typeNumber game.swf renamed.swf`, cite it.

### AS2 (AVM1): where the code is and what FFDec calls it
Code sits in DoAction (frame scripts), DoInitAction (AS2 classes, in sprites exported as `__Packages.a.b.C`),
DefineButton/DefineButton2 handlers and PlaceObject2/3 clip actions. Paths seen in 26.3.0: `scripts/frame_1/DoAction.as`,
`scripts/DefineSprite_6_TestClip/frame_1/DoAction.as`, `scripts/DefineButton2_7/BUTTONCONDACTION on(release).as`
(quote names; use `find -print0`). `-selectclass` is AS3 only: compare the `-dumpAS2` list with the exported files and
the `avm1` counts. `getURL(url, "_level1")` decompiles as `loadMovieNum(url, 1, …)`. SWF ≤ 6 ignores identifier case.

## 4. Find every file the SWF loads

### A capture or a string scan misses files: read every loading call site
```sh
# AS3
grep -rnE 'new (Loader|URLLoader|URLStream|URLRequest|Sound|NetConnection|NetStream|Socket|XMLSocket|LocalConnection)\b|\.load(Bytes)?\(|navigateToURL|sendToURL|ExternalInterface\.(call|addCallback)|loaderInfo\.parameters|getDefinitionByName|Capabilities\.playerType|FileReference' OUT/scripts
# AS2
grep -rnE 'loadMovie(Num)?|loadVariables(Num)?|getURL|LoadVars|MovieClipLoader|loadClip|loadSound|new XML|XMLSocket|NetStream|\.load\(|fscommand|ExternalInterface|attachMovie|_root\.|_level[0-9]+\.' OUT/scripts
```
`loaderInfo.parameters` and `_root.x`/`_level0.x` read FlashVars: list each with its default. `getDefinitionByName` and
`attachMovie` take linkage names, not files. Resolve each runtime-built name over every value of its inputs, boundaries
included (`Math.ceil(Math.random() * 3)` can give 0), and every reachable combination; follow second-level references
(atlas page images, font descriptors, level tilesets); take scale folders from the selection code, not a folder listing.

### Path strings with no caller, SWFs inside SWFs, the path list
- `[Embed]` assets are compiled in (classes extending `mx.core.BitmapAsset`, `SoundAsset`, `ByteArrayAsset`,
  `SpriteAsset`, `MovieClipLoaderAsset`); their source paths look like missing files.
- `Loader.loadBytes` runs a SWF held in DefineBinaryData: apply any transform the code does first (XOR, inflate), then
  run this whole file on it, as on the `imports`: `for f in OUT/binaryData/*; do case "$(head -c 3 "$f")" in
  FWS|CWS|ZWS) echo "SWF: $f";; esac; done`
- Classify each path, keeping negative rows: `runtime`, `embedded`, `other-scale`, `config-only`, `platform-only`,
  `unreachable`, `missing` (absent everywhere: reproduce what the code does without it; invent nothing). Check presence
  case-sensitively; repeat on every SWF found later.

### Fetch missing files from the Wayback Machine as raw bytes
```sh
timeout 60 curl -fsS 'https://web.archive.org/cdx/search/cdx?url=example.com/game/&matchType=prefix&output=json&fl=timestamp,original,statuscode,digest,length&filter=statuscode:200&collapse=digest'
timeout 120 curl -fsSL -o level2.swf 'https://web.archive.org/web/20101231000000id_/http://example.com/game/level2.swf'
```
`id_` returns the archived bytes; without it HTML is rewritten and scripts injected. Mirrors also serve 0-byte files with
HTTP 200: compare size and hash with a second source; when copies differ, keep both and record which one you use.

## 5. Bitmaps and alpha edges

### Keep the stored image bytes, not FFDec's re-encoding
| Tag | Stored | FFDec writes (seen in 26.3.0) | Keep |
|---|---|---|---|
| DefineBits + JPEGTables | JPEG without tables; tables in JPEGTables | merged `<id>.jpg` | both payloads |
| DefineBitsJPEG2 | JPEG, PNG or GIF89a after the 2-byte id; old JPEGs start `FF D9 FF D8` | `<id>.jpg` minus that prefix | the image field |
| DefineBitsJPEG3/4 | UI32 image length (JPEG4: then UI16 deblocking), the image (JPEG, PNG or GIF89a), zlib alpha if JPEG | decoded `<id>.png`; `-format image:png_gif_jpeg_alpha`: stored `<id>.jpg` + `<id>.alpha.png` | image field, alpha apart; PNG to display |
| DefineBitsLossless/2 | zlib pixels; Lossless2 is premultiplied ARGB | straight-alpha `<id>.png` | the PNG |

Identify the format by signature; hash the image field exactly (after the id, the JPEG3/4 length and the JPEG4 deblocking
field), the alpha apart, and for Lossless the zlib data; record size, pixel hash and min/max.

### Alpha edges: Lossless2 is premultiplied; fix_alpha_border recolours on import
FFDec divides colour by alpha, so stored (A=3, R=1) exports as (R=85, A=3): compare low-alpha pixels premultiplied
(`round(c * a / 255)`), never as straight RGB. Godot's `process/fix_alpha_border` recolours transparent pixels next to
opaque ones: off for premultiplied sources (VP6A frames); for straight alpha keep whichever setting leaves imported RGBA
equal to the source decode, and take test pixels from the source decode, never the import. Lossless import:
`compress/mode=0`, `mipmaps/generate=false` unless the source mipmaps, `process/size_limit=0`,
`process/premult_alpha=false` (seen in Godot 4.7; check yours).

## 6. Shapes, timelines and filters

### Rasterise each symbol at the scale the port draws it
`ffdec -onerror abort -format shape:png -zoom 1 -export shape SHAPES game.swf` (`-zoom 2` for 2x; not the SVG default,
Godot imports a subset of SVG). The PNG covers exactly the shape bounds times the zoom: the registration point sits at
`(-xmin / 20 * zoom, -ymin / 20 * zoom)`. Compose nesting, masks, colour transforms and filters at run time from display
lists. FFDec pads filtered sprite exports symmetrically (recover the origin from native bounds and image size), and its
filter renders are no reference: capture the original.

### Display lists from the tag XML: units and flags
`-swf2xml` writes `<swf><tags><item type="…Tag">`, sprite children under `<item type="DefineSpriteTag" spriteId="N">
<subTags>`. Check `_xmlExportMajor`/`_xmlExportMinor` on `<swf>` first: FFDec warns the layout can change. Seen in 26.3.0:

| XML attribute | Unit | Convert |
|---|---|---|
| `matrix` `scaleX scaleY rotateSkew0 rotateSkew1` | decoded floats | as is |
| `matrix` `translateX translateY` | twips | / 20 |
| `colorTransform` `…MultTerm` / `…AddTerm` | 8.8 fixed (256 = 1.0) / -255..255 | / 256 / 255 |
| `ratio` | 0..65535 | morph ratio / 65535; on a video character, the video frame number |
| `clipDepth` | depth | masks the depths above it up to this one |
```gdscript
var xf := Transform2D(Vector2(scale_x, rotate_skew0), Vector2(rotate_skew1, scale_y), Vector2(tx_twips, ty_twips) / 20.0)
```
Replay each timeline with a depth table: `placeFlagHasCharacter` alone places a new instance (born this frame, omitted
fields at defaults); `placeFlagMove` alone changes only the fields present (instance and birth frame stay); both replace
the character at that depth. Apply RemoveObject, take the list at ShowFrame, index labels and every code jump to them.

### xml2swf copies are not byte-identical; morphs and baked text need them
- `-xml2swf` re-encodes tags (bit widths, header length) and drops bytes after the fields FFDec reads (seen in 26.3.0):
  round-trip the unedited XML first and diff your edited copy's `-dumpSWF` against that copy, not the original.
- One raster freezes a morph: for each `ratio` a PlaceObject uses, build a one-frame fixture (`-swf2xml`, place the
  morph at that ratio, `-xml2swf`) and export its frame.
- A plate may have its sample caption baked in under the live text field: delete the placements the port draws itself
  in the XML, rebuild, export. Keep empty DefineEditText bounds (they can span millions of pixels) out of every union.

## 7. Fonts and text metrics

### Read text metrics from the tags, not from Godot
- Settle first how each text is drawn: embedded font, device font (`UseOutlines` off, DefineFont4 without data), art, bitmap font.
- DefineFont2 has 1024 units per em, DefineFont3 20480. The code table maps glyph index to code point; with
  `FontFlagsHasLayout` the tag holds ascent, descent, leading, an advance per glyph index and kerning pairs. Without
  layout, measure advances in the original; TLF/FTE text always needs a probe in the original.
- DefineEditText: read the flags, then only the fields they select (size = `fontHeight / 20` px; initial text is HTML only
  with the `HTML` flag). There is no letter-spacing field: take it from the HTML, `TextFormat` code, or a measurement.

### Bitmap font loads but draws nothing
An XML BMFont `.fnt` (starts `<?xml` or `<font>`) loads without error and with no glyphs (seen in Godot 4.7): convert it to
the text format with the same pages, offsets, advances, base, line height and kerning; compare a glyph and a wrapped line.

### Exported TTF differs on every run; DefineFont4 exports as .cff
FFDec writes wall-clock `created`/`modified` into `head`: normalise, load with fallback off (`allow_system_fallback=false`,
`fallbacks=[]`), and check coverage of every character shown or typed.
```python
import struct
def _sum(d: bytes) -> int:  # sfnt checksum: big-endian uint32 sum, zero-padded to 4 bytes
    return sum(struct.unpack(f">{(len(d) + 3) // 4}I", d.ljust((len(d) + 3) // 4 * 4, b"\0"))) & 0xFFFFFFFF
def normalize_sfnt(font: bytes) -> bytes:  # TrueType or CFF OpenType: zero head dates, redo both checksums
    if len(font) < 12 or font[:4] not in (b"\x00\x01\x00\x00", b"OTTO", b"true"):
        raise ValueError("not an sfnt font")
    b, n = bytearray(font), struct.unpack_from(">H", font, 4)[0]
    for rec in range(12, min(12 + 16 * n, len(b) - 15), 16):
        tag, _, off, length = struct.unpack_from(">4sIII", b, rec)
        if tag == b"head" and length >= 36 and off + length <= len(b):
            struct.pack_into(">I", b, off + 8, 0)                 # checkSumAdjustment = 0 while summing
            struct.pack_into(">QQ", b, off + 20, 0, 0)            # created, modified
            struct.pack_into(">I", b, rec + 4, _sum(bytes(b[off:off + length])))
            struct.pack_into(">I", b, off + 8, (0xB1B0AFBA - _sum(bytes(b))) & 0xFFFFFFFF)
            return bytes(b)
    raise ValueError("no usable head table")
```
DefineFont4 with font data exports as `.cff` even when `head -c 4 font.cff` prints `OTTO` (a complete CFF OpenType font):
keep it whole, never call it TTF. A bare CFF table (no `OTTO`) lacks `cmap` and `hmtx`: only a labelled derivative.

## 8. Sounds

### Where each kind of sound ends up
| Source | FFDec `-export sound` (seen in 26.3.0) | Do |
|---|---|---|
| DefineSound, MP3 | `<id>.mp3`: the MPEG frames after SeekSamples, byte-identical (hash = inventory `sha256`) | keep; play its window |
| DefineSound, other formats | not checked | keep the tag data whole (XML `soundData`); decode with its own codec |
| Root timeline stream | `-1.mp3` (`-1.wav` with `sound:wav`); empty when the head has no blocks | ignore an empty one |
| Sprite timeline streams | not exported | walk them yourself (below) |
| External MP3 | – | keep the bytes; loop offset 0; measure the loop seam in the original before trimming |

### MP3 DefineSound ends late: play the declared window
Skip `seek_samples`, play `sample_count` sample frames, end there. Godot's imported MP3 plays the whole decoded stream
(seen in Godot 4.7): crop the decoded buffer and let the mixer finish; never stop by polling the position each frame.
```bash
SEEK=1105; COUNT=11567    # seek_samples and sample_count from the inventory
timeout 120 ffmpeg -nostdin -v error -i 4.mp3 -af "atrim=start_sample=${SEEK}:end_sample=$((SEEK + COUNT))" -c:a pcm_s16le 4.window.wav
```
The WAV must hold exactly COUNT frames; `ffdec -format sound:wav -export sound` applies the same window (seen in 26.3.0)
and agrees within a few LSB. Keep `${SEEK}` braced (zsh reads `$SEEK:e` as a modifier). A Xing/LAME first frame makes
FFmpeg trim the delay itself: do not skip twice. SeekSamples is signed: measure a negative value in the original before
choosing a rule. SOUNDINFO in/out points and envelope positions count 44,100 units per second whatever the rate:
`frames = pos44 * rate / 44100`, from the start of the window (confirm on a lower-rate sound in the original).

### Timeline stream sound: SoundStreamHead and SoundStreamBlock
Walk `<tags>` and each sprite's `<subTags>` in order: `SoundStreamHeadTag`/`SoundStreamHead2Tag` starts a stream
(`streamSoundCompression` 2 = MP3), the `SoundStreamBlockTag`s after it belong to it, `ShowFrameTag` advances the frame.
An MP3 block's `streamSoundData` is UI16 SampleCount, SI16 SeekSamples, MPEG frames: join the frames into one `.mp3` per
stream, keep `[frame, samples, seek]` per block, decode other formats with their own codec. Drop a stream only on
`silent` below; an FFmpeg error, `EMPTY` or `SHORT` (fewer frames than the blocks' summed `samples`) is a failed decode to
report, not silence. Keep the payload either way:

    N=23616; CH=1    # the blocks' summed samples, the head's channel count; s.pcm must not exist yet
    timeout 120 ffmpeg -nostdin -v error -xerror -i s.mp3 -f s16le s.pcm && python3 -I -c "d = open('s.pcm', 'rb').read(); n = len(d) // (2 * $CH); print(n, 'of $N frames:', 'EMPTY' if not n else 'SHORT' if n < $N else 'audio' if d.strip(b'\0') else 'silent')"

## 9. Video

### Embedded VP6/VP6A: rebuild one FLV per timeline that plays the stream
`-export movie` gathers a stream's VideoFrame tags from every timeline keyed by frame number (26.3.0 source): two sprites
with different packets under one stream ID overwrite each other, and a packet it cannot parse leaves a 0-byte FLV with
exit 0. Per timeline (the root `<tags>` or one sprite's `<subTags>`), collect `VideoFrameTag` items of that `streamID` as
(`frameNum`, hex `videoData`); `codecID` comes from `DefineVideoStreamTag`, fps from `<swf frameRate>`:
```python
import struct
def timeline_flv(packets, codec, fps):  # packets: [(frameNum, videoData)] of ONE timeline; codec 4 VP6, 5 VP6A
    out = bytearray(b"FLV\x01\x01\x00\x00\x00\x09\x00\x00\x00\x00")  # video-only header, PreviousTagSize0
    for num, data in packets:
        key = data[3 if codec == 5 else 0] & 0x80 == 0              # VP6A packets start with UI24 OffsetToAlpha
        body = bytes([(1 if key else 2) << 4 | codec, 0]) + data    # FLV adds an adjustment byte; crop later
        ms = int(num * 1000 / fps)
        out += b"\x09" + len(body).to_bytes(3, "big") + (ms & 0xFFFFFF).to_bytes(3, "big") + bytes([ms >> 24 & 0xFF])
        out += b"\x00\x00\x00" + body + struct.pack(">I", 11 + len(body))
    return bytes(out)
```
```bash
W=16; H=16    # declared size from DefineVideoStream; the codec pads frames, hence the crop
mkdir frames && timeout 600 ffmpeg -nostdin -v error -f flv -i 5-sprite6.flv \
  -vf "crop=${W}:${H}:0:0:exact=1" -fps_mode passthrough -pix_fmt rgba frames/%04d.png
```
Check PNG count = packet count, each W×H RGBA. Godot has no VP6 decoder and Theora no alpha: ship PNG sequences, treat
VP6A frames as premultiplied (`fix_alpha_border` off), drive frames from the timeline (the video character's `ratio`),
not FLV timestamps. Codecs 2, 3, 6 (Sorenson H.263, screen video) take no adjustment byte: `-export movie` them once the
stream plays in one timeline only. External F4V/FLV films: probe each; Theora stores one fixed rate, so record what a
variable-rate film repeats or drops.

## 10. Check that nothing was lost

### Inventory counts against FFDec's export, and the checklist
Match character IDs per kind, not only counts (`tag_counts.main` plus `.sprites`): the defining tags' IDs in the tag XML
against the IDs in each export folder's file names. DefineBits* `images/`, DefineShape* `shapes/`, DefineMorphShape*
`morphshapes/`, DefineSound `sounds/` (minus `-1.*`), DefineFont/2/3 and DefineFont4 with font data `fonts/` (without: a
device font to list, no file), DefineVideoStream `movies/`, DefineBinaryData `binaryData/`, DefineText/2 and DefineEditText
`texts/`, DefineSprite and DefineButton/2 the folders in `sprites/`, `buttons/` (DefineButtonSound and DefineButtonCxform
belong to a button). Explain every missing or extra ID; flag 0-byte files. `-dumpSWF` lists no sprite End tags. Then:
- [ ] Every SWF (loaded, imported, found in binaryData): inventory exit 0; FFDec exit 0, no `SEVERE` or `Error (` tag;
      fresh export folders; IDs reconciled; no `§§` or "Not decompiled" left; dump lists match the exported scripts.
- [ ] Load list from code, runtime names resolved over their ranges, every path classified.
- [ ] MP3 exports hash to the inventory `sha256`; images hashed on the stored field; streams walked per timeline; VP6
      rebuilt per timeline; fonts normalised and covered; every image, sound and film decoded fully, as declared, with no
      unexpected flat image or silence (keep the blank and silent spans the source has).
