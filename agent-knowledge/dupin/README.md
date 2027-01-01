# dupin

A local, auto-refreshing situational-awareness dashboard. One page, kept open on a
second monitor, answering **"what needs me right now?"** across pull requests,
the `bd` task graph, Linear tickets, the harness itself and cloud auth.

Binds `127.0.0.1` only. No auth, no TLS, nothing leaves the machine. Written for
macOS: stdlib Python 3.9 at `/usr/bin/python3` and the stock bash 3.2, no pip, no
npm, no build step.

## Install

```sh
dupin() { ~/.agent-knowledge/dupin/serve.sh "${@:-start}"; }
```

Put that in `~/.zshrc` (or `~/.bashrc`) and reload.

| Command | Does |
|---|---|
| `dupin` | Start if not already up, wait for health, open the browser. Idempotent. |
| `dupin stop` | TERM, then KILL if needed. Clears the pid file, stale or not. |
| `dupin status` | Running/pid/uptime/port plus each collector's last success and last error. |
| `dupin logs` | Last 50 log lines. `dupin logs -f` to follow. |
| `dupin restart` | Stop, then start. |

## Configure

```sh
cp ~/.agent-knowledge/dupin/dupin.conf.example \
   ~/.agent-knowledge/orgs/${ACTIVE_ORG:-default}/dupin.conf
chmod 600 ~/.agent-knowledge/orgs/${ACTIVE_ORG:-default}/dupin.conf
```

The real conf lives there and **never ships**: it holds a Linear API key. Every
key is documented in `dupin.conf.example`. A collector missing a key it needs says
so by name on its panel instead of guessing or crashing.

`env.sh` is sourced first, then the conf. Both are read from `$HARNESS_HOME` when it
is set, `~/.agent-knowledge` otherwise, and an empty `ACTIVE_ORG` reads
`orgs/default/`. A `DUPIN_PORT` already set in the environment outranks the conf, so
you can run on a spare port without editing it.

Tracker support is **Linear only**. There is no JIRA collector. `TRACKER_BASE_URL`
in `env.sh` is used in one place: the bench panel builds a ticket link from it when
Linear did not return that issue.

## Panels

| Panel | Collector | Shows | Needs |
|---|---|---|---|
| In flight | `prs.sh`, tier 2 | Your open PRs, the ones that need you first: a failing required check, changes requested, conflicts, ready to merge. **Ready to merge** needs all of approved, not a draft, checks green and mergeable; otherwise the row says which is missing. No human review after 3 days turns into "chase it". Reviews this harness posts, bots, and your own replies do not count as review. | `gh` authenticated, `DUPIN_GH_REPOS`, `DUPIN_GH_USER` |
| bd bench | `bench.sh`, tier 2 | In-progress tasks with their epic and live subtasks, plus any task with no ticket. The rest sits behind **Ready**, **Blocked**, **Deferred** and **Closed** (30 days) toggles. Deferred means bd says so (status, or a `defer_until` still ahead) or the ticket is in the tracker's backlog. Linear is enrichment: when it fails, a **Tracker unavailable** row says backlog tickets may show as Ready, and the panel still renders. A light beside the title is green while `bd` answers and red when it does not, whether the store is embedded or on a shared server. Never claims the summary line. | `bd`, `BEADS_DB` in `env.sh`; Linear key optional, but without it a backlog ticket is not seen as Deferred |
| My tickets | `linear.sh`, tier 2 | Assigned issues, In Progress and Todo visible, **Backlog** and **Done** (30 days) behind toggles. Only Linear's Urgent claims the summary line. | `DUPIN_LINEAR_API_KEY` |
| Harness | `harness.sh` and `_funes.py`, tier 2 | Problems first, or one **All healthy** line: an overdue consolidation, the first drift-check warning, sessions that stopped being indexed, a notes search that keeps missing (with the latest gaps). Then when the next consolidation is due, how often the notes search finds a match, and how often past sessions were searched and led to something used. The rest sits behind **Details**. | the knowledge layer; `bd` and [`funes`](../../tools/funes/README.md) optional, each a quiet Details row when missing |
| Cloud auth | `auth.sh`, tier 1 | gcloud and AWS SSO session expiry, from cached files only: no network, no refresh. | `gcloud` / `aws` logins |

`DUPIN_URGENT_MUTE` keeps a row off the summary line without hiding it.

The Harness panel reads your local Claude Code and Codex transcripts to count searches. It stores counts,
times, session ids and file paths in `.cache/`, never the text of a question or an answer, and sends nothing.

## Add a panel

Drop an executable `collect/<name>.sh` that answers `meta` and `run`. The server
discovers it at startup and the page renders it with no edit to `dupin.py` or
`template.html`. The contract (subcommands, row shape, failure rules, the bash 3.2
and `/usr/bin/python3` constraints) is in [`CONTRACT.md`](CONTRACT.md). Read it
there; it is not restated here.

Restart after adding one: discovery runs once, at startup.

## How it runs

| | |
|---|---|
| Tier 1 collectors | every 15s, 10s hard timeout |
| Tier 2 collectors | every 180s, 30s hard timeout |
| Page poll | every 5s against `/data.json` |
| Routes | `/`, `/data.json`, `/healthz`: everything else 404s |
| State | memory, mirrored to `.cache/panels/<name>.json`, reloaded at startup |
| Logs | `.cache/dupin.log` |

Every collector in a tier runs concurrently, so a slow one does not hold up the
others; it only pushes out the tier's next cycle if it runs past the interval. On
failure the server keeps the last good rows and the timestamp behind them, and the
page shows the error with `last good: Nm ago`: never a number with no fetch behind
it. A collector whose `meta` is broken is skipped with a warning; the server still
starts, and so do the other panels.

Env overrides, mainly for testing: `DUPIN_PORT`, `DUPIN_COLLECT_DIR`,
`DUPIN_CACHE_DIR`.

## No launchd, no cron

Deliberate. Start it when you want it; it is a thing you look at, not a thing that
watches you. Nothing here installs a background job.

If you insist, this is the plist: opt-in, yours to install and yours to remove:

```xml
<!-- ~/Library/LaunchAgents/local.dupin.plist -->
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>local.dupin</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/bash</string>
    <string>-lc</string>
    <string>exec /usr/bin/python3 "$HOME/.agent-knowledge/dupin/dupin.py"</string>
  </array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardErrorPath</key>
  <string>/tmp/dupin.launchd.log</string>
</dict>
</plist>
```

`launchctl load ~/Library/LaunchAgents/local.dupin.plist` to enable,
`launchctl unload` the same path to stop. It runs `dupin.py` directly, so
`dupin stop` will not see it: use `launchctl` for both ends.
