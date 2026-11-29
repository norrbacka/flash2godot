# Working on this repository

This repository ships one Agent Skill, `skills/flash2godot/`.

- Keep `SKILL.md` short (well under 500 lines). Put detail in `references/`, one level deep, and
  say in `SKILL.md` when to open each file. Give every reference over 100 lines a table of contents.
- Add only what a capable coding model does not already know: behaviour traps, exact commands,
  working code. No anecdotes, no project-specific process.
- Frontmatter uses only the Agent Skills fields (`name`, `description`, `license`,
  `compatibility`, `metadata`, `allowed-tools`); `metadata` values are quoted strings. The folder
  name must stay `flash2godot`.
- Scripts are non-interactive, Python 3.10+ standard library, with `--help` that documents the
  exit codes; diagnostics go to stderr. Line endings are LF.
- Keep the manifests in sync: name and description are the same in `plugin.json`,
  `.claude-plugin/plugin.json`, the plugin entry of `.claude-plugin/marketplace.json` and
  `gemini-extension.json`; the version is the same wherever a plugin manifest declares one.
- No game assets, code or text from any original game, and no generated files (`__pycache__/`,
  `*.pyc`).
- Before a release: `skills-ref validate skills/flash2godot` and `claude plugin validate .` if those
  tools are available. Tag the release `v<version>` and update the pinned tag in the README.
