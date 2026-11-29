# AS3 to GDScript: behaviour traps and fixes

Open this when ported code runs but behaves differently from the Flash original. Godot facts were seen in Godot 4.7.2
(check yours). Library facts describe commonly shipped decompiled copies; games often bundle patched ones, so confirm
each in your game's copy. Names in snippets that are neither Godot nor Flash API are your own port code.

## Contents
1 Numbers and strings · 2 Arrays, objects and sort · 3 Clocks: ENTER_FRAME, Timer, getTimer and the Godot frame ·
4 Frame scripts and the display list · 5 Event dispatch · 6 Pointer, hit testing and keyboard · 7 Date and time ·
8 Random and particles · 9 Tween libraries · 10 Physics engines and frameworks · 11 ActionScript 2 (AVM1)

## 1. Numbers and strings
| AS3 | GDScript trap | Do this |
|---|---|---|
| a `Number` in `Vector2`, `Rect2`, `Transform2D`, `Color`, `PackedFloat32Array`, a node's `position` or `rotation` | float32: `Vector2(0.1, 0).x == 0.1` is false, and so is `node.rotation == 0.1` after setting it | keep values that logic reads back in `float` scalars or `PackedFloat64Array`; write node properties only to draw |
| `var i:int = e`, `int(e)`, `e \| 0`, a `Vector.<int>` write; `uint` | `int` is 64-bit and wraps only at 64 bits; `int(NAN)`, `int(INF)` and `int(1e20)` are -9223372036854775808 | `As3.to_int32(e)` at every such assignment, then `& 0xFFFFFFFF` for `uint` |
| `a * b + c` on `int`s (hashes, home-made random) | the opcode decides: `multiply` and `add` compute in binary64 (bits above 2^53 lost) and coerce later; `multiply_i` and `add_i` wrap each result to 32 bits; a GDScript `int` product of two 32-bit values is exact | follow the p-code per operation: `As3.to_int32(float(a) * b + c)` for binary64 ops; for `_i` ops `to_int32` the operands, compute in `int`, wrap each result (`n & 0xFFFFFFFF`, minus 4294967296 if at least 2147483648), never through the float-typed `to_int32` |
| `Math.round(x)` | `round()` sends halves away from zero; `floorf(x + 0.5)` gives 1 for 0.49999999999999994 and +0 for -0.5 | NaN, infinities and whole values unchanged; -0.5 to -0 give -0 (`-z` with `var z := 0.0`); else `floorf(x)`, plus 1 when `x - floorf(x) >= 0.5` |
| `<<`, `>>`, `>>>`, `&`, `\|`, `^` | 64-bit, and the shift count is not masked: `1 << 32` is 4294967296 (AS3 gives 1) | `to_int32` each operand, mask the count with `& 31`, wrap a `<<` result with `to_int32`, mask the left side of `>>>` with `0xFFFFFFFF` |
| `Math.min`, `Math.max` with a `NaN` (fresh `Number` fields are `NaN`) | order-dependent: `min(NAN, 1.0)` is nan, `min(1.0, NAN)` is 1.0, `minf(NAN, 1.0)` is 1.0 | return `NAN` when either argument `is_nan()`, as AS3 does |
| numeric literals | not always the nearest double: `9007199254740991.0 == 9007199254740990.0`, `0.017453292519943295 != PI / 180.0`; a `0.0` and a `-0.0` literal in one function share one constant, and `-1.0 * 0.0` folds into it | integers as `int` literals; constants computed from exact parts; `-0` from a variable (`var z := 0.0`, then `-z`); fixtures as IEEE bits (`PackedByteArray.decode_double`) |
| `String(n)`, `"" + n`, `trace(n)` | `str(100.0)` is `"100.0"`, `str(0.1 + 0.2)` is `"0.3"`, `str(NAN)` is `"nan"` | `As3.num_to_string(n)`: `"100"`, `"0.30000000000000004"`, `"NaN"` |
| `n.toFixed(2)` | `"%.2f" % 0.125` is `"0.12"` (exact ties to even); ECMAScript `toFixed` gives `"0.13"` | probe exact ties in the original player and port its rule |
| `Number(s)`, `int(s)`, `parseInt(s)` | `"a1b2c3".to_int()` is 123, `"1e3".to_int()` is 13, `"abc".to_float()` is 0.0, `" 12".is_valid_float()` is false | write the AS3 parser: `Number()` trims spaces, reads `0x` hex, gives `NaN` on junk (then `int()` gives 0); `parseInt` stops at the first bad character |
| `s.replace("-", "+")`, `s.substr(-2)`, `s.substring(5, 2)` | `replace` replaces every match (AS3: the first only); `"hello".substr(-2)` is `""`; nothing swaps reversed bounds | splice the first match; resolve negative and reversed indexes as AS3 does, then `substr` |

