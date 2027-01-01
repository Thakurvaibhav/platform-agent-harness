# External Tools

The harness composes two small CLIs, `bd` and Graphify, and two optional ones into one operating model. None of them are written by this project; each links to its upstream.

| Tool | Role in the harness | Upstream | Per-tool guide |
| --- | --- | --- | --- |
| `bd` (Beads) | Durable task ledger and cross-session memory | <https://github.com/steveyegge/beads> | [`bd/README.md`](bd/README.md) |
| Graphify | Repo knowledge graph for architecture and dependency questions | <https://github.com/safishamsi/graphify> | [`graphify/README.md`](graphify/README.md) |
| `funes` (optional) | Searches past Claude Code and Codex sessions on this machine, next to the curated notes | <https://github.com/huggingface/funes> | [`funes/README.md`](funes/README.md) |
| `gcx` (optional) | Grafana / Grafana Cloud CLI for cross-signal RCA. Ships an `~/.agents/skills` bundle (`gcx skills install --all`). | <https://github.com/grafana/gcx> | [`gcx/README.md`](gcx/README.md) |

Install order for a fresh setup: `bd` first (so `bd prime` works at session start), then `graphify` (so you can build a graph before the first non-trivial task). Add `funes` once there are sessions worth searching. Install `gcx` only if you run a Grafana stack, then run `gcx skills install --all` to pull the bundled observability skills instead of vendoring them.

See [`../installation/prerequisites.md`](../installation/prerequisites.md) for the full prerequisite list with one-click install links.
