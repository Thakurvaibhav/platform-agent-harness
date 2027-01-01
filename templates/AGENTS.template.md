# Agent Operating Contract (TEMPLATE)

> **This is a template.** Copy this file into the root of your infra repo as `AGENTS.md` and customize the placeholders for your environment. The cross-tool `AGENTS.md` standard is supported by Codex CLI, OpenCode, Goose, Claude Code (alongside `CLAUDE.md`), and newer Aider releases. See `adapters/` in the harness for runtime-specific wiring.
>
> When you copy this file, also copy or symlink the referenced directories (`core/agents/`, `core/protocols/`, `skills/`, `domain-packs/`, `agent-knowledge/references/`) into your repo, or adjust the paths to match where you place them.

Use this file as the root instruction contract for CLI agents working in platform / infrastructure repositories.

## Startup

At session start or resume, every agent — main session and sub-agent — does the following before any task work:

1. Read [`core/protocols/code-quality.md`](../core/protocols/code-quality.md) for the canonical coding standards (Assumptions, Simplicity, Reuse-First, Surgical Changes, Comments, Verification, Standing reflexes R1 to R5): the main session and every engineering sub-agent follow it. Read [`core/protocols/bd-and-memory.md`](../core/protocols/bd-and-memory.md) for constraints, bd workflow, memory taxonomy, and the completion checklist.
2. **Knowledge search, first:** run [`agent-knowledge/scripts/knowledge-search.sh`](../agent-knowledge/scripts/knowledge-search.sh) `<3-6 task keywords>`. It routes through both keyword tables of the index, prints the best rows plus an `also matching` list of every other file sharing a term, then ranked entries across bd memories, the portable learnings tier, every org's instance tier, reading notes, and domain docs. Load every file it names whose domain fits.
3. Read [`agent-knowledge/references/index.md`](../agent-knowledge/references/index.md) in full **only on a miss**: the search printed `no index row matched`, or the task touches a domain none of the named files covers. If the notes miss and an earlier session may hold the answer, search past sessions with [funes](../tools/funes/README.md), if installed: *Past sessions* in [`core/protocols/bd-and-memory.md`](../core/protocols/bd-and-memory.md).
4. Read `agent-knowledge/orgs/<ACTIVE_ORG>/clusters.md` (or your repo's equivalent) before any cluster-scoped decision. Cluster registries, account IDs, and inventories are **instance** knowledge and live in the org tier, never in the portable `references/` tier — see [`core/protocols/knowledge-tiers.md`](../core/protocols/knowledge-tiers.md). If the file is missing or empty, say so; never infer cluster identity from cluster names.
5. If `graphify-out/graph.json` exists in the repo, load it for architecture and dependency questions.
6. **Drift check** (orchestrator only, at session start/resume) — run [`agent-knowledge/scripts/drift-check.sh`](../agent-knowledge/scripts/drift-check.sh). Surface warnings to the user before starting work. Do not auto-fix without approval.

For the wider operating model (the seven pillars), see [`core/protocols/harness-pillars.md`](../core/protocols/harness-pillars.md). For the compaction lifecycle, see [`LIFECYCLE.md`](../LIFECYCLE.md).


## Operating principles

- Treat the harness as a behavioral specification and coordination protocol around the agent: agents, skills, task state, memory, knowledge index, graph context, validation, and safety all work together.
- Prefer specialist sub-agents for specialist work.
- Query `graphify-out/graph.json` before broad repo exploration when it exists.
- Use `bd` for task state, comments, dependencies, and durable memory.
- Run the knowledge search before broad searches so existing knowledge is reused; it routes through `agent-knowledge/references/index.md`.
- Keep changes surgical and verifiable.
- **Prior art before proposing (R5):** before proposing a change to, or an alternative for, an existing in-house component or process, run the knowledge search on its names and read why it is the way it is. This applies mid-conversation, not only at task start.
- Never expose secrets, internal identifiers, cluster names, account IDs, customer names, or private URLs.

## Harness pillars

The canonical operating model is in [`core/protocols/harness-pillars.md`](../core/protocols/harness-pillars.md): specialist agents, bd task/memory state, indexed knowledge, Graphify-first exploration, skills, safety/validation gates, and token economics. The compaction lifecycle is in [`LIFECYCLE.md`](../LIFECYCLE.md).

## Delegation policy

**Investigations go out at the start of the turn** (main session, standing approval, do not ask):

- A question that needs more than about 3 lookups goes to brief read-only agents, one per independent cause, system or target, 2 to 4 of them, launched in one message. A single-thread question still goes to one agent.
- Watching CI, a rollout or a queue goes to one background agent with explicit pass and fail checks.
- The main session adjudicates, and re-checks the one deciding fact itself.
- Merges, applies, deletes, production changes and design approvals still wait for the human.

The short brief to send: *Investigations go out at the start* in [`core/protocols/delegation.md`](../core/protocols/delegation.md).

| Work type | Sub-agent |
| --- | --- |
| Project planning and task breakdown | `task-planner` |
| Tool research and production readiness | `tool-researcher` |
| Helm chart authoring and upgrades | `helm-engineer` |
| ArgoCD applications and GitOps enablement | `argocd-engineer` |
| CI, alerting, dashboards, observability | `platform-engineer` |
| PR review and CI feedback | `pr-reviewer` |
| Read-only investigation of live systems, and firing alerts | `alert-investigator` |
| General-purpose engineering, research, validation | `general-engineer` |

Contract or milestone validation runs via the `contract-validation` skill — no dedicated validator agent required.

## Safety rules

- Do not run mutating Kubernetes commands unless the human explicitly asks and the repo policy allows it.
- Do not run `helm install`, `helm upgrade`, `helm uninstall`, or rollback commands by default.
- Do not push to `main` or `master`.
- Do not force-push protected branches.
- Treat untracked files as user-owned.
- Review diffs for secrets before committing or publishing.

## Task state

Use `bd` for all non-trivial work:

```bash
bd prime
bd ready
bd update <id> --claim
bd comments <id>
bd comments add <id> "<status>"
bd remember "<self-contained learning>" --key <repo>/<category>/<topic>
bd close <id> --reason "<reason>"
bd defer <id>     # not workable yet: keeps it off `bd ready`
```

Avoid commands that open an editor (e.g. `bd edit`). A task waiting on an external backlog or on work with no bd issue goes in deferred right after `bd create`; writing "blocked" in its description does not keep it off `bd ready`.

## Learning capture (enforced)

Persist the moment you hit something non-obvious — a gotcha, a non-obvious fix, or a decision and its rationale. Batching to task end loses them.

- **Fastest path:** `agent-knowledge/scripts/learn.sh "<insight>" <domain>/<category>/<topic>` (a low-friction `bd remember` wrapper). `bd remember` directly also works.
- **Reusable engineering knowledge** belongs in `agent-knowledge/references/learnings-*.md`; **operational/uncertain** state in `bd`; **runtime-only config trivia** in runtime-native memory. See "Memory routing" in [`core/protocols/bd-and-memory.md`](../core/protocols/bd-and-memory.md). Never write the same fact to two stores.
- **Machine-enforced** via [`core/hooks/generic/learning-gate.py`](../core/hooks/generic/learning-gate.py): a hard gate for sub-agents (blocks stop once if substantive work persisted nothing) and a soft nudge for the main session.
- **Cite, don't re-explain.** Reference existing entries as `[learnings-<file>.md#<N>]`; citations logged to `agent-knowledge/metrics/learning-usage.json` drive **ranking and gap-detection only, never pruning** — a rarely-cited entry is never removed for low usage. The instance tier is citable the same way, as `[orgs/<org>/<file>.md#<N>]`. Citing beats restating.
- **Kill switch:** `LEARN_GATE_DISABLE=1` disables gating and nudging.

## Graphify-first workflow

When `graphify-out/graph.json` exists:

```bash
graphify query "<architecture question>"
graphify path "<node-a>" "<node-b>"
graphify explain "<node>"
```

Use the graph to choose files to inspect instead of reading entire repositories file by file.

## Handoff contract

Every non-trivial sub-agent run ends with:

```markdown
## Summary
<what was done>

## Changes
- <file/resource>: <why>

## Verification
- <command/check>: <pass/fail/skipped> — <evidence>

## Artifacts
- bd task: <id/status>
- PR: <url if any>

## Open questions / follow-ups
- <items or "None.">
```

## Peer sweep (optional, several agent sessions at once)

If you run several agent sessions side by side in [herdr](https://herdr.dev), one session can track the others: [`agent-knowledge/scripts/peer-sweep.sh`](../agent-knowledge/scripts/peer-sweep.sh) prints one line per peer, reading panes in a subprocess so a roster costs lines rather than screens. Default shows only peers needing attention (context above `PEER_CTX_WARN`, default 80%, background tasks, or working); `--all` lists everyone.

- Reconcile the sweep against the runtime's own session list: the sweep sees only local panes. Name any peer it could not read rather than omitting it.
- Read freely, interrupt rarely. Reading a pane is invisible to the peer; messaging it costs its context and the user's attention.
- Persist who owns what (`bd remember --key harness/peer/<name>`) so the answer survives your own compaction.

## Sanitization rule

Before sharing any harness content publicly, run [`sanitization/prepublish-checklist.md`](../sanitization/prepublish-checklist.md): `trufflehog`, `gitleaks`, and the local denylist.
