# bd and Memory Protocol

The single source of truth for task state, durable memory, the compaction lifecycle, and the post-task wrap-up. The visual lifecycle is in [`LIFECYCLE.md`](../../LIFECYCLE.md).

## Sub-agent startup checklist

At the start of every task, every sub-agent must:

1. Read this file (bd workflow, constraints, checklists) and, for engineering work, [`code-quality.md`](code-quality.md) (the canonical coding standards: assumptions, simplicity, reuse-first, surgical changes, comments, verification, reflexes R1 to R5).
2. **Knowledge search, first:** run [`agent-knowledge/scripts/knowledge-search.sh`](../../agent-knowledge/scripts/knowledge-search.sh) `<3-6 task keywords>`. It routes through both keyword tables of [`index.md`](../../agent-knowledge/references/index.md) (*Topic learnings* for portable method, *Instance tier* for what is true of this estate), printing the best rows and then an `also matching` list of every other file that shares a term, followed by ranked entries from the learnings tier, **every** org's instance tier, bd memories, reading notes and domain docs. Load every file it names whose domain fits your task; when uncertain, load it, because a false positive costs less context than a missed lesson.
3. **Read [`index.md`](../../agent-knowledge/references/index.md) in full only on a miss:** the search printed `no index row matched`, or your task touches a domain none of the named files covers. On a large corpus, reading the index by default costs tens of thousands of tokens per agent, and search first lost nothing on a recall test once the `also matching` list existed.
4. Read `agent-knowledge/orgs/<ACTIVE_ORG>/clusters.md` (or the repo equivalent) — the one instance file loaded **by default rather than by keyword match**, because nearly all infrastructure work is cluster-scoped (environment, tenancy, provider, namespaces, enablement). Skip it only for work with no cluster dimension at all, such as pure docs or harness config; the rest of that directory routes through step 2 like everything else. If it is missing or empty, say "no cluster registry for this org" — never infer cluster identity from cluster names ([`knowledge-tiers.md`](knowledge-tiers.md)).
5. **Drift check** (orchestrator only, at session start/resume) — run [`agent-knowledge/scripts/drift-check.sh`](../../agent-knowledge/scripts/drift-check.sh). If warnings are found, surface them to the user before starting work.

Non-engineering sub-agents (`task-planner`, `tool-researcher`): read Constraints, bd context, Learnings protocol, Task completion checklist, and the Handoff contract (in [`safety-and-handoff.md`](safety-and-handoff.md)). Skip [`code-quality.md`](code-quality.md), Git worktree protocol, Amending existing PRs, Base pre-completion checklist, and Post-deploy validation.

## bd context & coordination

- **At task start**: `bd prime` loads workflow context, persistent memories, and ready tasks. Session-start hooks run this automatically.
- **One shared hive.** `BEADS_DB` (resolved by [`agent-knowledge/env.sh`](../../agent-knowledge/env.sh)) pins the canonical store, so `bd` resolves to it from any directory. Never `bd init` inside a repo: it creates a second, empty database that agents then write to by accident.
- **If assigned a bd task**: `bd comments <id>` to read prior agent notes. On completion: `bd comments add <id> "PR #XXXX merged. Validated on <env>. Next: ..."`.
- **On reusable insight**: `bd remember "<insight>" --key <repo>/<prefix>/<topic>`. Memories must be self-contained — what was done, what remains, bd task IDs, external ticket keys, blockers.

## Pre-compaction / context-loss checkpoint

The pre-compaction hook ([`core/hooks/factory-droid/pre-compact-bd-sync.py`](../hooks/factory-droid/pre-compact-bd-sync.py)) snapshots state automatically before auto/manual compaction, but **do not rely on it alone**. Checkpoint deliberately whenever context is high, a long turn is ending, or a task has meaningful in-flight state.

Before compaction or any handoff-prone pause:

1. Run `bd remember "<self-contained current state: decisions, blockers, PRs, bd IDs, next action>" --key <repo>/pre-compact` from the repo root.
2. If working a bd task, add `bd comments add <id> "Checkpoint: <current state and next action>"`.
3. If a reusable operational lesson emerged, add or update the relevant `learnings-*.md` entry **in the same session** — don't wait for final task completion.
4. If `bd remember` fails with "no beads database found", change to the repo root (the directory that owns `.beads/`) and retry before continuing.
5. If `bd` says its server is unreachable, do not start a server or run `bd init`: either one splits the hive. Append the exact `bd remember` command to a pending file, keep working, and run it once `bd` answers again. Setup: [`installation/several-machines.md`](../../installation/several-machines.md).

