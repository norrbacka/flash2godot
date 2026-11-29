# Godot 4 Web export of a Flash port

Lookup for a Godot 4 Web (HTML5) export that misbehaves. Seen in Godot 4.7.2, Compatibility renderer, threads-off
Web export, Chrome; check your versions.

## Contents

1 Settings · 2 Stage size, stretch and canvas fit · 3 Audio does not start or misbehaves · 4 Memory grows from the
first click: object picking · 5 Threads: "Cross-Origin Isolation" and COOP/COEP · 6 Saves lost after a reload ·
7 Focus and keyboard · 8 Headless smoke test in Chromium · 9 Export commands and packaging

## 1. Settings

Copy key names from what your own editor wrote: a misspelt key is ignored silently (`default_playback_type=1`
under `[audio]` is not a setting).

```ini
; project.godot (example sizes and names)
[application]
config/use_custom_user_dir=true
config/custom_user_dir_name="my-game"        ; user:// = /userfs/my-game on the Web (section 6)
[display]
window/size/viewport_width=550               ; the logical stage the code lays out and hit-tests in
window/size/viewport_height=400
window/stretch/mode="canvas_items"
window/stretch/aspect="keep"                 ; Flash showAll (section 2)
[rendering]
environment/defaults/default_clear_color=Color(1, 1, 1, 1)   ; the SWF background: bars and fades match
[physics]
common/enable_object_picking=false           ; after the audit in section 4
[audio]
general/default_playback_type.web=1          ; 0 Stream, 1 Sample; the key without .web does not reach the Web
driver/output_latency.web=100                ; ms; the 50 default crackled on a loaded machine
```

Web preset defaults are right: threads off, `html/canvas_resize_policy=2` (Adaptive: the canvas fills the page,
Godot letterboxes inside), canvas focus on start, PWA off. Set `vram_texture_compression/for_desktop=false` if all
textures import lossless.

## 2. Stage size, stretch and canvas fit

### Wrong play area: the SWF header size is not the stage
Header size, embed size and the size the code lays out in can all differ. Set the viewport to what the start-up code
uses (`stage.stageWidth`, scale mode, any root scale) and `window/size/window_width_override` and
`window_height_override` to the embed size for the native window; check one draw position and one pointer hit after
fitting. Never scale the canvas with CSS transforms in the shell: the pointer mapping breaks.

| Flash `stage.scaleMode` | Godot stretch |
|---|---|
| `showAll` (default) | `canvas_items` (not `viewport`, which upscales stage-size pixels) + `keep`: centred, bars |
| `exactFit` | `canvas_items` + `ignore` |
| `noBorder` | no aspect crops: scale a root node in code |
| `noScale` | mode `disabled` (viewport = window size); port the `Event.RESIZE` and `stage.align` handling |

### Pointer slightly off, presses in the bars act, taps act twice
`_input` events arrive in stage coordinates, rounded by the fit: a press at stage (100, 75) at 3x arrived as (100.0,
74.90775). Hit-test interior points by the source's own rules, never equality on an edge, and do the maths in
`float` scalars (`Vector2` is 32-bit). A press in a bar arrives outside the viewport rectangle; drop it, Flash never
saw it. A touch arrives as `InputEventScreenTouch` and again as a mouse event with `event.device ==
InputEvent.DEVICE_ID_EMULATION` (`emulate_mouse_from_touch` is on by default); handle one.

## 3. Audio does not start or misbehaves

### No sound until the first click: AudioContext "suspended"
Godot creates its `AudioContext` at boot; Chrome keeps it `suspended` until the first press, key or touch, then
Godot resumes it asynchronously. Sound started earlier is silent: keep advancing voices on source time and start
what remains of each after the unlock. `--autoplay-policy=no-user-gesture-required` hides all this in tests. If the
first screen's sound must be heard, hold the engine start in the custom shell until a click on a Play button (not
`pointerdown`: a touch activates the page only on release, and keys never fire it); in Chrome the context Godot then
creates started running, and any later press still resumes it:

```js
// custom shell: in place of the template's engine.startGame({...}).then(...) call; the page has <button id="play">
new Promise((go) => document.getElementById('play').addEventListener('click', go, { once: true }))
  .then(() => engine.startGame({ /* the template's onProgress option */ }))
  .then(() => setStatusMode('hidden'), displayFailureNotice);
```

