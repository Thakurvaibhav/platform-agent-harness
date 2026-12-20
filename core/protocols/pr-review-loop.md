# PR Review Loop

A second-agent pass on infrastructure PRs catches drift between intent and diff before a human looks at it.

## Dispatch matrix

The orchestrator (or the agent that opened the PR) decides whether to dispatch [`core/agents/pr-reviewer.md`](../agents/pr-reviewer.md).

### Always dispatch

- Helm chart changes (any chart-author sub-agent or human).
- ArgoCD application or values changes.
- CI / alerting / SLO / observability changes.
- Any PR touching more than ~5 files or ~100 lines.
- Any PR touching security-sensitive paths: secrets, RBAC, NetworkPolicies, escalation policies, image policies, admission controllers.

### Never dispatch

- **A DRAFT PR. This outranks every *Always dispatch* row, including the security-sensitive ones.**
  A draft means the author wants to read their own code and iterate; a review posted onto work that
  is still moving is noise. The review is **deferred, not skipped**: it fires when the PR is marked
  ready for review, which is when its findings are worth acting on. A draft touching RBAC, secrets
  or a NetworkPolicy still gets its full sensitive-tier pass, just at that later moment. An explicit
  request to review a draft is the exception.
- Docs-only changes (README, CHANGELOG, comments).
- Single-value config changes under ~10 lines.
- User explicitly says "trivial", "skip review", or "no review".

### Use judgment

- 3–5 files, 50–100 lines: dispatch if logic changes, skip if pure scaffolding.
- Worker-sub-agent PRs: dispatch when the original task was non-trivial.
- Cross-cutting refactors: dispatch regardless of size.

### Review depth tiers

The reviewer self-triages (its Step 0.5), but name the tier you expect in the dispatch prompt so a mismatch surfaces. Effort scales with blast radius:

- **sensitive** — RBAC, secrets, NetworkPolicy, admission/policy controllers, CRD/operator config, any production-cluster manifest, auth/ingress filter config. Gets **rendered proof + cross-model verify** of every blocking finding. Prefer a stronger reviewer model when the runtime supports it.
- **standard** — everything else non-trivial; rendered proof required if it touches chart templates or values.
- **trivial** — see *Never dispatch*.

### Review style: single vs Parallax

The reviewer runs in one of two styles (its **Operating modes**), set independently from the tier:

- **Parallax** (default for standard/sensitive) — two independent model lenses on the same PR, posted as **two separately-branded reviews**:
  - **🔍 correctness lens (Claude)** — the reviewer's own pass (claims, wiring, conventions, rendered proof; refute stale bot findings).
  - **🧨 adversarial lens (Codex)** — an independent [`agent-knowledge/scripts/codex-dispatch.sh`](../../agent-knowledge/scripts/codex-dispatch.sh) pass in a read-only worktree at the merge-base that tries to *break* head against the PR's claims (helm dep build/lint/template, negative controls, guard fail-closed tests, per-env render matrix). It never sees the correctness lens's findings; divergence is signal — both are posted even when they agree.
- **single** — the one-lens flow (reviewer only). Use for the **trivial** tier or when you pass `single`.

Two entry points feed the reviewer:

| Entry point | Who opened the PR | Style + action mode |
| --- | --- | --- |
| **Automatic** (orchestrator) | one of our own sub-agents | **`parallax` + `fix`** — the reviewer may push fixes to our branch. |
| **Manual** (`parallax-review` skill) | an external author | **`parallax` + `review-only`** — comment-only; **never push** to someone else's branch, so the two branded reviews are the whole deliverable. |

Set `Style:` and `Mode:` explicitly in the dispatch prompt (below). For a `sensitive` PR, prefer a stronger reviewer model for the correctness lens when the runtime supports it.

## Dispatch prompt template

```markdown
Goal: Review and fix PR <url>
Context: <one-line summary of the original task>
Key files: <paths most relevant to the change>
Constraints: <what to preserve / not touch>
Tier: <standard | sensitive>   # sensitive → expect rendered proof + adversarial lens
Style: <parallax | single>     # parallax → two branded lenses (correctness + adversarial)
Mode: <fix | review-only>      # review-only (external PR) → comment-only, never push
Protocol: Triage tier, render proof at merge-base for chart/values PRs, run the correctness pass,
  dispatch the independent adversarial (Codex) lens for parallax, fix blocking issues (fix mode only),
  reply to AND resolve every bot thread (fix mode only), check CI, iterate at most 2 times, post the two branded
  lenses (parallax), then hand off to human.
Verify by:
- <check 1>: <pass/fail criterion>
- <check 2>: <pass/fail criterion>
Before finishing, persist any non-obvious finding:
bd remember "<insight>" --key <repo>/<prefix>/<topic>
```

Specify a different model from the creating sub-agent when the runtime supports it — a fresh perspective catches more issues.

## Known-bot handling

Public PR-comment bots (e.g. `cursor[bot]`, `coderabbitai[bot]`) post findings several minutes after a PR opens. The reviewer should:

