# Hooks

Hooks are optional automation glue. They never replace the canonical protocols — canonical behavior lives in [`core/protocols/`](../protocols/). Hooks just make it harder to forget.

The end-to-end compaction lifecycle these hooks implement is documented in [`LIFECYCLE.md`](../../LIFECYCLE.md).

## Generic hooks (portable shell)

| Path | Purpose |
| --- | --- |
| [generic/pre-task-check.sh](generic/pre-task-check.sh) | Checks required tools, notes Graphify availability, runs `bd prime` when possible. |
| [generic/post-task-memory.sh](generic/post-task-memory.sh) | Wrapper for `bd remember` with sanitization guard. |
| [generic/learning-gate.py](generic/learning-gate.py) | Learning-capture gate; records usage telemetry — reads + citations (see below). |
| [generic/discipline.py](generic/discipline.py) | The three blocking gates, one tool, selected by first argument. **`comment`**: banned refs, 2-line block ceiling, per-file density, 13-line ceiling on a Python function / function-body docstring. **`test`**: added test LOC within `TEST_FIXED_LINES + MAX_TEST_RATIO x` added prod LOC (defaults `220` and `1.2`). **`pr-body`**: visible non-blank lines within `MAX_BODY_LINES` (default `40`), taking `--file <body>` before `gh pr create`, `--pr <n>` on an open PR, or a body on stdin. |
| [generic/dispatch-prior-art.py](generic/dispatch-prior-art.py) | PreToolUse on the sub-agent dispatch tool: injects the prior-art search paragraph into any brief that lacks it. |
| [generic/delegation-nudge.py](generic/delegation-nudge.py) | UserPromptSubmit + PostToolUse, opt-in: restates the delegation rule with each prompt and speaks up after every 6 direct lookups with no handoff. Never blocks, ignores sub-agents, fails open. **A weak backstop:** the written rule in [`core/protocols/delegation.md`](../protocols/delegation.md) does most of the work. Env: `DELEGATION_NUDGE_LIMIT`, `DELEGATION_NUDGE_DISABLE=1`. |
| [generic/kube-write-guard.py](generic/kube-write-guard.py) | PreToolUse on the shell tool: a `kubectl`/`helm` write must name its context (`--context` / `--kube-context`) and that context must be in `KUBE_WRITE_ALLOWED_CONTEXTS` (comma-separated). Unset or empty denies every recognised write, a repeated context flag or a cluster-redirecting flag (`--cluster`, `--server`, `--kubeconfig`, `KUBECONFIG=`) denies, and a write behind a wrapper (`timeout`, `sudo`, `xargs`, `sh -c`) can be denied but never allowed; reads and non-kube commands pass through to the normal permission flow. An allowlisted write is returned as `allow`, so list only disposable dev or sandbox contexts. Wire it as a PreToolUse hook matching the shell tool (`Bash` in Claude Code). |

> The knowledge-home scripts (`knowledge-search.sh`, `drift-check.sh`, `learn.sh`) live in [`agent-knowledge/scripts/`](../../agent-knowledge/scripts/), not here — they belong to the shared knowledge home, not the runtime event hooks.

## learning-gate.py — capture enforcement + measurement

[`generic/learning-gate.py`](generic/learning-gate.py) turns the soft "remember to persist learnings" convention into a machine-checked gate, and measures which learnings actually get read and cited so consolidation can rank files and detect coverage gaps (never prune by usage). Stdlib only; it reads a JSON event on stdin and parses a transcript. **Which transcript depends on the event:** `SubagentStop` carries the stopped worker's own record at `agent_transcript_path`, while `transcript_path` on that same payload is the PARENT session. Grading the parent is the natural bug here and it is silent both ways — a worker that captured nothing passes, and a diligent one is blocked for the main session's churn. Every other event carries only `transcript_path`. It targets Claude-Code-style JSONL transcripts and may need a small `parse_transcript` tweak per runtime (see the file header).