### Position reads 0, a resumed sound stops early: Sample vs Stream
The Web default is Sample playback (Web Audio buffers): `get_playback_position()` read about 0.003 s for the first
second, and a stale `ended` after a quick pause and resume stopped the new playback. Stream goes through the
single-threaded mixer and falls behind under rendering load. Keep Sample as the default and set
`player.playback_type = AudioServer.PLAYBACK_TYPE_STREAM` only on players whose position drives the game or that
pause and resume; measure both in a real browser.

### Memory grows with every sound played
A new stream object per play (`AudioStreamMP3.new()` with `data`, `load_from_buffer`, `load_from_file`) registers a
new Web sample each time; memory grew into gigabytes. Keep one stream object per file.

### Dropouts during a load spike (threads off)
No audio thread: an `AudioStreamGenerator` refilled from `_process` starves while the main thread stalls, a custom
`_mix` needs GDExtension, and `Thread.start()` returns `OK` but never runs the callable. Fallback: Web Audio from
`JavaScriptBridge` (one `AudioContext`, decoded `AudioBuffer`s, a `GainNode`, one-shot sources), its JavaScript in
`html/head_include`. Do not raise `output_latency.web` to pass a software-rendered test: it delays every sound.

### JavaScriptBridge garbles numbers or bytes
GDScript floats reach JavaScript as 32-bit (`0.1` arrived as `0.10000000149011612`), and a `PackedByteArray` given
to `JavaScriptBridge.create_object("Uint8Array", bytes)` arrives empty. Send numbers as strings (JSON) and bytes as
base64 (`Marshalls.raw_to_base64`); take JS buffers back with `JavaScriptBridge.js_buffer_to_packed_byte_array()`.

## 4. Memory grows from the first click: object picking

In a threads-off Web export the first pointer event starts 2D physics space stepping through viewport object
picking; then every physics tick allocates two WorkerThreadPool groups that are never freed (about 17 MB an hour at
30 ticks/s). Linux builds do not grow, an empty project grows the same way, and turning picking off at run time does
not undo it. Fix: `physics/common/enable_object_picking=false` in `project.godot`, after an audit shows nothing uses
picking. Picking feeds only `CollisionObject2D` and `CollisionObject3D` input (`input_event`, `mouse_entered`,
`mouse_exited`, `mouse_shape_entered/exited`, `_input_event`, `_mouse_enter`, `_mouse_exit`) and a `SubViewport`
with `physics_object_picking`; Control GUI, `_input` and physics queries do not use it.

```sh
# audit; keep the hits on Area2D/Area3D or physics bodies, 2D or 3D (Control also has mouse_entered)
grep -rnE 'input_(ray_)?pickable|physics_object_picking|input_event|mouse_(shape_)?(entered|exited)|_mouse_(shape_)?(enter|exit)' \
  --include='*.gd' --include='*.tscn' --include='*.tres' --include='project.godot' project/
```

Port any real hit to `_input` hit tests; a real pointer route must end the same before and after. With no 2D
physics anywhere, `PhysicsServer2D.set_active(false)` in the first script that runs removes the same growth. Check:
release Web templates return 0 for `OS.get_static_memory_usage()`, so export with `--export-debug`, print it after a
warm-up and after many pointer routes, and compare with picking on and with an empty project.

### JS heap grows while node counts stay flat
Redrawing unchanged geometry each frame (`draw_circle`, `draw_arc` with `queue_redraw()` from `_process`) allocates
GL meshes every time, and the GL handle tables never shrink. Redraw only when geometry changes.

## 5. Threads: "Cross-Origin Isolation" and COOP/COEP

Every Web export, threads on or off, needs a secure context: HTTPS when deployed (plain HTTP works only on
`localhost`/`127.0.0.1`), or the shell stops on "Secure Context - Check web server configuration (use HTTPS)". A
threads-on export also needs SharedArrayBuffer: `Cross-Origin-Opener-Policy: same-origin` plus
`Cross-Origin-Embedder-Policy: require-corp` on every response, or it stops on "Cross-Origin Isolation - Check that
the web server configuration sends the correct headers." or "SharedArrayBuffer - ...". Export threads off unless the
game needs threads; then any static HTTPS server works. Otherwise send both headers, check `isSecureContext &&
crossOriginIsolated` in the deployed page, and where a host cannot send headers turn PWA on with
`progressive_web_app/ensure_cross_origin_isolation_headers=true` (a service worker adds them and reloads once).

## 6. Saves lost after a reload

`user://` is `/userfs/<custom_user_dir_name>` in IndexedDB (database `/userfs`, store `FILE_DATA`, key = full path,
bytes in `contents`). A `FileAccess` write stays in memory until the engine's next sync, so a reload right after the
save can lose it; `OS.is_userfs_persistent()` says `true` all the same, and `JavaScriptBridge.force_fs_sync()`
gives no completion signal. Mirror each save to `localStorage` (synchronous):