```gdscript
# as3.gd: matches JavaScript x | 0 and String(x) on 5,040 test doubles, except the last digit
# of a few 16- or 17-digit values; AVM2 follows the ECMAScript rules, so probe ties in your player
class_name As3

static func to_int32(x: float) -> int:           # toward zero, wrap to 32 bits; NaN, Infinity -> 0
	if is_nan(x) or is_inf(x):
		return 0
	var n := int(fmod(floorf(x) if x >= 0.0 else -floorf(-x), 4294967296.0))
	if n < 0:
		n += 4294967296
	return n - 4294967296 if n >= 2147483648 else n

static func num_to_string(x: float) -> String:   # String(x), trace(x), "" + x
	if is_nan(x) or is_inf(x):
		return "NaN" if is_nan(x) else ("Infinity" if x > 0.0 else "-Infinity")
	if x == 0.0:
		return "0"
	var part := String.num_scientific(absf(x)).split("e")  # round-trip digits, maybe an exponent
	var n := part[0].find(".") if "." in part[0] else part[0].length()
	n += part[1].to_int() if part.size() > 1 else 0
	var digits := part[0].replace(".", "")
	n -= digits.length() - digits.lstrip("0").length()
	digits = digits.lstrip("0").rstrip("0")       # now |x| = 0.<digits> * 10^n
	var k := digits.length()
	var s := digits.left(1) + ("." + digits.substr(1) if k > 1 else "") \
		+ ("e+" if n > 0 else "e-") + str(absi(n - 1))   # exponent form
	if k <= n and n <= 21:
		s = digits + "0".repeat(n - k)
	elif n > 0 and n <= 21:
		s = digits.left(n) + "." + digits.substr(n)
	elif n > -6 and n <= 0:
		s = "0." + "0".repeat(-n) + digits
	return "-" + s if x < 0.0 else s
```

## 2. Arrays, objects and sort
### sort, sortOn and Vector.sort put equal keys in another order
AVM2 sorts with its own quicksort, so equal keys land in another order than with `sort_custom`, and a random
comparator consumes a different number of draws. Translate `ArraySort::qsort` from avmplus (`core/ArrayClass.cpp` in
adobe/avmplus), comparator call order included; check it in the original with records that share keys.

### Out-of-range reads, number keys and enumeration order
| AS3 | GDScript | Do this |
|---|---|---|
| `a[-1]` is `undefined` | the last element | read through a helper that returns your `undefined` sentinel |
| `a[i]` past the end is `undefined`; `a[a.length + 2] = v` extends with holes | an error: the function returns its default (0, null) and its caller carries on | the same helper; `resize()` before such writes |
| `a.indexOf(1.0)` finds `1` (one Number type) | `[1].find(1.0)` is -1 and `[1].has(1.0)` false, though `1 == 1.0` | store whole numbers as one type |
| `o[1]`, `o["1"]` and `o[1.0]` are one Object key | three `Dictionary` keys: `{1: x}.has(1.0)` is false | normalise keys at every access (`String` for Object keys) |
| a `Dictionary` keyed by an object uses identity | `Array` and `Dictionary` keys compare by value | key by an `Object` or an integer id |
| `for (k in o)` follows hash-table order, not insertion order | insertion order | where a result depends on it, record the order in the original over several launches |

## 3. Clocks: ENTER_FRAME, Timer, getTimer and the Godot frame
### Which clock drives this behaviour?
List every driver at its call site with its unit: `ENTER_FRAME` at `stage.frameRate` (code sets it; the SWF header
rate is rarely the running rate), framework fixed steps, Starling's juggler, tween tickers, `Timer`, `setTimeout`,
`setInterval`, `getTimer()` deadlines, `Date`, sound completion. Keep the domains apart; set `application/run/max_fps`
only after tracing every rate setter, never below the fastest rate the game runs at.

