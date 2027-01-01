# Several machines, one brain

A pattern for running the harness on more than one machine without ending up with two versions of what you know. One machine needs none of this.

| What | Where it lives | Who writes |
| --- | --- | --- |
| Curated notes (`references/`, `orgs/`) | A **private** git repo, cloned on every machine and linked to `~/.agent-knowledge` | One writer: consolidation, one run at a time, on one machine |
| Memories and tasks (`bd`) | One `bd` server that every machine connects to | Every machine |
| Session transcripts and their [funes](../tools/funes/README.md) index | The machine they ran on | Nobody copies them |

## Notes: one writer

Every other machine only pulls, with `git pull --ff-only` at session start. A refused fast-forward means something else wrote: report it, never merge around it. Entries are numbered and cited by number, so two writers who both append entry 43 break every later citation.

## Memories: one server, and no local fallback

The danger is not an outage. It is a client that cannot reach the server, quietly starts its own empty store, and keeps writing to it. Set up clients so that cannot happen:

- Turn off `bd`'s auto-start on every client, and never run `bd init` there.
- Keep the server on a private network you control, never on a public address.
- Test it: stop the server, run `bd memories x` on a client, and confirm that it **fails**, and that no new store appeared.

When the server is down, agents must not start one. They append the exact `bd remember` command to a pending file, keep working, and run those commands once it answers again. The [dupin](../agent-knowledge/dupin/README.md) bd bench panel shows a red light while it is down.

Back the store up from the server only.

## Sessions: they stay put

Raw sessions hold whatever passed through them, credentials included. So:

- Search a session on the machine where it ran. If you need that from elsewhere, run the search there over SSH; do not copy the index.
- A machine that other people can open (a shared box, a hosted workspace, one an admin can read) never gets raw sessions or a session index from another machine.
- What should travel is the lesson: persist it to `bd`, and every machine has it.

## Check a new machine

1. `knowledge-search.sh <a term you know is there>` returns entries.
2. `bd memories --json` returns the same count as on the server.
3. With the server stopped, a `bd` write fails.
4. `git -C ~/.agent-knowledge/ pull --ff-only` works.
