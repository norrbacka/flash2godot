# flash2godot

**An Agent Skill for porting Flash games to Godot 4 so they behave like the original.**

Many Flash games survive only as SWF files that no current browser plays. flash2godot gives a
coding agent the technical knowledge it needs to turn such a game into a Godot 4 project with the
same rules, timings, texts, input and sound, playable in a modern browser and as a desktop
program. It is a lookup skill, not a converter: a short workflow plus focused references the agent
opens when it hits a specific problem.

It was distilled from six ports of ActionScript 3 Flash games from the early 2010s, done with
coding agents.

## What is inside

```text
skills/flash2godot/
├── SKILL.md                      workflow, rules, the traps that cost the most
├── references/
│   ├── swf-extraction.md         inventory, decompiling, bitmaps, fonts, sounds, video
│   ├── as3-to-gdscript.md        ActionScript behaviour that GDScript does differently
│   ├── godot-web.md              Godot 4 Web export problems and fixes
│   ├── compare-with-original.md  running the original offline and testing the port against it
│   └── large-ports.md            splitting a big port over several agent sessions
└── scripts/
    └── swf_inventory.py          a first look inside a SWF, without running it
```

## Install

The skill follows the open [Agent Skills](https://agentskills.io/specification) format. The skill
folder is `skills/flash2godot/`; copy or link that folder, not the whole repository, if you install
by hand. Install a tagged release (`v1.0.0` below; use the latest tag), and read the skill and its
scripts before you activate it or run anything from it. For the copy routes, fetch the tag first:

```sh
git clone --depth 1 --branch v1.0.0 https://github.com/norrbacka/flash2godot.git
```

Commands below were taken from each tool's documentation in November 2026; check your tool's
documentation if one has changed.

| Tool | Install | Then |
|---|---|---|
| Claude Code | `/plugin marketplace add norrbacka/flash2godot#v1.0.0`, then `/plugin install flash2godot@flash2godot` | invoke `/flash2godot:flash2godot` in the game project |
| Codex | copy `skills/flash2godot/` to `~/.agents/skills/flash2godot/` (or `.agents/skills/` in the game project) | start a new session and invoke `$flash2godot` |
| Gemini CLI | copy `skills/flash2godot/` to `.agents/skills/flash2godot/` in the game project or `~/.agents/skills/flash2godot/` | accept the activation prompt |
| Antigravity | copy `skills/flash2godot/` to `.agents/skills/flash2godot/` in the game project (user scope: `~/.gemini/config/skills/flash2godot/`) | the plugin route from the repository root is untested for this package |
| GitHub Copilot | `gh skill install norrbacka/flash2godot flash2godot --pin v1.0.0` (preview) | |
| Cursor, OpenCode, Amp, Devin | copy `skills/flash2godot/` to `.agents/skills/flash2godot/` in the game project or `~/.agents/skills/flash2godot/` | |
| By hand | copy `skills/flash2godot/` to `~/.agents/skills/flash2godot/` (Claude Code: `~/.claude/skills/flash2godot/`) | |

`gemini skills install <repository URL> --path skills/flash2godot` also works, but it documents no
way to pin a release, so it installs whatever the default branch holds; prefer the copy. Some
clients load project-level skills only in a folder you have marked as trusted.

**Tools without skill support.** Put the skill at `.agents/skills/flash2godot/` in your game
repository and add this to its `AGENTS.md` (for Claude Code, put the same lines in the project's
`CLAUDE.md`; Gemini CLI reads `GEMINI.md` unless configured to read `AGENTS.md`):

```markdown
## Porting Flash games
For any Flash, SWF or ActionScript to Godot work, first read
`.agents/skills/flash2godot/SKILL.md` and follow it. Read its `references/*.md`
files only when SKILL.md says to.
```

**A chat model without files.** Paste `skills/flash2godot/SKILL.md`, then the reference a step
points to. Steps that need files, the original player or Godot are done by someone at a machine
who pastes back the results.

## Using it

Ask your agent in plain words, for example:

- "Port the Flash game in `originals/mygame/` to Godot 4 with the flash2godot skill."
- "Inventory this SWF and list every file it loads."
- "The Godot Web build of the port has no sound. Use flash2godot to find out why."

## What you need

- Godot 4.3 or later with matching export templates (written against 4.7.2; the Web steps need 4.3+).
- Java and [JPEXS Free Flash Decompiler](https://github.com/jindrapetrik/jpexs-decompiler) (FFDec).
- A way to run the original offline: a standalone Flash Player projector from a source you trust,
  or [Ruffle](https://ruffle.rs/).
- Python 3.10+ for the inventory script; ffmpeg and a headless Chromium help with media and Web tests.

## Rights

Port only games you have the right to port: your own, games under a licence that allows it, or
games whose rights holder has said yes. Keep the original files, and everything made from them
(extracted assets, decompiled source, captures and builds), out of public repositories unless
their distribution is allowed. If your agent runs as a hosted service, whatever you let it read
leaves your machine; decide first what may be sent.

## Safety

Skills can run code; read this one before you run it. Treat SWFs and old players as untrusted:
old SWFs may call servers that no longer belong to their authors. `swf_inventory.py` reads tags
and bytecode as data and never runs the movie. Run an original only with networking off and the
original files read-only.

## Licence

MIT, for this repository's own files; see [LICENSE](LICENSE). It covers no game material you
process with the skill.