```gdscript
const SAVE_PATH := "user://save.json"
const MIRROR_KEY := "my-game/save.json"   # one key per game: all games on the origin share localStorage

func write_save(text: String) -> bool:     # JSON with a "serial" that grows with every write; false: no store took it
	var f := FileAccess.open(SAVE_PATH, FileAccess.WRITE)   # in place: a rename or delete mid-sync aborted the sync
	var saved := f != null and f.store_string(text)         # null or false on failure: the mirror is still tried
	if f != null: f.close()
	if OS.has_feature("web"):
		var storage = JavaScriptBridge.get_interface("localStorage")
		storage.setItem(MIRROR_KEY, text)
		saved = str(storage.getItem(MIRROR_KEY)) == text or saved
	return saved

func read_save() -> String:
	var text := FileAccess.get_file_as_string(SAVE_PATH) if FileAccess.file_exists(SAVE_PATH) else ""
	if OS.has_feature("web"):
		var mirror = JavaScriptBridge.get_interface("localStorage").getItem(MIRROR_KEY)
		if mirror != null and serial_of(mirror) > serial_of(text):
			text = mirror
	return text

func serial_of(text: String) -> int:      # JSON.new().parse(): JSON.parse_string() logs errors on bad input
	var json := JSON.new()
	return int(json.data.get("serial", -1)) if text != "" and json.parse(text) == OK and json.data is Dictionary else -1
```

Games on one origin share `/userfs` and `localStorage`: give each its own `custom_user_dir_name` and mirror key.

## 7. Focus and keyboard

`NOTIFICATION_APPLICATION_FOCUS_IN/OUT` do not fire on the Web: map the original's `Event.DEACTIVATE`/`ACTIVATE`
handling to `get_window().focus_exited`/`focus_entered`, which fire on a tab switch. Flash reports keyCode 13 for
both Enter keys: map `KEY_ENTER` and `KEY_KP_ENTER`.

## 8. Headless smoke test in Chromium