Two events (map to your runtime's equivalents):

| Event | Behavior |
| --- | --- |
| `SubagentStop` | **Hard gate.** If a sub-agent did substantive work (file edits, commits/PRs, or at least `LEARN_TOOLUSE_READONLY` tool calls) but persisted nothing (`bd remember` / `bd comments add` / `learn.sh` / a `learnings-*.md` or native-memory edit), it blocks the stop **once** with a reason telling the agent to persist now or state nothing was non-obvious. A `stop_hook_active`-style flag prevents blocking loops. Reading notes without citing them never blocks. |
| `UserPromptSubmit` | **Soft nudge.** For the long-lived main session: a debounced one-line reminder when work has outpaced persistence by `LEARN_MAIN_GAP`. Never blocks. |

Both paths record usage telemetry under `${HARNESS_METRICS:-~/.agent-knowledge/metrics}`: per-file **read** counts in `learning-reads.json` (the primary signal, incremented on every `learnings-*.md` Read) plus `learning-reads.jsonl`, and per-entry `[learnings-<file>.md#<N>]` **citation** counts in `learning-usage.json` plus `learning-citations.jsonl`. [`templates/commands/consolidate.md`](../../templates/commands/consolidate.md) reads these for **ranking and gap-detection only — never for pruning**. Per-transcript dedupe (a `/tmp` marker) prevents double-counting on transcript growth.

Reads of the **router files** — `index.md` and the protocol files the startup checklist names first — are counted too, so "was the startup checklist actually followed?" has an answer. This is read tracking **only**: the router names are deliberately absent from the capture branch, because editing a protocol file is not persisting a learning and counting it would let an agent satisfy the hard gate by touching the rules it is graded against.

| Env var | Default | Effect |
| --- | --- | --- |
| `LEARN_GATE_DISABLE` | unset | `1` disables both gating and nudging (citation logging still runs). |
| `LEARN_METRICS_DISABLE` | unset | `1` disables read/citation logging (gating/nudging still runs). |
| `LEARN_TOOLUSE_READONLY` | `20` | Tool calls that count as "substantive" for the hard gate when nothing was edited. The former name, `LEARN_TOOLUSE_MIN`, still works. |
| `LEARN_MAIN_GAP` | `2` | Work-minus-persist gap that triggers the soft nudge. |
| `HARNESS_METRICS` | `~/.agent-knowledge/metrics` | Where usage telemetry (reads + citations) is written. |
| `HARNESS_ROUTER_FILES` | `index.md,bd-and-memory.md,code-quality.md` | Comma-separated router files whose reads are counted. Rename them here if your layout differs. |

## The discipline gates

[`generic/discipline.py comment`](generic/discipline.py) and [`generic/discipline.py test`](generic/discipline.py) share one interface — `--staged`, `--base <ref>`, a bare invocation (diff vs merge-base with the **resolved** base branch — `--base`/`$BASE_REF`, else the PR's `baseRefName`, else `origin/HEAD`), or a diff on stdin with `-`. Exit `0` clean, `1` findings, `2` usage error **or an unresolvable base** — a gate that could not measure must never read as a pass. Both are **blocking** before a push and both are re-run at review time.

They bound the two things a reviewer otherwise keeps writing by hand:

- **Prose volume.** The docstring rule matters as much as the `#` rules: without it an author moves an essay out of a comment block into a triple-quoted string and passes untouched. Module and class docstrings are exempt at any length — the target is a multi-paragraph *function* docstring, or narrative prose standing in a function body.
- **Test volume.** The allowance is affine (`FIXED + RATIO x prod`), not a plain ratio, because one test carries a fixed scaffolding cost that does not shrink with the change.
- **PR-body volume.** [`generic/discipline.py pr-body`](generic/discipline.py) bounds the same prose one surface over: an author who cannot put the essay in a comment block puts it in the PR description. It counts only what a reader sees before expanding anything, so collapsed `<details>` and bot-injected HTML comments cost nothing, and it reads a body file (`--file`) before the PR exists rather than a diff.

Both thresholds are env-tunable (`MAX_COMMENT_LINES`, `MAX_DOCSTRING_LINES`, `TEST_FIXED_LINES`, `MAX_TEST_RATIO`). Retune to the repo rather than waiving the gate — a count can be argued with only by changing the count. The standards they enforce are canonical in [`core/protocols/code-quality.md`](../protocols/code-quality.md).

**Prove a gate can fail before trusting it.** Feed each one a diff built to trip it and confirm it exits 1, then a clean control and confirm it exits 0. A threshold that has never fired has not been shown capable of firing.

## Adapter hooks (Codex CLI)

| Path | Event | Purpose |
| --- | --- | --- |
| [codex-cli/codex-stop-capture-gate.sh](codex-cli/codex-stop-capture-gate.sh) | Stop | Learning-capture gate for Codex workers: same policy as `generic/learning-gate.py`'s hard gate, with a Codex transcript adapter. Wiring: [adapters/codex-cli/README.md](../../adapters/codex-cli/README.md). |

The policy is shared, so the two files change together. What is Codex-specific is only the transcript shape: Codex records a file write as `custom_tool_call(name=apply_patch)` plus `patch_apply_end` rather than a `function_call`, and carries the shell script in `input` on current rollouts and in `arguments.cmd` on older ones. Reading one shape only leaves every command invisible and the gate grades a busy session as idle.

Detection reads **tool-invocation fields only**, never message, reasoning or tool-output lines: a session-prime hook injects protocol text containing `bd remember ... --key` and the learnings filenames into the transcript, so a naive grep finds "captured" in every session and the gate silently never fires.

## Adapter hooks (Factory Droid examples)

These run in the Factory Droid runtime but the patterns translate directly to other runtimes that expose comparable hook events.

| Path | Event | Purpose |
| --- | --- | --- |
| [factory-droid/ctx-threshold-warn.py](factory-droid/ctx-threshold-warn.py) | UserPromptSubmit | Uses [`core/statusline/statusline-context.py`](../statusline/statusline-context.py) to compute actual utilization and nudges `/compact` past `CTX_COMPACT_THRESHOLD` (default 85%). |
| [factory-droid/pre-compact-bd-sync.py](factory-droid/pre-compact-bd-sync.py) | PreCompact | Parses transcript, extracts PR / bd / ticket refs, writes a session checkpoint file under `${PRECOMPACT_DIR:-$HARNESS_HOME/pre-compact}`, adds snapshot comment to every in-progress bd task. A compaction checkpoint is neither durable nor reusable, so it fails the bar for a memory — and one written per compaction under a fixed key regrows after every consolidation sweep. `post-compact-prime-reminder.sh` reads it back; **move one half and the other becomes a write-only loop.** |
| [factory-droid/post-compact-prime-reminder.sh](factory-droid/post-compact-prime-reminder.sh) | SessionStart | Reloads bd context with `bd prime` after compaction and injects the checkpoint the PreCompact hook wrote. |

## Companion helper

[`core/statusline/statusline-context.py`](../statusline/statusline-context.py) is a generic JSONL transcript parser returning `{pct, tokens, ctx_max, model, cpt}`. Both the statusline and the threshold-warn hook import it.

## Adoption rules

- Keep hooks small and auditable.
- Keep secrets out of hook files.
- Runtime-specific config belongs in adapters or local settings, not public root docs.
- Hooks should call the same protocols documented elsewhere instead of inventing separate behavior.