### Godot's frame order is not Flash's
| Flash Player, one frame | Godot, one main-loop iteration (seen in 4.7.2) |
|---|---|
| mouse, keyboard and `Timer` handlers run between frames as events arrive | buffered input: `_input` in reverse tree order until one marks it handled, no hit test; then the GUI phase |
| `ENTER_FRAME` to every listener | 0 to 8 physics steps: `physics_frame`, then `_physics_process` in tree order |
| new timeline children constructed, then `FRAME_CONSTRUCTED` | `process_frame`, `_process` by `process_priority` then tree order; a `Timer` node fires at its tree position |
| frame scripts | `call_deferred` calls queued by `_process`, then `SceneTreeTimer` timeouts, then `create_tween()` steps |
| `EXIT_FRAME`, `RENDER` (only after `stage.invalidate()`), draw | `queue_free` deletions, draw |

Make one clock autoload with the lowest `process_priority` the only reader of time. Its `_process` ignores `delta`,
reads injectable sources (`Time.get_ticks_msec()` for `getTimer`, `get_ticks_usec()` for timers,
`get_unix_time_from_system()` for `Date`), delivers due timers, then at most one source frame, with the drivers in
the order measured in the original. Use no Godot `Timer`, `SceneTreeTimer`, `Tween` or `_physics_process` for them.

### Capped delta and late Timer ticks after a stall
After a 0.5 s busy loop `_process` got about 120 ms and `_physics_process` ran 8 steps
(`physics/common/max_physics_steps_per_frame`); after 2 s, about 145 ms (seen in 4.7; check yours). Never sum `delta`.
Do what Flash does, once, in the clock: one `ENTER_FRAME` after the stall, no replay; each late `Timer` or
`setTimeout` fires once at delivery (ticks coalesce); what a late callback schedules counts from delivery. A timeline
synchronised to streaming sound may skip pictures to keep up: record sound position, scripts run and pictures shown
across a stall in the original, and port catch-up and skipping apart.

### A Godot Timer cannot stand in for a Flash Timer
A `Timer` node fires at most once per frame (a 1 ms `Timer` fired exactly once per frame at 60 fps), mid tree walk; a
`SceneTreeTimer` created right after a long frame can expire with zero elapsed time. Keep integer-millisecond due
times and first-fire delays in your own scheduler, with no epsilon that can deliver twice in one pump. Measure in the
original where the first interval starts, how delays shorter than a frame deliver and the order of timers due in one
pump (creation order where measured). Record host load next to every measured callback interval, and repeat the
measurement on an idle host before changing the scheduler.

### getTimer(), framework deltas and fixed steps
`getTimer()` is whole milliseconds since the runtime started, shared by loaded child SWFs: keep deadlines as `int`.
Feed each framework clock the delta it computes. For Starling, port the call that feeds `advanceTime` from the game's
copy: timestamp origin, unit conversion, subtraction order and any clamp (stock Starling divides `getTimer()` by 1000
before subtracting and caps at 1 s); compare juggler position and shown frame across a stall over 1 s. A Citrus-style
engine's `Date` delta is uncapped (negative after a clock change); eaze's ticker counts integer `getTimer` milliseconds.
Keep accumulators in long-lived objects across state switches. Advance gameplay and every consumer of a random stream
on the source driver (its fixed step if it has one), never once per rendered frame.

### Focus loss: Event.DEACTIVATE and Event.ACTIVATE
Clocks pause differently: an engine can stop simulation and sound while its tweens and `Timer`s run on, and a handler
may re-add its listener only on some paths. Mirror the handlers per clock from `NOTIFICATION_WM_WINDOW_FOCUS_OUT` and
`_IN`; test two round trips in play and two while paused, with a key or the button held, on native and Web builds.

## 4. Frame scripts and the display list
### addFrameScript(9, frame10): frame indexes are 0-based
Decompiled timeline code is methods (`frame1`, `frame10`) that the constructor registers with
`addFrameScript(index, method, ...)`; the index is 0-based, `gotoAndStop` and `currentFrame` count from 1, Starling
`MovieClip` from 0. Measured in Flash Player: `gotoAndStop(0)` or a negative frame shows frame 1, past the end shows
the last. Measure when a `gotoAndStop` from code runs the target frame's script and builds its children, and test
what a seek shows and plays, not the label map.