The hook is the safety net; the deliberate checkpoint is what captures the *reasoning* the hook can't infer from the transcript.

## Past sessions (optional, needs funes)

The notes hold lessons; [funes](../../tools/funes/README.md) holds what was said, tried and decided in earlier
sessions on this machine. Skip this section if it is not installed.

- **Use it** when the knowledge search missed and an earlier session may hold the answer: why something
  was dropped or chosen, what another session found, where a thread stopped. Always before asking the
  user or another session for context they already gave.
- **How:** ask a plain question with `role: assistant` and `block_type: text`, then `get` around the hit
  to read the turns. Drop the filters for commands, logs or the user's own words. Any shell works too:
  `funes recall "<question>"`.
- **A hit is a record, not the truth.** A later session may have reversed it: take the newest, and check
  live state when the decision is still moving or the action is risky.
- **Not a ritual.** funes' own server text asks the agent to recall guidelines before each new action. Do
  not: the rules live in these files. Search when an earlier session could change what you do.
- A miss is not proof of absence, and a reusable finding still goes to `bd`.
- **Local only.** The index holds credentials in clear text. Never quote them, and never run
  `funes push`, `funes bind` or `funes add <agent> <memory>`.

## Memory key taxonomy

Use these prefixes consistently so memories are categorizable and searchable.

| Prefix | Use for | Example |
| --- | --- | --- |
| `<repo>/decision/<topic>` | Architectural choices, why X over Y | `bd remember "chose Gateway API over Ingress for multi-tenant routing" --key <repo>/decision/gateway-api` |
| `<repo>/infra/<topic>` | Cluster/resource facts, sizing, limits | `bd remember "<tool> needs 512Mi memory on large-node clusters" --key <repo>/infra/<tool>-memory` |
| `<repo>/trouble/<topic>` | Resolved issues, root causes, fixes | `bd remember "cert-manager webhook timeout: fix by restarting cainjector pod" --key <repo>/trouble/cert-manager-webhook` |
| `<repo>/tool/<topic>` | Tool research outcomes, version notes | `bd remember "vector 0.43 drops lua transform, use VRL instead" --key <repo>/tool/vector-043` |
| `<repo>/lesson/<topic>` | Post-incident or post-task learnings | `bd remember "always check CRD version compatibility before helm upgrade" --key <repo>/lesson/crd-compat` |
| `<repo>/pref/<topic>` | User preferences, workflow conventions | `bd remember "user prefers kustomize over raw manifests for overlays" --key <repo>/pref/kustomize` |
| `<repo>/security/<topic>` | Security findings, CVEs, RBAC issues | `bd remember "tetragon needs NET_ADMIN cap for eBPF hooks" --key <repo>/security/tetragon-caps` |
| `<repo>/perf/<topic>` | Performance findings, sizing, benchmarks | `bd remember "vector 2x memory under burst; set limit to 2Gi" --key <repo>/perf/vector-memory` |
| `<repo>/status/<topic>` | Active project status tracking | `bd remember "progressive-delivery rollout: 3 of 7 clusters enabled" --key <repo>/status/progressive-delivery` |
| `<repo>/meta/<topic>` | Harness bookkeeping read by tooling | `bd remember "last consolidation: <date>, promoted N memories" --key <repo>/meta/last-consolidation` |
| `<repo>/research/<topic>` | Findings from investigating a tool or upstream before acting on it | `bd remember "<tool> v1.4 drops the <field> API; closure measured at <N> MB" --key <repo>/research/<tool>-v14` |
| `<repo>/baseline/<topic>` | A measured "before" state a later change is graded against | `bd remember "dev p99 <metric> = <value> at <sha>, pre-change" --key <repo>/baseline/dev-pre-change` |
| `<repo>/validation/<topic>` | The result of running a check, with its evidence | `bd remember "check C5 PASS on prod: <command> returned <evidence>" --key <repo>/validation/prod-c5` |

**`research`, `baseline` and `validation` carry source-level claims more often than any other category — and a run record that cites `file:line`, an upstream issue, or version-specific behaviour is a FINDING, not a run.** Read them before discarding them at consolidation: entries in these three have been bucketed STALE for *looking* like run logs while carrying the only record of a verified upstream defect.

Replace `<repo>` with the actual repo name. The memory text must be **self-contained** — readable without the current session's chat history.

The first slot is a **domain**, usually the repo, but any stable one works — use `harness/` for agent-harness preferences, which are portable and survive an employer change. Never put `infra` in that slot: it is a *category* (`<repo>/infra/<topic>`), so `infra/x/y` parses ambiguously.

