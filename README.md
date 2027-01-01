# platform-agent-harness

[![gates](https://github.com/Thakurvaibhav/platform-agent-harness/actions/workflows/ci.yml/badge.svg)](https://github.com/Thakurvaibhav/platform-agent-harness/actions/workflows/ci.yml) [![License: Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE)

A coding agent starts every session knowing nothing the last one learned. This repo is the part
that remembers: a corpus of findings written to be quoted mid-task, a search that hands back one
entry instead of a pile of files, and hooks that stop a sub-agent once when it finishes
substantive work having captured nothing, and nudge a main session whose work has outrun what it
wrote down.

The work it is built for is platform work (Kubernetes, Helm, Argo CD, CI, observability). The
protocols are runtime-neutral, with thin adapters for Claude Code, Codex CLI, Aider, Goose,
OpenCode and Factory Droid.

A visual tour of the same material:
[thakurvaibhav.github.io/platform-agent-harness](https://thakurvaibhav.github.io/platform-agent-harness/)

## Try it before you read about it

Needs `git` and `python3` 3.9+. The ranker is standard library only: no index to build, no
embedding service, no network call. The shell wrapper around it shells out to `ripgrep` for the
text-match sections and `bd memories` for the hive section. Without ripgrep those sections report
no matches rather than an error; without `bd` the hive section says it is unavailable. The ranked
entries need neither.

```console
$ git clone https://github.com/Thakurvaibhav/platform-agent-harness
$ cd platform-agent-harness
$ agent-knowledge/scripts/knowledge-search.sh helm chart dependency version
## Knowledge Search: helm chart dependency version
[...]
  3/4 terms  agent-knowledge/references/learnings-helm-ci.md
  2/4 terms  agent-knowledge/references/learnings-argocd.md
  2/4 terms  domain-packs/helm-essentials/README.md
[...]
learnings-helm-ci.md#75                    **After bumping a chart's own `version` or a dependency versi [...]
learnings-helm-ci.md#110                   **A committed `Chart.lock` pins dependency METADATA, not tarb [...]
learnings-argocd.md#93                     **Argo CD registers the Helm dependency repos named in `Chart [...]
[...]
### bd memories

(bd memories unavailable)
```

One call searched two tiers, not one. The curated entries above are the slow tier; the `bd memories`
section is the live hive, uncurated and written minutes ago. It is empty here only because a fresh
clone has no `bd` installed. With one, the same query returns both in the same output:

```console
$ agent-knowledge/scripts/knowledge-search.sh helm chart dependency version
[...]
### bd memories

  helm/lesson/chart-lock-stale
    Bumping a dependency version in Chart.yaml leaves Chart.lock stale until an update runs, so a
    chart can render the previous subchart while the diff looks correct.
  helm/lesson/dep-build-vs-update
    helm dep build installs from an existing Chart.lock; helm dep update re-resolves and rewrites
    it. Reaching for build when you meant update silently keeps the old dependency version.
```

That is the point of the split: a lesson is searchable the moment it is written, long before anyone
decides whether it is worth promoting into a numbered entry.

Those rows are 150-character excerpts, not the answers: the `#75` line above stops mid-remedy.
The citation is the handle. Entries are numbered, self-contained and never renumbered, so
`grep -n '^75\. ' agent-knowledge/references/learnings-helm-ci.md` returns that same entry whole,
and an agent can cite `[learnings-helm-ci.md#75]` in a PR comment, a handoff or a dispatch prompt
for the next session to follow. What ships today:

```console
$ grep -hE '^[0-9]+\. ' agent-knowledge/references/learnings-*.md | wc -l
    3533
```

3,533 entries across 38 topic files, written during real work rather than for a corpus. A sample,
quoted with citations you can open, is in [`docs/evidence.md`](docs/evidence.md).

## What is actually different about it

### Two tiers, and only one of them travels

Method goes in `references/`: how a tool behaves when its docs are silent, how a gate fails open,
what an upgrade actually breaks. Facts about one estate go in `orgs/<org>/`: cluster registries,
account ids, inventories, and every "metric X does not exist" claim. The rule that decides which
is which is [`core/protocols/knowledge-tiers.md`](core/protocols/knowledge-tiers.md).

That split is what makes the corpus publishable at all. This repo carries the portable tier and
the *shape* of the instance tier ([`agent-knowledge/orgs/README.md`](agent-knowledge/orgs/README.md)),
and no org directory. It is also what makes the corpus outlive a job: you keep the method and
retire the estate. `ACTIVE_ORG` labels where new writes go and is forbidden from narrowing a read,
so a previous estate stays searchable instead of becoming dead weight.

### Retrieval, not a context dump

Three layers, cheapest first. A hand-maintained keyword router
([`agent-knowledge/references/index.md`](agent-knowledge/references/index.md)) answers the intent
hooks that appear nowhere in the prose. BM25 over *individual numbered entries*
([`agent-knowledge/scripts/bm25-search.py`](agent-knowledge/scripts/bm25-search.py), stdlib) ranks
within the files, because a file-level match count has no IDF and no length normalisation and lets
the largest file win queries it has nothing to do with. Then a coverage verdict: when the best hit
covers too little of the query, the result is labelled a gap in the corpus rather than dressed up
as an answer, and `--quiet-weak` prints nothing at all for callers that did not ask a question.

### Hooks that enforce, instead of instructions that ask

"Remember to capture what you learned" is a line every agent eventually skips. These are checks
with exit codes:

- [`core/hooks/generic/learning-gate.py`](core/hooks/generic/learning-gate.py) blocks a sub-agent's
  stop, once, when it edited files or opened a PR and persisted nothing. It also records which
  learnings get read and cited, which drives consolidation ranking and gap detection, and never
  pruning.
- [`core/hooks/generic/discipline.py`](core/hooks/generic/discipline.py) holds three gates behind
  one interface: comment volume (including function docstrings, or the essay just moves), added
  test lines against added production lines, and PR body length.
- A gate that cannot resolve its diff base exits `2`, not `0`. A gate that could not measure must
  never read as a pass.

The PR body gate, both directions, with nothing installed:

```console
$ printf 'Fixes TICKET-1\n\nBumps the chart.\n' > /tmp/pr-body.md
$ core/hooks/generic/discipline.py pr-body --file /tmp/pr-body.md ; echo "exit=$?"
pr-body-discipline: clean (2/40 visible lines)
exit=0
$ seq 60 > /tmp/long-pr-body.md
$ core/hooks/generic/discipline.py pr-body --file /tmp/long-pr-body.md ; echo "exit=$?"
pr-body-discipline: 60 visible lines, ceiling is 40 (over by 20)
[...]
exit=1
```

Prove a gate can fail before you trust it. Feed it a case built to trip it, then a clean control.
A threshold that has never fired has not been shown capable of firing.

### Investigations leave the main session

A question that needs more than about three lookups goes to read-only agents at the start of the turn, one
per independent cause, all launched in one message. Watching CI or a rollout goes to one background agent.
The main session stays free, re-checks the deciding fact, and still waits for you before anything changes.
The rule is in [`core/protocols/delegation.md`](core/protocols/delegation.md), with a short brief and a
timebox. An opt-in hook, [`delegation-nudge.py`](core/hooks/generic/delegation-nudge.py), repeats it, but
the written rule does most of the work and the nudge is a weak backstop.
[Before and after](docs/evidence.md#handing-investigations-to-agents-by-default).

### Past sessions, when the notes have no answer

The notes hold lessons somebody kept. "Why did we drop that?" usually lives only in an old conversation.
With the optional [`funes`](tools/funes/README.md), agents search your past Claude Code and Codex sessions
on your own machine before they ask you to repeat yourself. Its index is not redacted, so the guide covers
keeping it private as well as installing and removing it.
[How it scored](docs/evidence.md#searching-past-sessions-funes-against-a-small-script).

### One protocol set, several runtimes

[`adapters/`](adapters/) carries the wiring per runtime: which file each one reads, where agents,
skills and hooks live, and what to verify afterwards. Nothing under `core/`, `skills/` or
`domain-packs/` is allowed to assume a runtime.
[`agent-knowledge/scripts/codex-dispatch.sh`](agent-knowledge/scripts/codex-dispatch.sh) gives
Codex CLI sub-agent parity by wrapping `codex exec` with the same role file Claude Code loads,
plus a standard preamble: prime the hive, search prior art, cite entries, persist before finishing.

## The loop

```
      capture                     curate                        retrieve
  ┌─────────────────┐   ┌────────────────────────┐   ┌──────────────────────────┐
  │ learn.sh        │   │ references/*.md        │   │ index.md keyword router  │
  │ bd remember     │──▶│   portable, ships      │──▶│ BM25 over numbered entry │──┐
  │ the live hive   │   │ orgs/<org>/*.md        │   │ BM25 over the live hive  │  │
  │ fast and messy  │   │   instance, stays home │   │ coverage verdict         │  │
  └─────────────────┘   └────────────────────────┘   └──────────────────────────┘  │
          ▲   └──── searched live, before promotion ─────▶                          │
          │                                        result: learnings-X.md#N        │
          │               consolidation is manual                                  │
          │               and ask first                                            │
          │                                                                        ▼
          │   ┌──────────────────────────────────────┐          ┌──────────────────────────┐
          └───│ learning-gate.py on sub-agent stop:  │◀─────────│ agent works the task,    │
              │ worked, captured nothing? blocked    │          │ citing what it found     │
              └──────────────────────────────────────┘          └──────────────────────────┘
```

`bd` is the fast write path and survives compaction; the numbered files are the slow, curated read
path. Both are read on every search, so nothing has to be promoted before it can be found. Promotion between them is deliberate and ask first: there is no scheduled runner, because an
automatic pass that silently rewrites the corpus is not something you want to discover afterwards.
The full compaction and recovery story is in [`LIFECYCLE.md`](LIFECYCLE.md).

## dupin: what needs you now

The agents and the hive leave work behind: PRs waiting on someone, tasks blocked on other tasks, a
consolidation pass overdue, a cloud login about to lapse. [`dupin`](agent-knowledge/dupin/) is the
human's view of all of it, one local page kept open on a second monitor. Rows that need you claim
the summary line at the top; bands you do not always want on screen start collapsed.

| Panel | What it shows |
| --- | --- |
| In flight | Your open PRs: a failing required check, changes requested, conflicts, ready to merge (approved, not a draft, checks green, mergeable), no human review after three days. Reviews this harness posts do not count. |
| bd bench | The `bd` task graph: in-progress work with its epic and subtasks; Ready, Blocked, Deferred and Closed behind toggles. A green or red light says whether `bd` is answering. |
| My tickets | Linear issues assigned to you. Only Urgent claims the summary line. |
| Harness | One **All healthy** line, or what needs fixing: consolidation overdue, setup drift, sessions not indexed, notes searches that miss. |
| Cloud auth | gcloud and AWS SSO expiry, read from cached files only. |

![dupin, rendered from synthetic fixture data](docs/dupin.png)

Written for macOS (stock bash 3.2, `/usr/bin/python3`, stdlib only), bound to `127.0.0.1`. From
the clone:

```bash
mkdir -p ~/.agent-knowledge/orgs/${ACTIVE_ORG:-default}
cp agent-knowledge/dupin/dupin.conf.example ~/.agent-knowledge/orgs/${ACTIVE_ORG:-default}/dupin.conf
agent-knowledge/dupin/serve.sh            # starts, waits for /healthz, opens http://127.0.0.1:8787
agent-knowledge/dupin/serve.sh stop       # also: status, logs, restart
```

Each panel needs its own tool (`gh`, `bd`, a Linear API key in that config, an `aws` or `gcloud`
login) and names what is missing instead of guessing. A failed fetch keeps the last good rows and
says how old they are. A panel is one script that prints JSON, so adding one is adding a file
([`CONTRACT.md`](agent-knowledge/dupin/CONTRACT.md)). Everything else is in
[`agent-knowledge/dupin/README.md`](agent-knowledge/dupin/README.md).

## Quickstart

**The knowledge layer on its own.** It is usable without the rest of the repo.

```bash
mkdir -p "$HOME/.agent-knowledge"
cp -R agent-knowledge/. "$HOME/.agent-knowledge/"
cp core/protocols/code-quality.md "$HOME/.agent-knowledge/references/"
cp config.template "$HOME/.agent-knowledge/config.sh"     # then edit it
echo '. "$HOME/.agent-knowledge/env.sh"' >> ~/.zshrc

~/.agent-knowledge/env.sh --config                        # what resolved, and from where
~/.agent-knowledge/scripts/knowledge-search.sh istio mtls health check
~/.agent-knowledge/scripts/learn.sh "<insight>" k8s/lesson/<topic>
~/.agent-knowledge/scripts/drift-check.sh                 # staleness, index gaps, dead links
```

`config.sh` is gitignored, so a public checkout never carries one estate's paths, and `env.sh`
ships generic defaults only. Capture (`learn.sh`) needs [`bd`](https://github.com/steveyegge/beads);
search works without it. [`agent-knowledge/README.md`](agent-knowledge/README.md) is the full
reference, including the known limits.

**The dashboard.** Optional, and runs from the clone: [dupin](#dupin-what-needs-you-now) above.

**The whole harness in your infra repo.**

```bash
cp templates/AGENTS.template.md /path/to/your-repo/AGENTS.md
cat adapters/<your-runtime>/README.md                     # file mapping, hooks, verification
```

Then fill in the placeholders (cluster naming, repo conventions, contacts) and translate
[`installation/command-denylist.md`](installation/command-denylist.md) into your runtime's
permission format. Tool list and version checks:
[`installation/prerequisites.md`](installation/prerequisites.md). Setting up a second estate:
[`installation/new-org-setup.md`](installation/new-org-setup.md). More than one machine:
[`installation/several-machines.md`](installation/several-machines.md).

Safe by default, and worth checking before you point an agent at anything live: no mutating
Kubernetes verbs, no `helm install` / `upgrade` / `uninstall` / `rollback`, no pushes to the
default branch (resolved per repo from `origin/HEAD`, never assumed to be `main`), no force push
to a protected branch. Examples and templates use synthetic placeholders only, `<cluster-a>` and
`<cluster-b>`. Canonical:
[`core/protocols/safety-and-handoff.md`](core/protocols/safety-and-handoff.md).

## What is in here

| Path | What it holds |
| --- | --- |
| [`agent-knowledge/`](agent-knowledge/) | The knowledge home: both tiers, the search and capture scripts, usage telemetry. Standalone. |
| [`agent-knowledge/dupin/`](agent-knowledge/dupin/) | The local dashboard above: what needs you now, one collector script per panel. [Details](agent-knowledge/dupin/README.md). |
| [`core/protocols/`](core/protocols/) | 10 canonical protocols: delegation, memory, knowledge tiers, safety, PR review, code quality. |
| [`core/agents/`](core/agents/) | 8 specialist roles with scoped responsibilities and explicit constraints. |
| [`core/hooks/`](core/hooks/) | The gates above, plus compaction checkpointing, a cluster write guard and the delegation nudge. [Details](core/hooks/README.md). |
| [`skills/`](skills/) | 16 executable playbooks: PR creation, Helm upgrade, alert triage, design, claim verification. |
| [`adapters/`](adapters/) | Per-runtime wiring, one directory each, with a verification section. |
| [`templates/`](templates/) | The instruction contract, plus dispatch, handoff and validation shapes. |
| [`domain-packs/`](domain-packs/), [`examples/`](examples/), [`tools/`](tools/) | Three pattern packs, two worked end-to-end stories, one-pagers for the external CLIs. |
| [`installation/`](installation/), [`sanitization/`](sanitization/) | Prerequisites, denylist, new org setup, several machines; the pre-publish secret and denylist gate. |

An illustrated overview with more diagrams:
[thakurvaibhav.github.io/platform-agent-harness](https://thakurvaibhav.github.io/platform-agent-harness/).

## How it stays honest

CI runs this repo's own gates against this repo
([`.github/workflows/ci.yml`](.github/workflows/ci.yml)): format and index integrity, every
learnings file indexed, entry numbering unique per file, shell and Python syntax dispatched on the
shebang rather than the extension, ShellCheck at error level, and a gitleaks scan. Two of them you
can run right now:

```console
$ python3 sanitization/check-format.py . && python3 sanitization/check-index.py .
format ok
index ok
```

The repository's own gates are covered by regression suites in [`tests/`](tests/); run them all with `bash tests/run-all.sh`. CI runs the Python suites on pull requests and on pushes to `main`.

Before publishing anything derived from the corpus, [`sanitization/prepublish-checklist.md`](sanitization/prepublish-checklist.md)
adds trufflehog, gitleaks and a local denylist of your real names. The denylist seed itself is
gitignored, which is why that step stays local and cannot run in CI.

Measurements in the corpus are reported as measured, including the ones that conclude a claim is
unmeasurable at the sample size it came from. [`docs/evidence.md`](docs/evidence.md) quotes a
sample so you can judge the source instead of the adjectives.

## Limits, and what this is not

- **This is one person's working harness, published so others can borrow from it.** It is not a
  product, there is no support, and there is no roadmap. Fork it, take the three ideas you like,
  throw the rest away.
- **Ranking is lexical.** No synonyms and no embeddings: a query that shares no vocabulary with an
  entry will not find it. Most of why the curated keyword router exists is to compensate.
- **The coverage verdict judges the top hit only**, so a query answered jointly by three mid-ranked
  entries can still be labelled a gap.
- **`bd` is a hard dependency for capture.** Search degrades gracefully without it; `learn.sh` has
  nowhere to write at all.
- **The two-tier split is a convention the tooling does not enforce.** Nothing stops you writing a
  cluster name into `references/`. The pre-publish gate is what catches it, not the search.
- **The corpus is one estate's experience, sanitized.** Treat an entry as a strong prior to verify,
  not as a fact about your stack.

## Licence and credits

[Apache-2.0](LICENSE), code and corpus alike, without warranty.

The knowledge layer is a direct adaptation of
[Andrej Karpathy's LLM Wiki](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f):
hand-curated plain markdown the model queries on demand, rather than a RAG pipeline over it. The
CLIs it composes are upstream open source projects, none of them written here:
[`bd`](https://github.com/steveyegge/beads), [`graphify`](https://github.com/safishamsi/graphify)
and, optionally, [`funes`](https://github.com/huggingface/funes) and
[`gcx`](https://github.com/grafana/gcx).

For the same operating model applied to infrastructure in public, see
[`Thakurvaibhav/k8s`](https://github.com/Thakurvaibhav/k8s): a GitOps platform with Argo CD
App of Apps, Envoy Gateway, Prometheus/Thanos, Kyverno and Sealed Secrets.
