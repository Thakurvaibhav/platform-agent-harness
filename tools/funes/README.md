# funes (optional)

[`funes`](https://github.com/huggingface/funes) (Hugging Face, Apache-2.0) indexes your past Claude Code and Codex sessions on your own machine and lets an agent search them in plain language. Everything else in the harness works without it.

## What it is for, next to the notes

| | Learnings and `bd` memories | funes |
| --- | --- | --- |
| Holds | Lessons someone chose to keep | What was said, tried and decided, kept by nobody |
| Answers | "How does X behave?" | "Why did we drop X?", "Where did that thread stop?" |
| Trust | Curated, citable | A record: later sessions may have reversed it |

When to search it, and when not to: *Past sessions* in [`core/protocols/bd-and-memory.md`](../../core/protocols/bd-and-memory.md). How it scored against a small script: [`docs/evidence.md`](../../docs/evidence.md).

## Install from a verified release

Turn telemetry off first. funes sends Hugging Face an anonymous install id and your OS unless one of these is set:

```bash
echo 'export FUNES_NO_TELEMETRY=1' >> ~/.zshenv     # or ~/.profile; DO_NOT_TRACK=1 also works
export FUNES_NO_TELEMETRY=1
```

Then download the binary and its checksum file, and install only if they match:

```bash
VERSION=v1.15.0
ASSET=funes-arm64-apple-darwin      # or funes-x86_64-linux, funes-aarch64-linux
cd "$(mktemp -d)"
gh release download "$VERSION" --repo huggingface/funes -p "$ASSET" -p SHA256SUMS
grep "  $ASSET\$" SHA256SUMS | shasum -a 256 -c - \
  && mkdir -p ~/.local/bin && install -m 755 "$ASSET" ~/.local/bin/funes
funes --version
```

## Add it to an agent

```bash
printf 'y\n' | funes add claude
printf 'y\n' | funes add codex
funes status
```

- **The first `funes add` waits for a "y".** Run by an agent or a script with no answer, it prints `skipped` and exits 0 with nothing wired up. Check `funes status`, not the exit code.
- **Codex needs its hook trusted.** Open Codex, run `/hooks` and approve the funes entry. Until then Codex skips it silently and its sessions are never indexed.
- It adds hooks that index after each turn, and an MCP server with the read tools (`recall`, `get`, `scan`).

## Keep the index private

**The index is not redacted.** Sessions are stored as written, so any credential that ever appeared in one can be read back in clear text.

- `chmod 700 ~/.funes`, and keep it out of backups and synced folders (Time Machine, iCloud, Dropbox).
- Never run `funes push`, `funes bind` or `funes add <agent> <memory>` by default: each one publishes sessions, or sets up publishing. The redaction on push looks for credentials, not for hostnames, customers or account ids.
- Do not install it on a machine other people can open. See [`installation/several-machines.md`](../../installation/several-machines.md).
- `funes scrub` redacts the secrets it recognises from the local index, in place. Treat it as a reduction, not a guarantee.
- Put the three commands on your agents' deny list, so the rule does not rest on them reading this page.

Plan for disk: one measured index was 4.3 GB for seven weeks of heavy use. `funes compact` shrinks it. The [dupin](../../agent-knowledge/dupin/README.md) Harness panel shows its size, and warns when indexing stops.

## Remove it

```bash
funes remove claude
funes remove codex
rm -r ~/.funes          # the index itself; `remove` leaves it in place
rm ~/.local/bin/funes
```

Your original transcripts are never touched.