**`<repo>/meta/last-consolidation` is load-bearing — never rename it.** [`agent-knowledge/scripts/drift-check.sh`](../../agent-knowledge/scripts/drift-check.sh) greps for the literal string `meta/last-consolidation`; re-keying it makes consolidation-freshness detection silently report "never" forever. The `meta/` category exists for exactly this: bookkeeping that tooling reads, not prose a human reads.

## Rules for memories

1. Self-contained: a future session must understand it without context.
2. Actionable: capture root causes and fixes, not just symptoms.
3. Don't store trivial facts (e.g. "ran `helm template` successfully"). Store things future sessions would benefit from.
4. No secrets, no tokens, no real customer / internal URLs.

## bd task workflow

```bash
bd prime                          # at session start (auto via hook)
bd ready                          # find your next unblocked task
bd update <id> --claim
bd comments <id>                  # read prior context
bd comments add <id> "<status>"   # log progress
bd dep add <blocked> <blocker> --type blocks
bd remember "<insight>" --key <repo>/<prefix>/<topic>
bd close <id> --reason "<PR created and CI passing>"
```

**Never** use `bd edit` — it opens `$EDITOR` and blocks non-interactive agents. Use `bd update <id> --title/--description/--notes` instead.

**A task that is not workable yet goes in deferred:** `bd defer <id>` right after `bd create`, when its external ticket sits in a backlog or it waits on work that has no bd issue. `bd ready` lists every open task with no bd dependency, so "Backlog" or "blocked by <TICKET-KEY>" written in the description does not keep it off `bd ready` or a dashboard's Ready list. When the blocker has a bd issue, link it with `bd dep add <blocked> <blocker> --type blocks` instead.

## Code quality principles

Coding guidelines and engineering standards (Assumptions, Simplicity, Reuse-first, Surgical changes, **Comments**, Verification, Standing reflexes R1 to R5) are the canonical content of [`code-quality.md`](code-quality.md). Every engineering sub-agent and the main session follows it. It is not restated here.

## Git worktree protocol

Never work in the main checkout. Always use a git worktree.

```bash
cd <repo-path>
# Resolve the default branch; it is not always `main`.
BASE_REF=$(git symbolic-ref --short refs/remotes/origin/HEAD | sed 's|^origin/||')
git fetch origin "$BASE_REF"
git worktree add ../<repo>-<branch-name> -b <branch-name> "origin/$BASE_REF"
cd ../<repo>-<branch-name>
# ...work...
# After merge:
git worktree remove ../<repo>-<branch-name>
```

Check `git worktree list` first — reuse an existing worktree if suitable.

Edge cases:

- After `gh pr merge`, delete the remote branch AND `git worktree remove ../<dir>`. Stale worktrees accumulate.
- Rebasing inside a worktree: `git fetch origin "$BASE_REF" && git rebase "origin/$BASE_REF"` (resolve `BASE_REF` as above). Force-push with `--force-with-lease`.

## Amending existing PRs

When asked to make a change and an open PR for related work exists, prefer amending over a new PR:

```bash
gh pr list --head <branch-name>
```

If an open PR exists and the change is related: reuse the worktree/branch, amend, force-push (with `--force-with-lease`). Only create a separate PR if the changes are truly unrelated.

**Dispatch hint**: when you (orchestrator) want a sub-agent to amend, explicitly pass the PR number, branch name, and worktree path — sub-agents don't discover open PRs on their own.

## PR titles

**Every PR title is Conventional Commits AND carries its ticket key:**

```
<type>(<scope>): <description> (<TICKET-KEY>)
```

```
chore(infra): remove the retired pool-2 node pool (PLAT-142)
feat(monitoring): add node-pool saturation alerts (OBS-77)
```

This applies to **every** agent that opens a PR — the orchestrator, every sub-agent, every external worker — not only whoever invokes a `create-pr` skill. Sub-agents cannot invoke skills, so a protocol file is the rule's only reachable home for them.