### ENTER_FRAME keeps firing after removeChild
`ENTER_FRAME` is a broadcast event: every display object with a listener gets it, on the display list or not, until
the listener is removed, while Godot `_process` runs only inside the tree. Keep frame listeners in your own driver
list, and keep a removed object ticking where the source never removes its listener.

### _ready is not ADDED_TO_STAGE
Godot runs `_enter_tree` parent first on every entry, `_ready` children first and once, `_exit_tree` children first
(seen in 4.7.2). Flash dispatches `ADDED`, `ADDED_TO_STAGE` and `REMOVED_FROM_STAGE` synchronously inside `addChild`
and `removeChild`, the last while the object is still on the stage. Implement the source's phases yourself
(construct, added to stage, show, frame, hide, remove, dispose, re-entry) and attach each listener where the source
does. `visible` is not membership.

### addChild(existing) is not add_child
Flash `addChild` of a parented object moves it (to the top of the same parent, or to the new one) and keeps its local
transform. Godot `add_child` of a parented node fails with `Can't add child ..., already has a parent`, and
`reparent()` keeps the global transform by default. Use `reparent(new_parent, false)`, and `move_child(node, -1)` for
a re-add to the same parent. Child index 0 draws first in both.

### Property setters quantise and normalise
Logic that reads a display property back sees what the setter stored. Flash keeps `x` and `y` in whole twips (1/20
px), so `x += 0.01` never moves; `alpha` and colour multipliers in 1/256 steps; `rotation` wrapped into -180..180.
Starling's `rotation` wraps into ±π; a Starling `SubTexture`'s `width` is the cropped size, an `Image`'s the frame
size; a Citrus `playing` assignment dispatches every time, even unchanged. Port each setter whose value logic reads
back, after probing positive and negative fractions in the original.

### Starling dispose() does not free; queue_free() does; teardown order
A disposed AS3 object that a tween, callback or closure still references keeps working; `queue_free()` destroys the
node, and later access fails with `previously freed`. Keep the pending job's model effect (the score still credits)
and reach the node through a `WeakRef`. Before clearing or reusing a container, trace each tween, job and sound its
content started to where the source ends it (an explicit stop, a removal, natural completion): retire there only what
the source ends, without completion callbacks unless the source runs them, and give the rest a longer-lived owner. On
a native window close, a path the browser original never had, stop the clock and scheduler, retire receivers, then
stop audio. Autoloads survive `reload_current_scene()`: reset each where the source restarts.

## 5. Event dispatch
### Godot signals do not run in AS3 order
Godot signals run in connection order, still call a listener disconnected during the emission, skip one connected
during it, and refuse a second connection of a callable with an error (seen in 4.7.2). Write one small synchronous
dispatcher per family the game uses, and pin it against the game's copy with a repeated add, a removal during
dispatch and a nested dispatch.

| Family | Order and rules |
|---|---|
| Flash display-list events | capture (stage down), target, then bubble (parent up) if `bubbles`, along the ancestors at dispatch start; higher `priority` first, then add order; a repeated add of one listener, type and phase is ignored; a listener added on the current node misses this phase, one removed still runs; `stopPropagation` ends after the current node, `stopImmediatePropagation` at once |
| `useWeakReference = true` | an anonymous-function listener can be collected at any GC, so the original drops it at a random time; keep it strong and record that choice |
| as3-signals | prepends, so newest first: `add(a)`, `add(b)`, `addOnce(c)`, `add(a)`, `dispatch()` runs c, b, a; one slot per listener (a repeated `add` returns it; `add` after `addOnce` throws); dispatches a snapshot, so a listener removed meanwhile still runs; a once-slot is removed before its call; nested dispatch recurses at once; no `catch`, so a throwing listener stops the rest |
| Starling `EventDispatcher` | appends, so oldest first; bubbling snapshots the target-to-root chain; `currentTarget`; stopping propagation |
| Citrus-style sound events | a live vector that accepts duplicates |
| PureMVC | synchronous; observers in registration order over a list copied per send; one command class per notification (a repeated `registerCommand` replaces it); a `MacroCommand` runs its subcommands in add order; nested sends finish at once |

