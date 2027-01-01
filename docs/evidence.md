# Evidence

The README quotes a few headline numbers. This page is the other half: a sample of the
corpus those numbers come from, so you can judge the source rather than take the claims.

Every item in the first part is a real entry in [`agent-knowledge/references/`](../agent-knowledge/references/),
quoted as it appears there, with its citation key. The second part,
[measured on this harness](#measured-on-this-harness), is what its own changes did.

The corpus grows, so count it rather than trusting a number on a page:

```bash
ls agent-knowledge/references/learnings-*.md | wc -l                 # files
grep -hE '^[0-9]+\. ' agent-knowledge/references/learnings-*.md | wc -l   # entries
```

Instance details — cluster names, project ids, service names — are genericized to
`<placeholders>` on the way out of the private harness this is derived from. The measurements are not.

---

### A hard-coded diff base produces a gate whose failure mode is a PASS
`learnings-code-review.md#108`

> Two active repos here default to **different** branches (`dev` and `main`). Measured cost of
> getting it wrong on the `dev`-default repo: the correct base gave **11 files / 92 insertions**;
> hard-coded `origin/main` gave **80 files / 4,392 insertions** — […] which is how a discipline
> gate invents findings in files the PR never touched.

This is why every gate and worktree recipe in the harness resolves the base ref from
`origin/HEAD` instead of assuming `main`.

### An unanchored email regex in a logging filter is an unauthenticated ReDoS
`learnings-code-review.md#121`

> measured **11.9 ms at 2 KB, 195 ms at 8 KB, 790 ms at 16 KB, 3.13 s at 32 KB** (4× per doubling)
> — all synchronous inside a logging filter on the access line, so it blocks the event loop for
> unrelated requests and **needs no authentication**.

### Recompressing image layers gzip → zstd buys a third of the quoted number
`learnings-container-images.md#8`

> Measured on five SHA256-verified real layers: **1,582.9 MB gzip → 1,482.6 MB zstd-3, a 6.34 %
> saving**, not the 10-20 % commonly quoted […] note that a version census proves only the decoder
> floor: no image has actually been deployed.

### A warm pool is sized by arrival rate × refill time, not by concurrency
`learnings-agent-sandbox.md#64`

> `spec.replicas` counts **idle** warm pods, but the common formula sizes it to a multiple of the
> EMA of concurrent in-use claims. Measured on a real pool: 154 active long-lived claims against 40
> warm wanted 185 (clamped), while the actual need was set by how many new claims arrive inside one
> refill window.

### Grading a latency change on sampled events gets it wrong in both directions
`learnings-code-review.md#51`

> the correctness lens was wrong twice before measurement settled it […] **n=400 for the exact
> production image was strictly BIMODAL: median 0.358 s, p75 0.436 s, then p90 97.7 s**

### Most quoted agent A/B results are below the measurement floor
`learnings-agent-workflow.md#279`

> ~253 paired examples for 80 % power on a 5 pp effect (one-sided, α .05); 50 examples ≈ **35 %**
> power, 100 ≈ **51 %** […] **Treat any sub-10 pp harness claim at N<100 as unmeasurable and say so.**

Including the ones on this project's own README. They are reported as measured, not as proven.

### Two gates in this repo were checking nothing

A health-check function was defined and never called, so every "all clear" it printed was silent
about the thing it claimed to cover. A comment-policy gate only inspected lines *starting* with a
comment token, so the rule it enforced was avoidable by moving the comment inline. Both shipped in
this repository, were found by audit, and are fixed in
[`agent-knowledge/scripts/drift-check.sh`](../agent-knowledge/scripts/drift-check.sh) and
[`core/hooks/generic/discipline.py comment`](../core/hooks/generic/discipline.py) — and the
CI in [`.github/workflows/ci.yml`](../.github/workflows/ci.yml) now runs this repository's own gates
against itself on every pull request, which is the only reason to believe the next one is checking
anything.

---

## Measured on this harness

One user, one estate, small samples. Read these as what happened here, not as what will happen to you.

### Handing investigations to agents by default

The rule in [`core/protocols/delegation.md`](../core/protocols/delegation.md): a question that needs more
than about 3 lookups goes to read-only agents at the start. Main sessions only, per message from the user:

| | Two weeks before | One week after |
|---|---|---|
| Lookups done in the main session | 2.9 | 2.2 |
| Agents launched | 0.20 | 0.26 |
| Messages that launched two or more agents | 3.5% | 7.1% |
| Turns with 6 or more lookups and nothing handed off | 13% | 8.2% |

- **The rule did most of the work, not the hook.** The nudge fired in 16 turns, and 2 led to a handoff.
- **Nearly all that stayed inline belonged there.** Of 22 long turns with no handoff, 2 were investigations
  that should have gone out. The rest were building work or quick follow-ups.
- **It costs more.** In a few trials an investigation cost $2.70 to $7 with agents, against $0.40 to $1.40
  inline. You are buying a main session that stays free and keeps its context. The timebox in the brief is a
  request: agents in those trials did not keep to four minutes.
- **Wording decides whether a nudge works.** "If nearly done, finish" was ignored for 20 more calls. "Answer
  now or hand off" made answers shallower and missed a real fault. "This is a handoff point, not a reason to
  wrap up early" got a handoff in 3 of 3 trials.

Limits: 1,193 messages before and 267 after, the second set from a quiet holiday week, with no control
group. The trials were a few questions, so read their costs as a range, not an average.

### Searching past sessions: funes against a small script

50 questions, frozen before the test, over seven weeks of sessions. Fresh agents answered each question with
one tool or the other, at most 6 calls per question. Two blind graders from different model vendors scored
every answer and agreed on 90 of 100.

| Fully right, out of 50 | Grader 1 | Grader 2 |
|---|---|---|
| [`funes`](../tools/funes/README.md) | 46 | 42 |
| A small search script over the same transcripts | 43 | 39 |

The margin is small and does not prove that funes is better. It was kept because a near tie favours the tool
with no script to maintain. Both correctly said "not found" on all 5 questions that had no answer. The
larger result is that an agent searching old sessions, with either tool, answered most questions.

Limits: one person's sessions and questions, and one agent model.

### Why `rtk` was removed

[`rtk`](https://github.com/rtk-ai/rtk) compresses command output before an agent reads it. This harness used
to recommend it and wire it in as a hook. Fourteen days of its own history:

| | |
|---|---|
| Commands it handled | 15k |
| Tokens it reported saving | 9.9M |
| Saved once the agent runtime's own output cap is counted | about 1.4M |
| Runs that saved nothing | 61% |
| Commands refused because a hook changed the input after the permission check | hundreds |

Limits: one user's command mix, and the 1.4M is an estimate.

It also dropped whole files from `gh pr diff`: on one 9-file PR, two were missing. The write guard still
recognises commands that start with `rtk`, in case you use it.

---

## How the corpus works

Entries are numbered and append-only. Nothing is deleted: a duplicate is merged into the lower
number leaving a `MERGED into #N` marker, and a corrected entry is marked `SUPERSEDED by #N` with
its original body intact — because entries are cited as `[file.md#N]` from other files and from
agent memory, and a deletion breaks those references silently.

Knowledge is two-tier. Portable method and vendor behaviour live in
[`agent-knowledge/references/`](../agent-knowledge/references/); anything true of only one estate
lives in a per-org tier that does not ship. The discriminator is in
[`core/protocols/knowledge-tiers.md`](../core/protocols/knowledge-tiers.md).