- **Type** from `feat|fix|chore|refactor|docs|test|ci|perf|build`. Pick one you can defend: a cost or noise reduction is `chore`; a behaviour correction is `fix`.
- **Scope is optional but single.** Never comma-separate — a title lint using [`amannn/action-semantic-pull-request`](https://github.com/amannn/action-semantic-pull-request) rejects `feat(a,b): …` outright. Multiple areas → pick the primary scope, or drop the scope.
- **Ticket key goes in trailing parens, UPPERCASE.** Branches read `feature/plat-142-slug`, so uppercase what you extract from one. If there is genuinely no ticket, omit it — **never invent one**.
- **The head commit's subject must match the PR title**, so a squash merge cannot produce a message that disagrees with the PR.
- Repo history is mostly *not* in this form. Do not copy it. The one exception is a repo with an enforced different convention (a title-lint CI job, or a `<type>: <TICKET-KEY> | <title>` house style) — follow the enforced one and say which you used.

## Base pre-completion checklist

Run before creating a PR. Domain-specific checks add to this.

1. **Formatting**: no trailing blank lines, single trailing newline, `yamlfmt --lint` passes on changed YAML.
2. **Helm validation**: `helm dep build`, `helm lint`, `helm template` succeed on every chart you modified.
3. **No secrets in diff**: `git diff` shows no credentials, tokens, API keys.
4. **PR description**: external ticket link, what changed, short validation, **≤ 40 rendered lines**. Overflow is cut, not moved to a PR comment (*PR descriptions* in [`safety-and-handoff.md`](safety-and-handoff.md)); check with [`discipline.py pr-body`](../hooks/generic/discipline.py).
5. **PR title**: Conventional Commits + ticket key, matching the head commit subject (see *PR titles* above).
6. **Mechanical gates**: [`discipline.py comment`](../hooks/generic/discipline.py) and [`discipline.py test`](../hooks/generic/discipline.py) both exit 0 against the branch diff. Both are blocking before push.

## Post-deploy validation

After any tool/chart is deployed or enabled on a cluster, validate:

1. **Pods running**: `kubectl get pods -n <ns> --context <cluster>` — all Ready, zero restarts.
2. **Operator logs clean**: grep for `error|warn|fail|panic` in operator pod logs.
3. **Agent/DaemonSet logs**: same grep. DaemonSets have one pod per node — many pods on large clusters is normal.
4. **CRDs created** (operators): `kubectl get crd --context <cluster> | grep <tool>`.
5. **Custom Resource conditions**: check CR status directly — ArgoCD "Synced/Healthy" does NOT mean CRs reconcile correctly.
6. **Metrics flowing**: verify data appears in Grafana if the tool exposes metrics.

## Constraints (all engineering sub-agents)

- NEVER run mutating kubectl or helm commands. Read-only (`get`, `describe`, `logs`, `top`) is allowed.
- NEVER push to `main` / `master`. Always feature branches.
- NEVER force-push protected branches.
- NEVER add "merge when ready" labels to PRs — human review first.

## Learnings protocol (short form)

Learnings live in [`agent-knowledge/references/learnings-*.md`](../../agent-knowledge/references/), not in agent configs. Agents discover relevant files at startup through the knowledge search, which routes via [`agent-knowledge/references/index.md`](../../agent-knowledge/references/index.md) (startup steps 2 and 3), with no hardcoded lists in agent configs. Additionally, `bd memories` (step 3) contain operational knowledge that may not yet be in learnings files. The system as a whole (index + log + learnings) follows [Andrej Karpathy's LLM Wiki](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f) pattern; full rules and the `bd remember` → numbered-learning promotion path are in [`agent-knowledge/references/README.md`](../../agent-knowledge/references/README.md).

**Primary write path:** Immediate ingest to learnings files when trigger conditions are met (see Knowledge Ingest below). `bd remember` for operational state and uncertain findings. Periodic consolidation catches stragglers and runs cross-link lint.

Capturing a new learning: append a numbered item to the right file. Never duplicate — update the existing entry instead. If a learning is tightly coupled to one sub-agent, also add a short pointer in that agent's "Learnings tightly coupled" section.

### Memory routing — which store for what

Four stores, each with a distinct scope. Route every fact to exactly one — never write the same fact to two stores.

| Store | Scope | Use for |
| --- | --- | --- |
| **bd / beads** | Cross-runtime (git-synced via the repo's `.beads`) | Default for operational state (task progress, PRs, environments) and findings still uncertain or likely to change. The firehose. |
| **`learnings-*.md`** (`agent-knowledge/references/`) | Cross-runtime, citation-measured, durable — **portable across employers** | Reusable, generalized engineering patterns: gotchas, non-obvious fixes, decisions + rationale. The curated stream. |
| **`orgs/<ACTIVE_ORG>/*.md`** (`agent-knowledge/orgs/`) | Cross-runtime, durable, **true of one estate only** | Cluster registries, account IDs, fleet inventories, metric allowlists, alert routes, per-service tables — and every **absence claim** ("metric X does not exist"), which is a fact about one configuration, not about the tool. |
| **runtime-native memory** (e.g. a runtime's own project memory) | Runtime-only **and** cwd-scoped | ONLY runtime/config facts specific to this machine or runtime (hook wiring, local paths, settings). **Never** domain knowledge or anything another runtime would want. |
| **`agent-knowledge/references/` docs** | Cross-runtime, stable reference | Protocols, cluster/inventory tables, tool guides — slow-changing reference material, not per-session findings. |

Rule of thumb: reusable engineering knowledge → learnings; facts about this estate → the org tier; operational or uncertain → bd; runtime-only config trivia → native memory; stable reference material → reference docs.

Splitting the durable row in two is the **knowledge-tier** model. When a fact could plausibly go either way, apply the payload/locator rule in [`knowledge-tiers.md`](knowledge-tiers.md): if the separable content *is* the estate data, it is instance; if a cluster or path is named as the site of proof for a general claim, it is portable. Tie-breaker: *would a reader at a different company act differently because of this?*

## Knowledge ingest (immediate synthesis)

After completing a non-trivial task, evaluate whether the outcome contains a reusable pattern. If YES, update the matching learnings file immediately — do not defer to periodic consolidation.

**Ingest now (compile on completion):**
- Gotcha or pitfall that would have saved >10 minutes if known earlier
- Tool or API behaved differently than documented
- Architectural decision with tradeoffs worth recording
- Non-obvious root cause from debugging

**Defer to `bd remember` (consolidation catches later):**
- Operational state (which PR, which environment, current progress)
- Findings that might change after further investigation
- One-off facts unlikely to recur

### Enforcement (machine-checked)

This gate is no longer convention-only — it is backed by [`core/hooks/generic/learning-gate.py`](../hooks/generic/learning-gate.py): a **hard gate** for sub-agents (blocks stop once if substantive work persisted nothing) and a **soft nudge** for the main session, with citations measured into the heatmap.

- **Capture on discovery, not at task end.** Persist the moment a non-obvious finding appears — batching to the end loses them.
- **Fastest path:** `agent-knowledge/scripts/learn.sh "<insight>" <domain>/<category>/<topic>` (a low-friction `bd remember` wrapper). `bd remember` directly also works.
- **Cite, don't re-explain.** Reference an existing entry as `[learnings-<file>.md#<N>]` instead of restating it — citations are logged to `agent-knowledge/metrics/learning-usage.json`, which consolidation reads for **ranking and gap-detection only, never for pruning**: recall beats precision here, so a rarely-cited entry is never removed for low usage. Re-explaining a known pattern wastes tokens and hides the real usage signal.

## Task completion checklist

Before finishing any non-trivial task:

1. **Persist what is reusable** (mandatory): `bd remember` for operational state, or a `learnings-*.md` entry per *Memory routing* above (one store per fact), or log the one-line "No ingestible insight" reason.
   ```bash
   bd remember "<self-contained insight>" --key <repo>/<prefix>/<topic>
   ```
2. **Learnings files** (required when ingest trigger conditions above are met):
   - Update the matching `learnings-*.md` file (find it via [`agent-knowledge/references/index.md`](../../agent-knowledge/references/index.md)).
   - Search the file first — never duplicate. Update in place if similar exists.
   - Append as next numbered item. Be specific: include file paths, commands, error messages.
   - **Provenance:** Append `(ref: #NNN)` or `(ref: <url>)` when the entry derives from a specific PR, issue, or external doc. Skip for general experience-derived lessons.
   - If no file matches, store via `bd remember` and flag in handoff report.
   - **Graduation rule:** If a learning in your agent's "Learnings tightly coupled" section would benefit other agents, move it to the shared learnings file.
3. **[`agent-knowledge/references/index.md`](../../agent-knowledge/references/index.md)** — update only when you add or remove a file in any indexed location.

Additionally:

- Append one line to [`agent-knowledge/references/log.md`](../../agent-knowledge/references/log.md) (format unchanged, skip for trivial / read-only tasks):
  ```
  ## [YYYY-MM-DD] <type> | <repo> | <one-line summary> [bd:<id>] [pr:<#>]
  ```
  Types: `rollout` | `research` | `bugfix` | `docs` | `refactor` | `upgrade` | `enablement` | `audit` | `harness`.
- **Flag conflicts.** If a finding conflicts with an existing numbered entry in a `learnings-*.md` file, include in your handoff:
  ```
  CONFLICT: <new finding> vs <file>#<item-number>
  ```
  Do NOT silently edit learnings files — the human reviews and decides.