### call_deferred changes the outcome
Never use `CONNECT_DEFERRED` or `call_deferred` as a blanket substitute: a manager that dispatches "complete" before
setting its own flag lets the callback see the old flag. Keep the original's order even where it looks wrong,
including the order of sound, display, save and exit inside one handler.

### An AS3 throw vs a GDScript runtime error
An uncaught AS3 error unwinds to the nearest `catch` or out of the handler the runtime called. A GDScript runtime error
ends only the failing function, which returns its default (0, null), and the caller carries on (seen in 4.7.2). Find
any `catch`, trace which later statements and listeners still run, measure that boundary in the original, and decide.

## 6. Pointer, hit testing and keyboard
### The press reaches the wrong object
Godot does not route by Flash rules: `_input` runs first, with no hit test, in reverse tree order (children before
parents) until a handler calls `get_viewport().set_input_as_handled()`; only an unhandled event reaches the GUI phase,
where mouse filters act. Draw order and `z_index` do not decide `Control` input, `MOUSE_FILTER_IGNORE` on a parent
does not disable its children, touch arrives as emulated mouse (`device = -1`), and a `Control` scaled to 0 is stored
as 1e-5 and stays clickable (seen in 4.7.2). Send every press, release, move, hover, wheel and drop, tests included,
through one router with Flash's rules: the frontmost visible, mouse-eligible `InteractiveObject` receives (a `Shape`
or `Bitmap` belongs to its enclosing one; `alpha = 0` stays live); `mouseEnabled = false` removes only that object as
a target, so its children or what lies beneath still receive; `mouseChildren = false` makes the container receive
for its children; events bubble through the parents connected at that moment.

### Hover and out events when the display list changes under a still pointer
Flash re-targets whenever the display list changes under the pointer (show, hide, add, remove, move, reorder, enable,
disable), not only on motion, in this order: `MOUSE_OUT` bubbling from the old target, `ROLL_OUT` on objects left,
`ROLL_OVER` on objects entered, `MOUSE_OVER` bubbling. Re-target after every display-list change, and measure the
order inside each list.

### CLICK vs MOUSE_UP, and presses through loaders
`CLICK` fires only when press and release hit the identical target, never a common ancestor; `MOUSE_UP` fires on the
release target even when the press began elsewhere. Keep the handlers apart; never route every left release to exits.
Probe each loader and fade in the original with a press and a release while it fades in, stays and leaves, then block
or pass each as the source does.

### Which shape does the hit test?
Trace the predicate that owns each hit: a `SimpleButton`'s hit state, a `hitArea` sprite (often invisible),
`hitTestPoint(x, y, shapeFlag)` (stage coordinates; `shapeFlag = false` tests the bounding box), `hitTestObject`
(bounding boxes), `BitmapData.hitTest` (an alpha threshold). Flash tests vector fills, not pixels: rebuild the
authored fills and strokes at fractional size, use bitmap alpha only where the source tests alpha, and never union
bounds or integer rectangles; `width` and `height` come from the current art and frame. `BitmapData.getPixel` outside
the bitmap returns 0 on every side (measured): never clamp to the edge pixel.

### Starling touch rules
Hit-test by display order, `touchable` and `visible`, against untrimmed rectangles in local space (a rotated image
does not take its empty corners); images intercept presses, zero-size particle bounds do not; half-open rectangles
stay half-open; only the left button becomes a touch. One primary contact: its target is chosen on BEGAN or HOVER and
kept for MOVED and ENDED; the queue drains on the next advance; native events are ignored while Starling is stopped; a
button has a drag tolerance (50 units in one copy) and keeps a captured press when it fades or is disabled.

### Pointer coordinates are float32
Event positions, `get_global_mouse_position()`, `to_local()` and the viewport transform are float32, and the fitted
viewport is rounded to whole pixels, so its scale is not exactly window size over stage size (seen in 4.7.2). Rebuild
stage coordinates in `float` scalars from the window pixel position and your own view rectangle
(`LOGICAL_W * (px - view_x) / view_w`), sample to integers where the source does, then hit-test. Godot merges mouse
motion into one event per frame (`Input.use_accumulated_input` is true) where Flash dispatches `MOUSE_MOVE` per system
event: set it to false where the source draws or drags per move. Test both sides of every drag threshold.

