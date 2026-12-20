# dupin

A local, auto-refreshing situational-awareness dashboard. One page, kept open on a
second monitor, answering **"what needs me right now?"** across pull requests,
Linear tickets, harness health and cloud auth.

Binds `127.0.0.1` only. No auth, no TLS, nothing leaves the machine. Stdlib
Python 3.9 and bash 3.2 — no pip, no npm, no build step.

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

The real conf lives there and **never ships** — it holds a Linear API key. Every
key is documented in `dupin.conf.example`. A collector missing a key it needs says
so by name on its panel instead of guessing or crashing.

`env.sh` is sourced first, then the conf. A `DUPIN_PORT` already set in the
environment outranks the conf, so you can run on a spare port without editing it.

Tracker support is **Linear only**. There is no JIRA collector; `TRACKER_BASE_URL`
in `env.sh` is unrelated to this tool.

## Add a panel

Drop an executable `collect/<name>.sh` that answers `meta` and `run`. The server
discovers it at startup and the page renders it with no edit to `dupin.py` or
`template.html`. The contract — subcommands, row shape, failure rules, the bash 3.2
and `/usr/bin/python3` constraints — is in [`CONTRACT.md`](CONTRACT.md). Read it
there; it is not restated here.

Restart after adding one: discovery runs once, at startup.

## How it runs

| | |
|---|---|
| Tier 1 collectors | every 15s, 10s hard timeout |
| Tier 2 collectors | every 180s, 30s hard timeout |
| Page poll | every 5s against `/data.json` |
| Routes | `/`, `/data.json`, `/healthz` — everything else 404s |
| State | memory, mirrored to `.cache/panels/<name>.json`, reloaded at startup |
| Logs | `.cache/dupin.log` |

Every collector in a tier runs concurrently, so a slow one does not hold up the
others; it only pushes out the tier's next cycle if it runs past the interval. On
failure the server keeps the last good rows and the timestamp behind them, and the
page shows the error with `last good: Nm ago` — never a number with no fetch behind
it. A collector whose `meta` is broken is skipped with a warning; the server still
starts, and so do the other panels.

Env overrides, mainly for testing: `DUPIN_PORT`, `DUPIN_COLLECT_DIR`,
`DUPIN_CACHE_DIR`.

## No launchd, no cron

Deliberate. Start it when you want it; it is a thing you look at, not a thing that
watches you. Nothing here installs a background job.

If you insist, this is the plist — opt-in, yours to install and yours to remove:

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
`dupin stop` will not see it — use `launchctl` for both ends.