Check over CDP (Node 22+): the port's own first-screen marker, audio suspended before input and running after a real
press, a save that survives a reload sent straight after it, no page error, no off-origin request. Serve on loopback
with `application/wasm` (both headers for threads on). Pass `--use-angle=swiftshader --enable-unsafe-swiftshader` so
every host renders the same, GPU or not (a missing WebGL2 shows as "WebGL2 - Check web browser configuration and
hardware support"), and `--mute-audio`, or headless Chrome plays through the speakers. Read the endpoint from the
stderr line `DevTools listening on ws://...`; attach with `flatten: true` and enable `Runtime`, `Network`,
`WebAudio`, `Page`.

```js
// Example port: STAGE = { w: 400, h: 300 }; its first press plays a sound and writes save 1; it prints (MARK = 'GAME_')
// GAME_FIRST_SCREEN, GAME_SAVE_WRITTEN <n>, GAME_RESTORED <n|none>. Helpers and state come from the surrounding script.
const chrome = spawn(process.env.CHROME ?? 'chromium', ['--headless', '--remote-debugging-port=0', `--user-data-dir=${profile}`,
  '--no-first-run', '--mute-audio', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--window-size=1280,900',
  'about:blank'], { detached: true, stdio: ['ignore', 'ignore', 'pipe'] });   // detached: kill(-pid) ends its helpers too
function onEvent(method, p) {                              // every CDP event of the page session
  if (method === 'Runtime.consoleAPICalled') {             // print() arrives as console.log, engine errors as console.error
    const text = p.args.map(a => a.value ?? a.description ?? '').join(' ');
    if (text.startsWith(MARK)) markers.push({ text, ctx: p.executionContextId });
    if (p.type === 'error' || /SCRIPT ERROR|Parse Error|^ERROR:/m.test(text)) errors.push(text);
  }
  if (method === 'Runtime.exceptionThrown') errors.push(p.exceptionDetails.exception?.description ?? p.exceptionDetails.text);
  if (method === 'Network.responseReceived' && p.response.status >= 400 && !p.response.url.endsWith('/favicon.ico'))
    errors.push(`HTTP ${p.response.status} ${p.response.url}`);
  if (method === 'Network.requestWillBeSent' && !/^(data|blob):/.test(p.request.url) && new URL(p.request.url).origin !== new URL(origin).origin)
    errors.push(`off-origin request ${p.request.url}`);    // whole origins (a prefix lets :8000 pass for :800); recorded only
  if (method === 'Runtime.executionContextsCleared') for (const id in audio) delete audio[id];   // a new document
  if (method === 'WebAudio.contextCreated' || (method === 'WebAudio.contextChanged' && p.context.contextId in audio))
    audio[p.context.contextId] = p.context.contextState;
}
async function click(x, y) {                               // stage coordinates through the centred letterbox (aspect keep)
  const r = JSON.parse(await evaluate('JSON.stringify(document.querySelector("canvas").getBoundingClientRect())'));
  const s = Math.min(r.width / STAGE.w, r.height / STAGE.h);
  const px = Math.round(r.left + (r.width - STAGE.w * s) / 2 + x * s), py = Math.round(r.top + (r.height - STAGE.h * s) / 2 + y * s);
  for (const type of ['mouseMoved', 'mousePressed', 'mouseReleased'])
    await send('Input.dispatchMouseEvent', { type, x: px, y: py, button: type === 'mouseMoved' ? 'none' : 'left', clickCount: 1 });
}
async function route() {                                   // until(pred): the first matching marker; throws on any error
  await send('Page.navigate', { url: `${origin}/index.html` });
  const first = await until(m => m.text === MARK + 'FIRST_SCREEN');   // never the boot splash
  if (!Object.keys(audio).length || Object.values(audio).some(v => v !== 'suspended'))   // Godot made its context at boot
    throw new Error(`audio not suspended before any gesture: ${JSON.stringify(audio)}`);
  await click(100, 75);
  await until(m => m.ctx === first.ctx && m.text === MARK + 'SAVE_WRITTEN 1');
  await send('Page.reload', { ignoreCache: true });        // at once, over several runs: losing the save is a race
  const back = await until(m => m.ctx !== first.ctx && m.text.startsWith(MARK + 'RESTORED'));
  if (back.text !== MARK + 'RESTORED 1') throw new Error(`immediate reload lost the save: ${back.text}`);
  await until(m => m.ctx === back.ctx && m.text === MARK + 'FIRST_SCREEN');
  await click(100, 75);                                    // unlock checked here: a wait before the reload would hide the race
  await until(m => m.ctx === back.ctx && m.text === MARK + 'SAVE_WRITTEN 2');
  for (const end = Date.now() + 10000; !Object.keys(audio).length || !Object.values(audio).every(v => v === 'running'); await sleep(20))
    if (Date.now() > end) throw new Error(`audio not running after the gesture: ${JSON.stringify(audio)}`);   // resume is async
}
```

Software WebGL timings are low fidelity (`UNMASKED_RENDERER_WEBGL` names SwiftShader): never tune game cadence or
audio latency to pass there. The capture blocks no request; prove "no network" where only loopback is reachable.

## 9. Export commands and packaging

Create the `Web` and `Linux` presets once in Project > Export (`export_presets.cfg`); the commands take their names.

```sh
set -e                                       # stop when an import or export fails or times out
mkdir -p build && mkdir build/web build/linux   # must be new: Godot does not create them, old files would hide a failure
timeout 1h godot --headless --path project --import > import.log 2>&1
timeout 1h godot --headless --path project --export-release "Web" "$PWD/build/web/index.html" > web.log 2>&1
timeout 1h godot --headless --path project --export-release "Linux" "$PWD/build/linux/game.x86_64" > linux.log 2>&1
if grep -nE 'SCRIPT ERROR|Parse Error|^ERROR:' import.log web.log linux.log; then exit 1; fi   # Godot can exit 0 after errors
for f in web/index.html web/index.js web/index.wasm web/index.pck linux/game.x86_64; do
  test -s "build/$f" || { echo "missing build/$f"; exit 1; }
done
```

- `FileAccess` raw data: `.json` was exported as is, but `.xml`, `.txt` and `.bin` were missing until listed in
  `include_filter` (`data/*.xml,data/*.txt`). An imported type (`.fnt` a font, `.csv` a translation) exports only
  its import product; for its raw bytes write `<file>.import` as `[remap]` with `importer="keep"`.
- Reproducible PCKs: `editor/export/convert_text_resources_to_binary=false` (binary conversion randomised scene IDs)
  and committed `.import` sidecars and `.uid` files for every asset (a clean import writes new UIDs);
  `include_filter` files can change pack order between builds. If the import crashes (seen with fonts), set
  `editor/import/use_multiple_threads=false`.
- Loading that stops without a message: check the HTTP status of the `.wasm` and `.pck` (section 8 records 400+).