### Wheel, cursor and keys
- One wheel notch gave `delta` 3 in Flash Player (measured), which a game may scale again. Port right-button listeners
  and custom `ContextMenu` items where the source has them, after trying the gesture in the original; suppress the
  browser menu only where they need it. Map the hand cursor per handler, its state on disable included.
- Flash gives keyCode 13 for both Enter keys (Godot `KEY_ENTER`, `KEY_KP_ENTER`). Letters and digits share codes with
  Godot's `keycode`; arrows (Flash 37 to 40), Escape and modifiers do not.
- Flash repeats `KEY_DOWN` while a key is held; Godot marks repeats `echo` and `is_action_just_pressed()` skips them,
  so pass echoes where the source counts `KEY_DOWN`. Draw no focus outline when the source sets
  `stage.stageFocusRect = false`, and test every key on the native and the Web build.

## 7. Date and time
### Godot Time vs AS3 Date
| AS3 `Date` | Godot `Time` (seen in 4.7.2) |
|---|---|
| `getMonth()` 0 to 11; `getDay()` 0 is Sunday | `month` 1 to 12; `weekday` 0 is Sunday |
| `new Date(y, m, d)` is local time with that date's zone offset | `get_unix_time_from_datetime_dict()` reads the dictionary as UTC: a local one read back came out 3,600 s ahead in CET |
| `getTimezoneOffset()`: -60 in CET winter, -120 in summer | `get_time_zone_from_system().bias` is +60 (opposite sign), and only the current offset |
| `getTime()`, `Date.time`: milliseconds | `get_datetime_dict_from_system()` has whole seconds |

Put civil time behind an injectable clock in milliseconds, sampled exactly where and when the source samples it, with
no new timers or polling. Compute local fields from UTC milliseconds with the offset valid at that instant: on the Web
`JavaScriptBridge.eval("new Date(%d).getTimezoneOffset()" % ms)`, on Linux `date -d @<seconds> +%z`. Where the source
compares milliseconds, bracket a dictionary sample with fractional `get_unix_time_from_system()` samples. Test at
local midnight and +1 ms, in several zones, on both sides of a DST change.

### Calendar locks and game days
Add no calendar, date lock or day cap the source lacks: game "days" are often elapsed cycles. Port the source's `Date`
construction exactly (constructor, local midnights, strict `>` or `>=`, the fallback outside the window). A rule for a
past release window may block content today or never fire: keep the source rule and its fallback as the default, reach
gated content in tests through the injected clock (not the source's own setter, which may clamp), and change the
default only when the person you port for decides.

## 8. Random and particles
### Math.random() vs randf()
`Math.random()` returns [0, 1); `randf()` can return 1.0 (seen in 4.7.2): use `rng.randi() / 4294967296.0` on an
injected `RandomNumberGenerator`. `Math.random()` has no seed, so parity means the same number, order and consumer of
draws: route every draw through the injected RNG, draw on the source driver, and add no draw (a preview draw shifts
every later one).

### Particles are gameplay
Port particle systems as the source's equations on CPU arrays with the injected RNG, not as `GPUParticles2D` or
`CPUParticles2D`: emission residue, lifetime sampling (fresh slots start at `NaN`), dead-swap order, colour clamps.

## 9. Tween libraries
### Godot Tween is not the game's tween library
`Tween.kill()` emits no `finished`, a tween cannot be reused, and it steps on Godot's capped delta after every
`_process` (seen in 4.7.2). Reimplement the game's library as an exact state machine in your scheduler, on the clock
that library reads, after answering from the decompiled copy: overwrite mode (none, per property, whole target),
default, static or not; what chain calls append and which link `easing`, `onUpdate`, `onComplete` bind to; when start
values are read; easing family, constants, default; callback order, and end values set exactly before `onComplete`?
Does an aborted tween run `onComplete`, do pause and resume keep delays, does raw overshoot reach `onUpdate`, does
`alpha` drive `visible`? Which clock, millisecond rounding and focus-loss behaviour?

### eaze, Starling Juggler, TweenLite and TweenMax
- eaze: overwrite is target-wide, even across properties; chained links start without overwrite; `easing`, `onUpdate`
  and `onComplete` bind to the last link, so in `eaze(p).to(0.2, {x: 18}).delay(0.7).onComplete(f)` `f` runs after
  the wait; default easing Quadratic.easeOut; the stock Elastic is built with (0.1, 0.4); its own ENTER_FRAME ticker
  counts integer `getTimer` milliseconds; `visible` turns false once `alpha` is about 0.001; not paused on deactivation.
- Starling `Juggler` and `Tween`: onStart, property writes, onUpdate, removal, onComplete; a negative `advanceTime`
  rewinds; start values are captured at start.
- TweenLite v11: the default `overwrite` is 1 (every tween of the target) until `OverwriteManager.init()` runs, which
  TweenMax does with 2 (AUTO: overlapping properties only). The mode is static, so a host and a loaded SWF with their
  own class copies can differ. `from()` tweens render their start values at once; the default ease is Quad.easeOut.

### Start values, interruptions and owned properties
Read a tween's start value when the source reads it, and reverse an interrupted transition from its current value (a
half-open panel must not jump to fully open). A tween owns only the properties it animates. Sample every easing at
0.1, 0.25, 0.5, 0.75 and 0.9 against the decompiled formula, and keep each library's family separate. In callbacks
that capture nodes, check `is_instance_valid()` or hold a `WeakRef`.

