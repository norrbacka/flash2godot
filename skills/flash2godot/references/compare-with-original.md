# Compare the port with the original

Run the original SWF in a real Flash Player with no network, measure what it does, and judge the
port against those measurements, never against the port itself.

## Contents

- [Run the original offline](#run-the-original-offline): runtimes, sandbox, seal check, quirks
- [Measure the original](#measure-the-original): input, picture and sound, probes, stalls, saves
- [Judge the port](#judge-the-port): criterion, bounds, load, quirks, evidence, no projector

## Run the original offline

### Flash Player, Ruffle or a decompiler render: which one to trust

| Source | Use it for | Never for |
|---|---|---|
| Flash Player 32 standalone projector | every behaviour, timing, text and sound question | nothing; it is the reference |
| Ruffle, offline in the same sandbox | first looks and request lists when no projector runs | overriding the source; label it "emulator evidence" |
| FFDec renders, exports, union bounds | finding assets, first layout guesses | filters, hit areas, text breaks, control sizes (Flash computes `width` from the current frame) |

Ruffle can stall where Flash Player runs (Stage3D loaders); FFDec can export a filtered sprite as an
opaque silhouette. Never play an original on a mirror's page: it injects scripts that phone home.

### Run the projector with no network (bwrap, Xvfb, PulseAudio)
Use the vendor's retained `flash_player_sa_linux.x86_64.tar.gz` (32.0.0.465) from an origin you
can name (a binary only a mirror vouches for counts as none); `ldd flashplayer | grep 'not found'`
lists missing GTK2 libraries. Old games call analytics, DNS and debugger sockets, and some hosts
still answer. This sandbox has loopback only, private `/tmp` and `/run` (hiding the host's D-Bus,
resolver, PipeWire and X sockets), no `/home` and no inherited environment; it kills every process
when the route ends. Besides what it calls, install `xdotool`, `ffmpeg` and ALSA's pulse plugin.

```sh
# Checked with stand-in binaries only: confirm the Xvfb, PulseAudio and strace flags on your system.
# run-original.sh <served dir> <entry.swf> <run dir> <route.sh>; tools/: flashplayer, its .sha256
set -eu
TOOLS=$(realpath "$(dirname "$0")") SERVED=$(realpath "$1") RUN=$(realpath "$3")
mkdir -p "$RUN/home" "$RUN/pulse"
(cd "$TOOLS" && sha256sum -c --quiet flashplayer.sha256)              # stop on any mismatch
exec bwrap --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/sbin /sbin \
  --symlink usr/lib /lib --symlink usr/lib64 /lib64 --ro-bind /etc /etc --dev /dev \
  --tmpfs /dev/shm --proc /proc --tmpfs /tmp --tmpfs /run --ro-bind "$TOOLS" /tmp/tools \
  --ro-bind "$SERVED" /tmp/served --ro-bind "$(realpath "$4")" /tmp/route.sh \
  --bind "$RUN" "$RUN" --unshare-all --die-with-parent --new-session --clearenv \
  --setenv PATH /usr/bin:/usr/sbin --setenv HOME "$RUN/home" --setenv RUN "$RUN" \
  --setenv ENTRY "$2" -- bash -euc '
export DISPLAY=:7 XAUTHORITY=$RUN/xauth PULSE_SERVER=unix:$RUN/pulse/native
export PULSE_COOKIE=$RUN/pulse/cookie
xauth -f "$XAUTHORITY" add :7 . "$(mcookie)"                        # display access control on
printf "pcm.!default { type pulse }\nctl.!default { type pulse }\n" > "$HOME/.asoundrc"
Xvfb :7 -screen 0 1280x1024x24 -nolisten tcp -auth "$XAUTHORITY" > "$RUN/xvfb.log" 2>&1 &
pulseaudio --daemonize=no --exit-idle-time=-1 --disable-shm --use-pid-file=no -n \
  --load="module-native-protocol-unix socket=$RUN/pulse/native auth-cookie=$PULSE_COOKIE" \
  --load="module-null-sink sink_name=reference rate=48000 channels=2" > "$RUN/pulse.log" 2>&1 &
python3 -I -m http.server --bind 127.0.0.1 8000 --directory /tmp/served 2> "$RUN/requests.log" &
sleep 2                                                       # the seal check; it fails on a host:
LINKS=$(ip -o link show); echo "$LINKS" | grep -q ": lo:"       # a failed listing stops here
echo "$LINKS" | grep -v ": lo:" && { echo "LEAK: an interface besides loopback"; exit 1; }
R=0; getent ahosts example.com || R=$?; [ $R = 2 ] || { echo "NO SEAL: getent exit $R"; exit 1; }
curl -sf -o /dev/null "http://127.0.0.1:8000/$ENTRY"               # the original is served
strace -f --seccomp-bpf -e trace=%network -o "$RUN/net.strace" \
  /tmp/tools/flashplayer "http://127.0.0.1:8000/$ENTRY" > "$RUN/flash.log" 2>&1 &
bash /tmp/route.sh'
```

- Run the seal-check lines once on the host, where they must show a leak. Inside, `find / -path
  /proc -prune -o -type s -print` lists only the session's sockets: binding `/` instead of `/usr`
  and `/etc` exposes sockets in snapshots and other folders.
- Use a PulseAudio null sink, never ALSA's bare null device: it consumes samples without a clock,
  so every duration measured through it is wrong. `net.strace` lists every address the original
  tried; trace only network calls, as tracing every syscall can break the software renderer.
- Serve the original's URL layout from copied files, never from `file://` (it can stall at a
  second preloader) or from symlinks leaving the served folder (they dangle inside the sandbox).
  `grep '" 404 ' requests.log` lists files you did not serve. Fallback where bwrap is
  unavailable: a disposable VM with no network adapter.

### Projector quirks: window size, FlashVars, playerType, Stage3D
- It opens at the SWF header size, which can be smaller than the game's embed: patch the header
  `RECT` of a research copy (`ffdec -swf2xml`, edit `displayRect`, `ffdec -xml2swf`).
- Pass FlashVars as the SWF URL's query string (`loaderInfo.parameters` holds both). Read branches
  on `Capabilities.playerType` (`"StandAlone"`) and `ExternalInterface.available`: a game can take
  another media root or skip host calls in the projector.
- Stage3D (`wmode=direct`, Starling): prove a `Context3D` and a drawn first screen. Under Xvfb
  `driverInfo` may read `Software Hw_disabled=unavailable` and still draw, or only
  `baselineConstrained` is offered, which game code may map to a low-spec branch; name it.

## Measure the original

### Drive the original with real X input
Never call game code in place of input: the router, hit areas and timing are part of what you
measure. Screen point = stage origin on screen + stage point × projector scale, in whole pixels;
find the origin in a capture (the projector's menu bar pushes the stage down). Bracket each edge:
the pixel inside hits, the one outside does nothing. Drive the port's Linux export in the same
sandbox with the same route, mapped with its own origin and scale, so the driver is no cause.

```sh
# route.sh, inside the sandbox; the click point is an example, already mapped to the screen.
W=$(xdotool search --sync --onlyvisible --name '<title from xwininfo -root -tree>' | head -n 1)
xdotool windowmove "$W" 0 0 windowraise "$W" windowfocus --sync "$W"   # nothing may cover it
ffmpeg -loglevel error -progress "$RUN/cap.progress" -f x11grab -draw_mouse 0 -framerate 60 \
  -video_size 1280x1024 -i :7 -f pulse -i reference.monitor -t 10 -c:v ffv1 -c:a pcm_s16le \
  "$RUN/route.mkv" & CAP=$!                # -t: longer than the route, so ffmpeg ends by itself
timeout 10 sh -c 'until grep -qs "^out_time_us=[1-9]" "$0"; do sleep 0.1; done' \
  "$RUN/cap.progress" || exit 1; sleep 1          # stop unless it is recording; a quiet baseline
echo "$(date +%s.%N) click 640 512" >> "$RUN/input.log"
xdotool mousemove 640 512 mousedown 1 sleep 0.08 mouseup 1             # press, hold 80 ms
wait "$CAP"                                        # ffmpeg's status: 0 for a complete file
```

### Capture picture and sound order
Capture lossless (`ffv1`, PCM) so identical pictures hash identically: `ffmpeg -i route.mkv -map
0:v:0 -vf crop=W:H:X:Y -f framemd5 -` prints a hash per video frame with its timestamp (time base
on the `#tb` line); each hash change is a picture change in that crop. Sound onsets: decode the
original MP3 (`ffmpeg -i s.mp3 -ac 2 -ar 48000 -c:a pcm_s16le s.wav`) and the capture (`ffmpeg -i
route.mkv -vn -c:a pcm_s16le cap.wav`), find a steady 0.5 s window of each sound in the capture by
FFT cross-correlation normalised by the capture's local energy (so loud passages do not win), and
report offset, correlation, gain and residual. Order within one stream is exact; picture-to-sound
skew depends on the capture, so capture original and port with the same command on one host and
repeat to see the spread. Flash Player can loop an MP3 short of its decoded length: measure loop
periods in both. Feed each comparison script a known difference and require a finding first.

### Settle one Flash semantic with a probe SWF
Recompile only the document class of a research copy; the probe uses the original's symbols,
measures one thing and reports it as a request the server logs (check once that your player
sends it: a sandbox or security setting can block the request). Timeline symbols are still created
and touched classes run their initialisers, so prefer a symbol without frame scripts.

```actionscript
// Probe.as: same package, name and base class as the original document class.
package <same.package> {
    import flash.display.*; import flash.events.IOErrorEvent; import flash.net.*;
    import flash.utils.getDefinitionByName;
    public class <DocumentClass> extends <OriginalBaseClass> {
        public function <DocumentClass>() {
            var C:Class = getDefinitionByName("<LinkageName>") as Class;  // an original symbol
            var mc:MovieClip = new C() as MovieClip;
            var rows:Array = [];
            for each (var asked:int in [0, -3, 1, mc.totalFrames, mc.totalFrames + 1, 999]) {
                mc.gotoAndStop(asked);
                rows.push('{"asked":' + asked + ',"got":' + mc.currentFrame + '}');
            }
            var json:String = "[" + rows.join(",") + "]";        // by hand: any SWF version
            var l:URLLoader = new URLLoader();                     // sendToURL can raise 3769
            l.addEventListener(IOErrorEvent.IO_ERROR, function (e:IOErrorEvent):void {});  // 404
            l.load(new URLRequest("http://127.0.0.1:8000/probe/frame-clamp?" + encodeURIComponent(json)));
        }
    }
}
```

```sh
DOC_CLASS=fully.qualified.DocumentClass       # the original document class, as named in Probe.as
ffdec -replace research/main.swf research/probe.swf "$DOC_CLASS" probes/Probe.as
python3 -I -c 'import re, sys, urllib.parse as u
for m in re.finditer(r"GET /probe/([a-z0-9_-]+)\?(\S+) HTTP", open(sys.argv[1]).read()):
    print(m[1], u.unquote(m[2]))' "$RUN/requests.log"        # after the run: name, then JSON
```

Commit each result as a fixture beside the port's tests, with the probe and the player version.
Probes settled in Flash Player 32 (check yours): `gotoAndStop` clamps 0 and -3 to frame 1 and 999
to the last; `int()` truncates toward zero; stage add and remove events are synchronous; a
`Timer`'s first fire is deferred and ticks coalesce after a busy loop; `BlurFilter` LOW is a
separable box blur with 8-bit truncation, HIGH three passes; `getPixel` outside a bitmap returns 0;
`Vector.sort` is unstable for equal keys; a wheel notch gives `delta` 3. Measure `TextField` line
breaks, filter output and button sizes the same way.

### Frame rate and stall behaviour of the original
The header rate is not the game's rate: code sets `stage.frameRate`, frameworks run own steps.
Probe the delivered cadence (`getTimer()` at each `ENTER_FRAME` for 300 frames) and a stall (a busy
loop in a handler). Seen in Flash Player 32: after a stall, one `ENTER_FRAME` and no replay; each
late `Timer` or `setTimeout` fires once, and what it schedules counts from delivery. Stall the port
alike (a debug switch calling `OS.delay_msec(ms)`) and compare frames, timer deliveries and
exact-zero audio frames. Under Xvfb `XSetInputFocus` never fires the original's `deactivate`, so
focus loss stays unobserved; never fake it.

### Start the original in a prepared state: .sol saves and dates
Write the game's own save, never call setters: copy container, encoding (AMF3, or AMF0 where the
code sets `objectEncoding`) and path from a save the original wrote (`find "$HOME" -name '*.sol'`);
write only while no projector runs. For content locked to dates, shift only the player's clock:
`env LD_PRELOAD=<path>/libfaketime.so.1 FAKETIME="@2001-01-01 12:00:00"
FAKETIME_DONT_FAKE_MONOTONIC=1 /tmp/tools/flashplayer ...`. `Math.random` is not seedable: inject
values at named call sites in a research copy.

## Judge the port

### What counts as the same behaviour
Judge behaviour, not pixel or PCM identity, which no other renderer or decoder reaches. Before the
first comparison, have the maintainer name for each behaviour what is compared, how it is measured
and the tolerance allowed, and judge only against that record.

| Compare | Observe in the original | Same means (example bounds) |
|---|---|---|
| State | probe or trace at each transition | identical sequence; recorded doubles bit-equal |
| Text | probe of `TextField.text` and line breaks | identical strings, typos included |
| Input response | edge-bracketed clicks, keys, wheel | same target and effect on both sides of each edge |
| Timing | `getTimer()` stamps, picture changes | within one source tick or frame |
| Sound | PCM onsets, loop periods, ends; `Sound.extract` decodes | none lost or added, same order; onset within one tick plus measured output latency; PCM within 1e-7 float transport plus one 16-bit step |
| Picture order | `framemd5` change points in a fixed crop | same sequence; no clip lost, added or doubled |
| Posed render | fixed crop: mean and max error, unequal pixels, difference image | mean ≤ 2/255 per channel; residue judged per case, no global allowance |

Never loosen a fidelity, timing or comparison bound to make a check pass. Compare doubles by their
bits (`PackedByteArray.encode_double`, then `hex_encode`): `==` calls `0.0` and `-0.0` equal.

### Timing measured on a loaded host or a software renderer
Flash Player can run far below its nominal rate under software Stage3D; under software WebGL a Web
build's audio clock can run slower than wall time.
- Record host load (`cat /proc/loadavg`, CPU idle) beside each set of callback intervals; repeat
  them on an idle host before changing the port's scheduler. Run one player or browser per host.
- Compare per update or source tick, never per second. Bound a media-bound interval in media time,
  with wall time and the ratio beside it.
- Software-rendered timing stays unverified until checked on a hardware GPU against the original
  on that host. Repeat a failure later before calling it a defect; never change the game for it.

### Tests that compare the port with itself
An expected value computed by port code (a helper, the importer's output, a recording of the port)
passes whatever the original does. Take expected values only from the original's fixtures, traces
and PCM, or cited source constants. A test that passes with the feature disabled is such a test.

### Original bugs and quirks stay
- Keep every original behaviour by default: typos, races, odd timing, difficulty. Fix a bug only
  where the maintainer's written rule allows that kind (a hang, a race, an item picked twice, a
  click that lands nowhere, a crash) and the fix changes nothing a player would notice.
- First read the source at the lines (p-code where the decompile is doubtful) and reproduce the
  bug in the projector with real input, from a prepared save if needed. Readings are often wrong:
  a click "through" a loader can be what starts the level in Flash Player.
- Keep the original's races (reproduce one before you keep it); remove the port's. Never relabel
  a port defect as an original bug; add no guards, waits, content or text the source lacks.
- Where an error aborts the rest of an original handler, skip the same statements in the port, up
  to the `catch` or runtime callback where the unwinding stops, and pin that with a test; finishing
  the handler is a fix the maintainer approves first. Prove an approved fix by restoring the
  original mechanism in a test copy: the test fails on the player-visible consequence, then passes
  with the fix. Record each accepted difference (ID, class, source lines, original and port
  behaviour, scope, bound, pinning test); give testers the list of kept quirks.

### Strong and weak evidence of parity
Label each observation of the original: player version, real or synthetic input, state earned from
an empty profile or resumed or prepared, renderer, host load. It proves what it measured, no more.

| Strong | Weak alone |
|---|---|
| A probe of the original's own code in Flash Player, kept as a fixture | Source reading alone: write "source-certain, unobserved" |
| The same real-input route through original and port | Ruffle output: a disagreement with the source is a question |
| A recorded per-update trace replayed bit for bit | FFDec renders of filters, bounds or text |
| PCM from a paced sink, aligned and measured against a bound | Listening or looking: write a measurement proposal instead |
| A test that fails on the unfixed port and passes after, through real input | A test that runs another branch; a hash or a function offered as proof |
| A comparator that reported an injected known difference | Timing from a loaded host, a software renderer, or per second |
| | Synthetic events or game calls for input; a prepared state presented as a playthrough |

### When no projector runs
State the limit and what it leaves unproven in every verdict; use Ruffle offline, labelled. Lower
pure-math AS3 to JavaScript under Node (both use IEEE-754 doubles; read p-code for exact casts).
Keep each question only a running original could settle open, never closed by assumption.
