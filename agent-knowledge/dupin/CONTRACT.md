# dupin collector contract

A collector is an executable script at `collect/<name>.sh`. The server discovers
every `collect/*.sh`, asks each for its `meta`, then calls `run` on a cadence set
by the collector's own tier. Adding a panel means adding one file here: no
server edit, no template edit.

## Two subcommands

    ./collect/prs.sh meta
    {"name":"prs","title":"Pull requests","tier":2,"order":20}

    ./collect/prs.sh run
    {"ok":true,"rows":[ ...row objects... ]}

`meta` fields: `name` (matches the filename stem), `title` (panel heading),
`tier` (1 = local and fast, polled every 15s; 2 = network, polled every 180s),
`order` (ascending; sets panel position on the page).

## Uniform row shape

    {"status":"ok|warn|crit","label":"…","value":"…","href":"…","urgent":true}

`status` drives the colour band. `label` is the left-hand text, `value` the
right. `href` is optional: present means the row is clickable. `urgent` is
optional and defaults to false; the summary line at the top of the page is
built from every row across every panel that sets `urgent: true`, so the bands
are defined once, here, and never recomputed anywhere else.

Keeping every panel to this one shape is what lets the renderer stay
panel-agnostic. A collector that wants a shape of its own is a collector that
has not finished thinking.

## Light (optional)

`run` may return `"light": "ok"` or `"light": "crit"`, with `ok` true or false. The
page draws a green or red dot beside the panel title: is the thing behind this panel
answering? `bench` uses it for `bd`, embedded or served. Omit it and there is no dot.

## Groups (optional)

A panel whose rows fall into bands the reader does not always want on screen can
declare groups. `run` may return a `groups` list alongside `rows`:

    {"ok":true,
     "groups":[{"key":"backlog","label":"Backlog","hidden":true},
               {"key":"done","label":"Done","hidden":true}],
     "rows":[{"status":"ok","label":"…","value":"…","group":"backlog"}, …]}

A row's optional `group` names one of those keys. A row with no `group` is always
visible. A group with `hidden: true` starts collapsed and the page renders a
toggle button for it in the panel header, labelled with the group's `label` and
its row count.

**A row inside a hidden group never reaches the summary line.** The server drops
it from `urgent` regardless of what the row claims, because a band the reader
chose not to look at cannot also be something demanding attention right now. A
collector does not need to handle this; it is enforced centrally so no collector
can get it wrong.

A group may also carry `count`: the number the toggle shows, when the rows
behind it are a subset of what the group stands for. An epic whose in-progress
children are already on screen declares its whole child count here while holding
only the remainder. Omit it and the toggle counts its own rows, which is right
for every ordinary band.

Groups are a display band, not a second row shape. Everything in the uniform row
shape still applies.

## The shared preamble

Sourcing the two config files, and emitting the failure payload, are identical in
every collector, so they live once in `collect/_lib.bash`:

    . "$(dirname "$0")/_lib.bash" || exit 1
    dupin_config                        # env.sh, then orgs/${ACTIVE_ORG:-default}/dupin.conf
    ...
    dupin_fail "gh: not installed"      # the ok:false payload on stdout, exit 0

Two things keep that file honest. It is deliberately **not** named `*.sh`: that
glob is how the server finds collectors, and a library is not a panel. And it is
sourced **after** the meta/run dispatch, so a collector whose library has gone
missing still answers `meta`: the panel renders and `run` goes red with the
reason, instead of the panel vanishing or quietly showing nothing.

Everything else stays per-collector, and adding a panel is still adding one file.
`_funes.py` belongs to `harness.sh` alone: its session parsing, split out for size.

## Rules

- **stdout is JSON and nothing else.** One object, no trailing prose.
  Diagnostics, warnings and progress go to stderr.
- **Exit 0 even when the work failed.** Signal failure in the payload:
  `{"ok":false,"error":"gh: not authenticated","rows":[]}`. A non-zero exit is
  reserved for "this script is broken", not "the upstream was down".
- **Never emit a stale number.** If the fetch failed, return `ok:false` with the
  reason. The server keeps the last success and its timestamp, and the page shows
  the error alongside "last good: 4m ago". A number with no fetch behind it is
  worse than a blank.
- **bash 3.2.** `/bin/bash` on macOS is 3.2.57. No `declare -A`, no `mapfile`,
  no `${var^^}`, and no literal backticks inside a heredoc nested in `$(...)`
  (bash 3.2 parses them as command substitution and dies on EOF: use `\x60` in
  a Python regex, or avoid the nesting).
- **Python is `/usr/bin/python3`** (3.9.6, stdlib only). Build JSON with it
  rather than string-concatenating: a label containing a quote must not be able
  to corrupt the payload. Do not assume `jq` exists.
- **Config comes from two files, both sourced, neither required to exist:**
  `$HOME/.agent-knowledge/env.sh`, then
  `$HOME/.agent-knowledge/orgs/${ACTIVE_ORG:-default}/dupin.conf`.
  Secrets and employer-specific values live only in the second, which never
  ships. A missing config key is an `ok:false` with a message naming the key,
  never a crash and never a guess.
  **The environment wins over the config file.** Every assignment in a dupin.conf
  uses the `${VAR:-default}` form, so `DUPIN_PORT=9000 dupin` overrides the file
  rather than being silently overwritten by it. A collector that adds a key must
  keep that form, and must read the value from the environment so the rule holds
  all the way through to the code that uses it.
- **Read-only.** A collector observes. It does not write to the hive, push, or
  mutate anything it reports on.
- **Budget: a tier-1 collector should finish well under a second, a tier-2 one
  under ~5s.** The server polls on a timer; a slow collector stalls its own
  panel, so prefer one batched API call over a loop of them.