## 10. Physics engines and frameworks
### Do not replace a bundled engine with Godot nodes
Translate bundled physics, collision, pathfinding and framework code statement by statement instead of using
`RigidBody2D`, `CharacterBody2D`, `Area2D` or `NavigationServer2D`: fidelity depends on their order and arithmetic.
For pathfinding keep the source's walk polygons, line-of-sight test, vertex search and tie order, and compare a
route's intermediate vertices, not only its end.

### b2Vec2 is binary64; Vector2 is float32
Box2DFlash's `b2Vec2` and `b2Mat22`, like every library vector, hold `Number`s. Port them as your own class with
`float` fields (or `PackedFloat64Array` pools), never `Vector2` or `Transform2D`, and keep reference semantics: a
library getter may return the body's own vector, which code then mutates, while a `Vector2` is a copied value.

### Cyclic object graphs leak under reference counting
Bodies, contacts and joints reference each other, and reference counting never frees a cycle. Give each translated
world an arena that holds its bodies, contacts and joints and breaks their links when the world goes; check that
repeated level entry and exit keep `Performance.get_monitor(Performance.OBJECT_COUNT)` flat.

### Framework details that change outcomes
- Flixel: copy its culling (a transformed circumradius except at unit scale, tested against the active camera's own
  width) and the signed 1e-7 `FlxSprite.draw` adds before its integer copy, or edge fragments vanish and sprites draw
  a pixel off.
- Starling `MovieClip` plays its texture vector in the given order; `TextureAtlas.getTextures(prefix)` is what sorts,
  case-insensitively and lexically (`frame10` before `frame2`). `setFrameDuration`, adding or removing a frame and an
  `fps` change recompute start times as running sums; the `currentFrame` setter redraws at once.
- Starling blends are premultiplied: its multiply is (DST_COLOR, ONE_MINUS_SRC_ALPHA), while `blend_mul` in Godot's
  Compatibility renderer is (DST_COLOR, ZERO). Write it as a shader after a `BackBufferCopy`.
- A child SWF loaded with `new ApplicationDomain(null)` gets its own class copies and statics; with no domain given, a
  class the parent defines resolves to the parent's copy. Keep statics (tween modes, singletons) per defining domain.

## 11. ActionScript 2 (AVM1)
These rules come from the Flash documentation; probe each in the player version your SWF targets.
- In SWF 6 and earlier, identifiers are case-insensitive and `undefined` is 0 in arithmetic; from SWF 7 they are
  case-sensitive and `undefined` gives `NaN`. Read the version from the SWF header.
- `this` in a button's `on (release)` handler is the timeline holding the button; in a clip's `onClipEvent ()` it is
  the clip.
- `setInterval` belongs to no clip: it keeps calling after the clip is removed, until `clearInterval`.
- `removeMovieClip()` does nothing to a clip at a negative depth (placed in the authoring tool) until `swapDepths()`
  moves it to a positive one.
- In a loaded SWF, `_root` is the loader's root unless the loaded clip sets `_lockroot = true`; `_global` is shared by
  every SWF in the player. `_alpha` is a percentage (0 to 100); `_xscale` and `_yscale` are signed percentages (100 is
  natural size, negative mirrors): divide by 100, keeping the sign and magnitudes above 1.
