---
name: flash2godot
description: Ports Flash games (SWF files with ActionScript 3 or ActionScript 1/2) to Godot 4 so they behave like the original. Covers taking a SWF apart (code, bitmaps, sounds, fonts, video), ActionScript-to-GDScript behaviour traps, the Godot Web export, and checking the port against the original running offline. Use when porting, preserving or rebuilding a Flash or SWF game in Godot, extracting assets or code from a SWF, translating AS3 or AS2 to GDScript, or when a ported game behaves, sounds or times differently from the original.
license: MIT
compatibility: The bundled script needs Python 3.10+. A port needs Godot 4.3 or later (written against 4.7.2) with matching export templates, Java with JPEXS FFDec, and a way to run the original offline (a Flash Player projector or Ruffle).
metadata:
  version: "1.0.0"
  repository: "https://github.com/norrbacka/flash2godot"
---

# Flash to Godot

Port a Flash game to Godot 4 so that it plays like the original, checked against the original
itself. This skill does not cover remastering; keep the faithful port as the base and put anything
new in a separate layer.

## Workflow

Copy this checklist into the port's notes and work through it in order.

```text
- [ ] 1. Inventory every SWF and every file the game loads        -> swf-extraction.md
- [ ] 2. Too big for one session? Plan the split now                -> large-ports.md
- [ ] 3. Identify the script VM of each SWF (AS3 or AS1/2)          -> below
- [ ] 4. Decompile the code and export the media                    -> swf-extraction.md
- [ ] 5. Run the original offline so you can measure it             -> compare-with-original.md
- [ ] 6. Write down the behaviour, with source citations            -> below
- [ ] 7. Port the smallest playable loop, then the rest             -> as3-to-gdscript.md
- [ ] 8. Compare with the original through real input               -> compare-with-original.md
- [ ] 9. Export for Web and desktop; test the Web build in a browser -> godot-web.md
```

**Step 1.** Run the bundled inventory on each SWF (paths are relative to this skill's folder):

```sh
python3 scripts/swf_inventory.py path/to/game.swf > inventory.json
```

It reads the file as data and never runs it. It reports the SWF version, stage size, frame rate,
tags, symbol classes, sounds with their declared sample windows, ABC blocks, AVM1 code, fonts, and
URLs and file names found in the bytecode (a heuristic list: names built at run time are missed).
Then search the decompiled code for every URL, `Loader`, `URLLoader`, `loadMovie` and embedded
path, and collect those files too: a game that loads a file you do not have will fail later in a
way that looks like a port bug.

**Step 3.** A `DoABC` tag means AS3 code; the ActionScript3 flag in FileAttributes only names the
VM. AS1/2 code sits in `DoAction` and `DoInitAction` tags, in button actions (`DefineButton`,
`DefineButton2`) and in clip event actions (`PlaceObject2`, `PlaceObject3`, `PlaceObject4`). Call a
SWF asset-only only when it has no ABC, every inventory AVM1 count and `unread` is 0, and FFDec's
`-dumpAS2` lists nothing (the inventory does not read PlaceObject4 clip actions). Most of
`as3-to-gdscript.md` assumes AS3; for AS1/2, work from the action and timeline code and from
observed play in the original.

**Step 6.** Before porting, write a short spec of what the original does: states and how they
change, timers and frame events, constants, texts verbatim, sounds and when they play, saves.
Cite the source for each rule as `Class.method:line` (or tag and frame for timeline code). Settle
anything the code cannot answer by measuring the original. The spec is what you port from and what
you test against.

**Step 7.** Get one complete loop playable end to end first (title, one round, its end), then
port along the route a player takes, riskiest mechanisms first.

## Rules

1. **The original is the specification.** Port from the decompiled source and from measurements
   of the running original, never from screenshots or memory.
2. **Keep its behaviour, quirks included.** Typos, odd timings and original bugs stay unless the
   person you port for decides otherwise. Record each deliberate difference in one list, with the
   source it departs from.
3. **Add nothing.** No new screens, save slots, credits, date gates or settings the original lacks.
4. **Model each mechanism once.** Pointer input, clocks, tweens, object teardown and audio each
   get one model built from the source; route every screen through it instead of patching screens.
5. **Test through real input** (mouse and key events through the engine or the browser), never by
   calling game functions directly.
6. **Compare with the original, not with the port.** A test whose expected value came from the
   port proves nothing.
7. **Let a fresh session check the work.** The session that wrote a part should not be the one
   that declares it done.
8. **Respect the rights.** Port only games you may port. Keep originals and everything extracted
   from them out of public repositories unless their distribution is allowed. Run old SWFs and
   players with networking off: their servers may now belong to someone else.

## Traps that cost the most

Each line names the trap; the reference has the fix.

- AS3 `Number` is a 64-bit float, but Godot `Vector2`, `Rect2` and `Transform2D` are 32-bit in
  standard builds; keep game maths in `float` variables (as3-to-gdscript.md).
- Flash mixes clocks (frame events, `Timer`, `getTimer()`, `Date`) and handles a late frame
  differently from Godot's capped `delta`; drive each from the clock the source reads
  (as3-to-gdscript.md).
- Tween and signal libraries (TweenLite, eaze, Starling's Juggler, as3-signals) have their own
  overwrite, delay, completion and listener-order rules; reimplement them, do not approximate
  them with Godot tweens (as3-to-gdscript.md).
- Flash mouse rules (`mouseEnabled`, `mouseChildren`, OVER/OUT/ROLL, CLICK on the same target,
  re-targeting when the display list changes under a still pointer) belong in one input router
  (as3-to-gdscript.md).
- Teardown order: Starling `dispose()` does not free the object; stop tweens, timers, callbacks
  and sounds in the source's order before freeing a node (as3-to-gdscript.md).
- Embedded MP3 sounds declare a seek offset and sample count; a decoder returns more than that
  window, so play the declared window (swf-extraction.md).
- Godot Web exports: sound needs a user gesture, memory can grow per physics tick with object
  picking enabled, and threaded exports need two HTTP headers (godot-web.md).
- Software rendering in a container runs slower than real time; record load and frame rate beside
  every timing figure and never "fix" the game to suit the measurement (compare-with-original.md).
- An agent exiting 0 is not a result: check the claim it wrote in its report (large-ports.md).

## References

Read a reference when the workflow step or a trap points to it.

| File | Open it when |
|---|---|
| [swf-extraction.md](references/swf-extraction.md) | inventorying, decompiling, exporting bitmaps, fonts, sounds or video |
| [as3-to-gdscript.md](references/as3-to-gdscript.md) | writing GDScript for ported behaviour, or the port differs in maths, timing, events or input |
| [godot-web.md](references/godot-web.md) | the Web export misbehaves: size, sound, memory, threads, saves, focus |
| [compare-with-original.md](references/compare-with-original.md) | running the original, deciding what counts as the same, testing the port against it |
| [large-ports.md](references/large-ports.md) | the port needs several sessions or several agents |

## The script

`scripts/swf_inventory.py` uses only the Python standard library and is non-interactive. Exit 0:
parsed completely; exit 1: parsed with problems, listed in the JSON's `problems`; exit 2: usage
error, with a message on stderr and no JSON. Lists are capped at 20 items; `--max-items 0` prints
everything. `python3 scripts/swf_inventory.py --help` documents every field. Copy it into the port's own `tools/` folder so the port does not depend on the skill
being installed.

## Without a shell

A chat-only model can read pasted decompiled code, write the spec and translate code. It cannot
run the inventory, the original or Godot: ask the person you work with to run the commands from
the references and paste back the output, and record who observed each result.