1. Identify expected bots from the repo's review config.
2. Wait up to a budgeted window (e.g. 10 minutes total, polling in parallel) for each bot to post a review, top-level comment, or inline comment.
3. Read all bot findings into the review context before doing its own pass.
4. Reply once per bot finding using the categories below, citing fix commits or specific technical evidence — then **resolve the thread** (bot resolve command, or the host's `resolveReviewThread` API) so the PR hands off with zero open bot threads. Only resolve a finding you actually addressed.

| Category | When to use |
| --- | --- |
| Fixed | A commit in this loop fixes it — cite the SHA. |
| Acknowledged | Valid finding but non-blocking — say why it is deferred. |
| Disagree | False positive or misread context — cite specific evidence. |
| Out of scope | Valid but belongs in a separate task — link the bd task. |

Never silently ignore a bot finding. If you have nothing to say, choose `Disagree` with a one-line reason or `Acknowledged` if it is noise.

**`review-only` (someone else's PR): skip step 4.** Bot threads on their PR are theirs: do not reply to them, resolve them, or trigger a bot. Still read every finding (step 3), and when one of yours matches a bot's, say so in your review and link that bot comment rather than restating it.

## Iteration cap

**Two fix iterations is the hard cap.** After two, document the unresolved item and hand off.

## Review checklist

1. Correctness
2. Security and secret exposure
3. Reuse and duplication (search `utils/`, `helpers/`, `common/`, `shared/`, `lib/` first)
4. Repo conventions and style
5. Edge cases (nil, empty, boundary, timeout)
6. Completeness against the original task summary
7. Validation and CI status

## Posted output format

Everything the reviewer posts on a PR — summary comment and both lenses — is **folded by actionability, not by summary-vs-detail**. Above the fold goes what a human must act on; everything else collapses into `<details>`. Nothing is deleted: it moves inside a fold at full length, and a collapsed block is still a posted claim the reviewer is accountable for.

**Above the fold, in this order, and nothing else:**

1. **Verdict line** — `<lens emoji + name> — N blocking, M suggestions · tier: <tier>`. Counts first, adjectives never.
2. **Blocking findings**, numbered, **one line each**: `` `path:line` — consequence. Fix: <action>. `` The consequence is the point — "nodeAffinity pins a deleted pool" is a description, "unschedulable" is why someone keeps reading. A finding with no statable consequence is not blocking; demote it.
3. **Visible blocking findings cap at 5.** Number 6 onward go under `<details><summary>N further blocking findings</summary>`.
4. **`Unresolved:`** — one line, always above the fold.

**Behind a fold — one `<details>` per block present, each summary carrying its own count:**

| Block | `<summary>` shape |
| --- | --- |
| Non-blocking suggestions | `N suggestions (non-blocking)` |
| Adversarial mutation detail | `Adversarial lens — N mutations, K escaped` |
| Rendered proof / render matrix | `Render matrix — N clusters changed, K NO-BASE` |
| Bot roster — posted **and** timed out, replies by category, threads resolved | `Bots: <bot> ✓, <bot> timed out` |
| Tier rationale, claims verified, mechanical gates, preflight, CI, iterations, human comments | `Tier rationale · claims · CI` |

Rules that do not bend:

- **Each lens keeps its own post.** Never merge the correctness and adversarial lenses into one comment — the same fold is applied twice.
- **Unresolved items, and a 2-iteration cap hit with findings still unfixed, stay above the fold.** Collapsed, "review complete" reads as "ready to merge".
- **A `<details>` block whose count is 0 is omitted**, not posted empty.
- **The 🤖 sign-off is the last line of every post, outside every fold** ([`safety-and-handoff.md`](safety-and-handoff.md)).
- When the lenses disagree, each post carries a one-line `Lens split: …` pointer to the other, above the fold. The human adjudicates; never silently reconcile.
- GitHub needs a blank line after `<details>` and before `</details>` for Markdown inside the fold to render.

### Summary comment shape

```markdown
<!-- pr-reviewer:v1 -->
🔧 pr-reviewer — N blocking, M suggestions · tier: <trivial | standard | sensitive>

**Blocking**
1. `path:line` — <consequence>. Fix: <action>. <Fixed in `<sha>` | UNFIXED — iteration cap>

<details><summary>M suggestions (non-blocking)</summary> … </details>
<details><summary>Render matrix — N clusters changed, K NO-BASE</summary> … </details>
<details><summary>Bots: <bot> ✓, <bot> timed out</summary> … </details>
<details><summary>Tier rationale · claims · CI</summary> … </details>

**Unresolved**: <one line, or "none">

🤖
```

The `<!-- pr-reviewer:v1 -->` marker lets later tooling identify these comments without depending on the account name.

### Parallax output shape (parallax style)

In parallax style the reviewer posts **two separately-branded reviews**, each folded exactly as above and each carrying a stable HTML marker:

```markdown
<!-- parallax:correctness -->
🔍 Parallax · correctness lens — N blocking, M suggestions · tier: <tier>
```

```markdown
<!-- parallax:adversarial -->
🧨 Parallax · adversarial lens — N blocking, M suggestions · tier: <tier>
```

The correctness lens folds render proof, bot adjudication, and tier rationale. The adversarial lens folds its mutation detail (`Adversarial lens — N mutations, K escaped`) and reproduction log.

**The adversarial report is posted verbatim inside its folds** — never softened or re-rationalized. The above-fold lines are a lossless index into that text: a finding may be re-worded into the `location — consequence. Fix:` shape, but never dropped, downgraded, or re-ranked. Demoting another model's call defeats the reason a second lens was paid for.
