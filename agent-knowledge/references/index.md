# Reference Index

Master catalog for the harness. Agents check this file **before** broad searches when they need to
know whether guidance already exists.

**There are two keyword tables, and you must scan BOTH** — *Topic learnings* for portable method,
*Instance tier* for what is true of the estate you are working in. Instance keywords are the proper
nouns: services, clusters, projects, repos, pipelines, tickets, teams. A portable row can never answer
a question about those, so a one-tier index quietly routes every estate question to whichever portable
file happens to carry the largest keyword surface. That file is usually the biggest one in the corpus,
and it is the wrong answer. Match keywords to your task and load every file that overlaps.

> **Maintenance:** Update this file whenever you add or remove a doc. Update only the affected row.

## Root

| Path | Purpose |
| --- | --- |
| [`README.md`](../../README.md) | Project positioning, value-prop numbers, 5-minute adoption, repository map |
| [`AGENTS.md`](../../AGENTS.md) | Instructions for agents working inside the harness source repo itself |
| [`LIFECYCLE.md`](../../LIFECYCLE.md) | Canonical bd memory + compaction lifecycle, with diagram |
| [`templates/AGENTS.template.md`](../../templates/AGENTS.template.md) | Instruction contract that users copy into their infra repo |

## Agent knowledge home

| Path | Purpose |
| --- | --- |
| [`agent-knowledge/README.md`](../README.md) | Shared knowledge-home explainer: layout, how each runtime reaches it, deployment note |
| [`agent-knowledge/env.sh`](../env.sh) | The single switch: `WORK_ROOT`, `BEADS_DB`, `HARNESS_HOME`, `HARNESS_DOCS`, `TRACKER_BASE_URL`, `ACTIVE_ORG`. Ships generic defaults only; real values go in the gitignored `$HARNESS_HOME/config.sh` (copied from `config.template`). `env.sh --config` prints each setting with its provenance |
| [`agent-knowledge/orgs/README.md`](../orgs/README.md) | Instance knowledge tier: per-org directories, basename-collision rule, why `ACTIVE_ORG` never narrows a read |
| [`agent-knowledge/references/consolidation-workflow.md`](consolidation-workflow.md) | Promoting bd memories into `learnings-*.md` and retiring what is covered: discard log before any forget, write-verify-forget ordering, reciprocal-link guard |
| [`agent-knowledge/references/playbook-alert-investigation.md`](playbook-alert-investigation.md) | Read-only alert triage: capability preflight, evidence controls, call-path analysis, scope and impact, detection timing, triage card |
| [`agent-knowledge/references/learnings-validation-framework.md`](learnings-validation-framework.md) | Designing a check catalog run across many targets: false-PASS classes, arming/negative controls, insufficiency vs failure, grading measurement rather than faults; offline proof recipes (render matrix, `envtest`, character-level diff, volume gates, denylist non-vacuity) |
| [`agent-knowledge/references/learnings-agent-sandbox.md`](learnings-agent-sandbox.md) | Sandboxed-workload networking: egress control, credential brokering, admission as the launch gate, why pod labels are not a trust boundary; warm-pool readiness and adoption, claim lifecycle, release-asset and CRD-migration mechanics; node-pool constraints in `learnings-gke.md`, the `runsc` runtime itself in `learnings-gvisor.md` |
| [`agent-knowledge/references/README.md`](README.md) | How the local knowledge base works + Karpathy LLM Wiki credit |
| [`agent-knowledge/references/index.md`](index.md) | This master catalog |
| [`agent-knowledge/references/log.md`](log.md) | Append-only work-log chronology |
| [`agent-knowledge/scripts/knowledge-search.sh`](../scripts/knowledge-search.sh) | Search bd memories + this index + learnings + every org + domain docs; leads with the index rows matching the most query terms plus an `also matching` list of every other row sharing a term, then ranked entries |
| [`agent-knowledge/scripts/drift-check.sh`](../scripts/drift-check.sh) | Harness health: graph freshness, learnings staleness, memory bloat, consolidation overdue |
| [`agent-knowledge/scripts/learn.sh`](../scripts/learn.sh) | One-liner `bd remember` wrapper; finds the `.beads`-owning dir from CWD |
| [`agent-knowledge/scripts/codex-dispatch.sh`](../scripts/codex-dispatch.sh) | Cross-runtime subagent parity: wraps `codex exec` with specialist role + hive preamble |
| [`agent-knowledge/scripts/codex-session-prime.sh`](../scripts/codex-session-prime.sh) | Codex SessionStart hook: warms bd hive, emits valid JSON hook output |
| [`agent-knowledge/scripts/peer-sweep.sh`](../scripts/peer-sweep.sh) | One line per peer agent session in herdr (context %, background tasks, status); `--all` lists every peer, the default only those needing attention |
| [`agent-knowledge/scripts/render-matrix.sh`](../scripts/render-matrix.sh) | Parallel per-environment `helm template` vs merge-base; R1 offline proof at fleet width (`NO-BASE` = unverified, not "new") |
| [`agent-knowledge/dupin/README.md`](../dupin/README.md) | dupin: a local, auto-refreshing "what needs me now" dashboard (PRs, tracker tickets, the bd bench with Ready, Blocked and Deferred groups, harness health, cloud auth). Panels are drop-in collectors; contract in [`agent-knowledge/dupin/CONTRACT.md`](../dupin/CONTRACT.md) |
| [`agent-knowledge/metrics/README.md`](../metrics/README.md) | Usage metrics explainer: per-file read counts + append-only citation log |
| [`agent-knowledge/reading/index.md`](../reading/index.md) | Reading-notes corpus catalog: external-source distilled notes (separate trust tier from learnings) |
| [`agent-knowledge/reading/_template.md`](../reading/_template.md) | Reading-note template: frontmatter + TL;DR + takeaways + "how this applies" + cross-links |

## Core protocols

| Path | Purpose |
| --- | --- |
| [`core/protocols/harness-pillars.md`](../../core/protocols/harness-pillars.md) | The seven pillars: specialist agents, bd substrate, indexed knowledge, Graphify, skills, safety, token economics |
| [`core/protocols/delegation.md`](../../core/protocols/delegation.md) | Routing table, when NOT to delegate, dispatch prompt shape |
| [`core/protocols/bd-and-memory.md`](../../core/protocols/bd-and-memory.md) | Single source of truth for bd, memory keys, code quality, worktrees, post-deploy validation, completion checklist |
| [`core/protocols/knowledge-tiers.md`](../../core/protocols/knowledge-tiers.md) | Portable [`agent-knowledge/references/`](../../agent-knowledge/references/) vs instance `orgs/<org>/`: payload-vs-locator rule, absence claims are instance-scoped, `ACTIVE_ORG` never narrows a read, basename collisions, tombstone-don't-renumber |
| [`core/protocols/rtk-command-policy.md`](../../core/protocols/rtk-command-policy.md) | `native-tool` / `rtk-safe` / `raw-required` classification + allow/deny lists |
| [`core/protocols/graphify-first.md`](../../core/protocols/graphify-first.md) | When and how to query the repo knowledge graph |
| [`core/protocols/pr-review-loop.md`](../../core/protocols/pr-review-loop.md) | Dispatch matrix + known-bot reply protocol + iteration cap |
| [`core/protocols/parallel-dispatch.md`](../../core/protocols/parallel-dispatch.md) | Fan-out pattern for same-playbook work across N targets |
| [`core/protocols/safety-and-handoff.md`](../../core/protocols/safety-and-handoff.md) | Git / k8s / file / secret safety + the canonical handoff contract |

## Agents

| Path | Purpose |
| --- | --- |
| [`core/agents/task-planner.md`](../../core/agents/task-planner.md) | Project planning and task decomposition |
| [`core/agents/tool-researcher.md`](../../core/agents/tool-researcher.md) | Production-readiness research |
| [`core/agents/helm-engineer.md`](../../core/agents/helm-engineer.md) | Helm charts and values |
| [`core/agents/argocd-engineer.md`](../../core/agents/argocd-engineer.md) | ArgoCD and GitOps enablement |
| [`core/agents/platform-engineer.md`](../../core/agents/platform-engineer.md) | CI, alerting, observability |
| [`core/agents/pr-reviewer.md`](../../core/agents/pr-reviewer.md) | PR review and CI feedback |
| [`core/agents/general-engineer.md`](../../core/agents/general-engineer.md) | General-purpose engineering, research, validation |


## Skills

| Path | Purpose |
| --- | --- |
| [`skills/shiny-engineer/SKILL.md`](../../skills/shiny-engineer/SKILL.md) | Structured implementation workflow (Design → Implement → Review → Test → Submit, rule-of-five expansion) |
| [`skills/create-pr/SKILL.md`](../../skills/create-pr/SKILL.md) | PR creation workflow |
| [`skills/helm-upgrade/SKILL.md`](../../skills/helm-upgrade/SKILL.md) | Helm dependency upgrade workflow |
| [`skills/k8s-debug/SKILL.md`](../../skills/k8s-debug/SKILL.md) | Read-only Kubernetes debugging |
| [`skills/graphify/SKILL.md`](../../skills/graphify/SKILL.md) | Graphify build/query workflow |
| [`skills/contract-validation/SKILL.md`](../../skills/contract-validation/SKILL.md) | Contract-driven validation workflow |
| [`skills/upstream-triage/SKILL.md`](../../skills/upstream-triage/SKILL.md) | Third-party limitation triage: search, assess, draft redacted upstream issue (R3 reflex) |
| [`skills/stakeholder-comms/SKILL.md`](../../skills/stakeholder-comms/SKILL.md) | Diplomatic team-facing messages about decisions/tradeoffs (R4 reflex) |
| [`skills/stop-slop-code/SKILL.md`](../../skills/stop-slop-code/SKILL.md) | Structural code quality gate: placeholders, god functions, duplication, identity transforms |
| [`skills/systematic-debugging/SKILL.md`](../../skills/systematic-debugging/SKILL.md) | 4-phase root cause protocol: evidence, hypotheses (3), isolated test, defense-in-depth fix |
| [`skills/adopt-eval/SKILL.md`](../../skills/adopt-eval/SKILL.md) | Interactive tech adoption evaluation: 3-gate evidence engine, verdict-constrained archetypes, cross-model review |
| [`skills/ingest-reading/SKILL.md`](../../skills/ingest-reading/SKILL.md) | Ingest an external URL/file into the reading-notes corpus: fetch → distill → vet interactively → register (Karpathy LLM-wiki, separate trust tier) |
| [`skills/verify-claims/SKILL.md`](../../skills/verify-claims/SKILL.md) | Verify third-party behaviour claims against upstream source at the pinned version, one parallel worker per claim (R2 reflex at fan-out width) |
| [`skills/design/SKILL.md`](../../skills/design/SKILL.md) | Design a system, subsystem or API: requirements lock, constraint inventory, candidate shapes, multi-model judge panel that removes complexity rather than scoring it |
| [`skills/parallax-review/SKILL.md`](../../skills/parallax-review/SKILL.md) | Two-lens PR review — correctness lens plus an independent adversarial lens from a different model class, posted as two branded reviews |
| (external) | The 18-skill Grafana bundle installed via `gcx skills install --all` → `~/.agents/skills/` |

## Domain packs

| Path | Purpose |
| --- | --- |
| [`domain-packs/kubernetes-safety/README.md`](../../domain-packs/kubernetes-safety/README.md) | Read-only defaults, multi-context awareness, post-deploy validation patterns |
| [`domain-packs/helm-essentials/README.md`](../../domain-packs/helm-essentials/README.md) | Wrapper-chart pattern, hardening rules, YAML formatting gotchas, CI registration |
| [`domain-packs/observability-via-gcx/README.md`](../../domain-packs/observability-via-gcx/README.md) | gcx skill bundle routing, decision tree, RCA pattern |

## Topic learnings

| Path | Domain | Keywords | Cross-refs |
| --- | --- | --- | --- |
| [`agent-knowledge/references/learnings-helm-ci.md`](learnings-helm-ci.md) | YAML formatting, Helm patterns, dependency handling, GitHub Actions, workflow pinning | helm, chart, values, yaml, yamlfmt, CI, GitHub Actions, workflow, dependency, lint, Chart.lock, helm dependency build, required, isNull, notExists, mergeOverwrite, oci://, negative control, stacked PR, byte-identical render, umbrella double nesting | `learnings-argocd.md`, `learnings-progressive-delivery.md`, `learnings-envoy-gateway.md`, `learnings-crossplane.md`, `learnings-terraform.md`, `learnings-workload-debug.md`, `learnings-llm-runtime.md` |
| [`agent-knowledge/references/learnings-argocd.md`](learnings-argocd.md) | ArgoCD sync behavior, ignoreDifferences, sync-waves, values key naming | argocd, sync, ignoreDifferences, sync-wave, values key, CRD, Application, kubectl diff, server-side apply, SSA, managedFields, field-manager, force-conflicts, gitops-engine, argocd-cm, last-applied annotation, manifest-generate-paths, resource.customizations, sync hooks, helm get manifest, prune, Chart.lock, orphan delete | `learnings-helm-ci.md`, `learnings-progressive-delivery.md`, `learnings-operators.md`, `learnings-crossplane.md`, `learnings-terraform.md` |
| [`agent-knowledge/references/learnings-observability.md`](learnings-observability.md) | PromQL, alerting, ServiceMonitor, Grafana dashboards | prometheus, promql, alerting, grafana, dashboard, ServiceMonitor, metrics, kube-state-metrics, custom-resource-state, postgres_exporter, pg_monitor, cloud-sql-proxy, query_range, increase() extrapolation, job-label collision, vacuous check | `learnings-envoy-gateway.md`, `learnings-workload-debug.md`, `learnings-istio.md`, `learnings-gke.md`, `learnings-gvisor.md`, `learnings-llm-runtime.md`, `learnings-python-pipelines.md` |
| [`agent-knowledge/references/learnings-fleet-campaigns.md`](learnings-fleet-campaigns.md) | Running one change across many targets in waves: pilot-then-batch, per-target enablement, gap-fill audits, sequencing | fleet campaign, campaign hygiene, cluster-by-cluster, fleet-wide, fleet sweep, wave, cohort, pilot-then-batch, pilot cluster, staged enablement, phase gate, sequencing, dev then test then prod, batch, phased, staged, gap-fill, backfill, catch-up PR, remediation sweep, coverage gap, per-cluster PR, bulk change, N clusters, roll out across clusters, staged rollout, migration, enablement checklist, soak, audit, report consolidation, tag promotion, two-step tag release, versioned tag canary, sequenced cross-repo PRs, exportDenyList, log volume control, pinned targetRevision, deferred detonation, bundle release | `learnings-agent-workflow.md` |
| [`agent-knowledge/references/learnings-progressive-delivery.md`](learnings-progressive-delivery.md) | Argo Rollouts + Gateway API plugin patterns, ArgoCD ignoreDifferences, header canary, route-split, Envoy Gateway, Flagger alternatives | argo rollouts, canary, progressive, Gateway API, httpRoute, header routing, workloadRef, setHeaderRoute, managedRoutes, Envoy Gateway, route-split, jq, ignoreDifferences, Flagger, extraIgnoreDifferences, parameter override, route-split, config_dump, pinned release tag, upstream plugin defect | `learnings-argocd.md`, `learnings-helm-ci.md`, `learnings-code-review.md`, `learnings-envoy-gateway.md` |
| [`agent-knowledge/references/learnings-envoy-gateway.md`](learnings-envoy-gateway.md) | Envoy Gateway HTTPRoute migration + ext-authz validation: status-writeback lag (XDS is truth), first-match-wins vs fallback, `httpRoutes: null` vs `{}` Helm deep-merge, ext-authz label-presence classification, CDN/WAF false-negative, deployment-aware route validation | envoy gateway, EG, HTTPRoute, Gateway API, ext-authz, SecurityPolicy, XDS, config_dump, path_separated_prefix, first-match-wins, fallback, deep-merge, migration, deployment-aware | `learnings-helm-ci.md`, `learnings-observability.md`, `learnings-progressive-delivery.md`, `learnings-code-review.md`, `learnings-agentgateway.md`, `learnings-istio.md` |
| [`agent-knowledge/references/learnings-operators.md`](learnings-operators.md) | Operators, CRDs, policy-engine patterns (guard/mutation/audit), admission-controller cache gotchas | kyverno, tetragon, CRD, operator, policy, mutating, validating, reconciliation, Kyverno CEL, ValidatingPolicy, apiVersions wildcard, external-secrets, ESO, ClusterSecretStore, external-dns, cert-manager, aws-privateca-issuer, fluent-bit hot reload | `learnings-argocd.md`, `learnings-network-policy.md`, `learnings-crossplane.md`, `learnings-istio.md` |
| [`agent-knowledge/references/learnings-k8s-sa.md`](learnings-k8s-sa.md) | ServiceAccount separation, Workload Identity (GKE WI / EKS IRSA), image-pull secrets, batch SA rollout | ServiceAccount, SA, Workload Identity, imagePullSecrets, GKE, EKS, IAM, OIDC provider ARN, SignBlob, GenerateAccessToken, Workload Identity Federation, principalSet, attribute.account_id, RBAC subresources, credential_source, custom role, stale GSA email | `learnings-crossplane.md`, `learnings-workload-debug.md`, `learnings-eks.md` |
| [`agent-knowledge/references/learnings-crossplane.md`](learnings-crossplane.md) | Crossplane v2 install (core + Upbound providers + ProviderConfig) via ArgoCD, and Composition/XRD authoring for cloud IAM: Composition-v1-only, DRC provider-identity shapes (IRSA/WI), runtime-CRD sync-waves, AWS name-prefix vs path scoping, function-go-templating inline Helm injection, deny-policy/permissions-boundary gotchas, required()-guarded identities | crossplane, XRD, Composition, DeploymentRuntimeConfig, DRC, ClusterProviderConfig, provider, Upbound, IRSA, Workload Identity, sync-wave, SkipDryRunOnMissingResource, function-go-templating, permissions boundary, managed resource, EnvironmentConfig, inline template payload, shipped cluster payload | `learnings-argocd.md`, `learnings-helm-ci.md`, `learnings-k8s-sa.md`, `learnings-operators.md`, `learnings-terraform.md` |
| [`agent-knowledge/references/learnings-agent-workflow.md`](learnings-agent-workflow.md) | Sub-agent dispatch pitfalls, parallel work, knowledge capture, cross-harness, debugging, shell portability, verification method, numbered-corpus hygiene | dispatch, subagent, timeout, prompt, delegation, parallel, codex, cross-harness, bd, regression, fan-out, MCP, BSD vs GNU, sed -i, df -g, perl -i -pe, yq, empty grep, positive control, false negative, mutation testing, cmp gate, silent mis-resolution, dangling reference, duplicate entry number, amend in place, already covered, auto-export, rc=0 no-op, dolt gc, health check, machine-readable, index routing, keyword surface, one-tier index, read-to-citation ratio, zero-read tier, usage metrics era split, unsplit metrics, codex-dispatch, workspace-write, worker scratch path collision, pkill by pattern, ARG_MAX, issues.jsonl, dolt, merge-base, read-only worker, BM25 ranking, corpus port, public twin, entry numbering, citation boundary, tombstone chain | `learnings-code-review.md`, `learnings-fleet-campaigns.md`, `learnings-confluence.md`, `learnings-terraform.md`, `learnings-notion.md`, `learnings-coder.md`, `learnings-llm-runtime.md`, `learnings-python-pipelines.md` |
| [`agent-knowledge/references/learnings-confluence.md`](learnings-confluence.md) | Confluence page surgical-edit mechanics, MCP tool availability, collision-safe anchoring | confluence, atlassian, MCP, page edit, surgical edit, storage format, difflib | `learnings-code-review.md`, `learnings-agent-workflow.md`, `learnings-notion.md` |
| [`agent-knowledge/references/learnings-code-review.md`](learnings-code-review.md) | PR review patterns, bot interactions, CI feedback handling | review, PR, CodeRabbit, Cursor Bugbot, CI feedback, bot, false positive, correctness lens, adversarial lens, parallax, merge-tree, detached worktree, comment discipline, diff_hunk, blast radius, bot thread resolve | `learnings-progressive-delivery.md`, `learnings-agent-workflow.md`, `learnings-confluence.md`, `learnings-envoy-gateway.md`, `learnings-coder.md`, `learnings-llm-runtime.md` |
| [`agent-knowledge/references/learnings-network-policy.md`](learnings-network-policy.md) | Fleet NetworkPolicy strategy, self-managed Cilium (GKE + EKS), Istio-ambient coexistence, FQDN egress | Cilium, NetworkPolicy, GKE, EKS, DPv2, FQDN, toFQDNs, l7Proxy, ambient, HBONE, audit mode, fail-open, VPC-CNI custom networking, ENABLE_POD_ENI, security group per pod, legacy CNI flow evidence, sidecar bound to 0.0.0.0 | `learnings-operators.md`, `learnings-agentgateway.md`, `learnings-istio.md`, `learnings-gke.md`, `learnings-eks.md`, `learnings-gvisor.md` |
| [`agent-knowledge/references/learnings-istio.md`](learnings-istio.md) | Istio ambient mode: ztunnel/istio-cni DaemonSets, waypoint proxies, Telemetry attachment, AuthorizationPolicy semantics, mTLS metric interpretation | istio, ambient, ztunnel, istio-cni, waypoint, HBONE, mTLS, STRICT, PeerAuthentication, AuthorizationPolicy, Telemetry, targetRefs, use-waypoint, waypoint-for, reporter label, istio_requests_total, istio_tcp_connections, galley_validation_failed, pilot_total_xds_rejects, CNI chaining, conflist, dry-run policy, TPROXY, REDIRECT, main_internal, io.istio.peer_principal, FILTER_STATE, waypoint access log | `learnings-network-policy.md`, `learnings-observability.md`, `learnings-envoy-gateway.md`, `learnings-operators.md` |
| [`agent-knowledge/references/learnings-agentgateway.md`](learnings-agentgateway.md) | agentgateway CONNECT re-entry containment, credential brokering (extAuthz/backendAuth), CRD shapes that silently no-op, status fields that lie | agentgateway, CONNECT, tunnel, re-entry, egress proxy, credential broker, extAuthz, backendAuth, oauthTokenExchange, token exchange, dynamicForwardProxy, TLSRoute, xDS, ListenerConflictProtocol, ReferenceGrant, MCP, external-dns, AgentgatewayPolicy, x-goog-user-project, frontend.networkAuthorization, source.address, allowedRoutes, ListenerSet | `learnings-agent-sandbox.md`, `learnings-network-policy.md`, `learnings-envoy-gateway.md` |
| [`agent-knowledge/references/learnings-terraform.md`](learnings-terraform.md) | Terraform/OpenTofu: apply-on-merge CI topology, plan-reading discipline, module pin rider audits, PR/branch mechanics | terraform, opentofu, plan, apply on merge, plan comment truncated, module pin, rider audit, ADC, application default credentials, helm_release, kubernetes_namespace, drift, freeze, head SHA, behind branch, terraform validate, lock file, terraform test, mock_provider, terraform console, terraform_data, default_tags, local-exec, moved block, state move, TF_WORKSPACE, terragrunt, known after apply, negative control | `learnings-crossplane.md`, `learnings-argocd.md`, `learnings-helm-ci.md`, `learnings-agent-workflow.md`, `learnings-gke.md`, `learnings-coder.md`, `learnings-eks.md` |
| [`agent-knowledge/references/learnings-workload-debug.md`](learnings-workload-debug.md) | Kubernetes workload debugging where the obvious check reports the opposite of the real state: probes, native sidecars, image-level start failures, constrained scheduling, node drains | workload debug, startup probe, CrashLoopBackOff, restart count, native sidecar, initContainers, runAsNonRoot, CreateContainerConfigError, pending pod, GPU capacity, nodeSelector, autoscaler headroom, read-after-write, 404, node pool deletion, PDB, RWO drain, Multi-Attach, headless service NXDOMAIN, cached pod IP, startup budget, image streaming, API server audit log, pod churn, probe period, failureThreshold, startup grace window, node memory eviction, V8 heap OOM, client-output-buffer-limit, curl --retry, egress-IP probe | `learnings-observability.md`, `learnings-helm-ci.md`, `learnings-k8s-sa.md`, `learnings-gke.md`, `learnings-eks.md`, `learnings-gvisor.md` |
| [`agent-knowledge/references/learnings-gke.md`](learnings-gke.md) | GKE cluster-platform facts: node-pool capacity arithmetic, surge-upgrade and autoscaler mechanics, PVC expansion, VPC/subnet design, quota surfaces | GKE, node pool, machine type, allocatable, kubeReserved, memory sliding scale, measured vs advertised capacity, ephemeral-storage reservation, diskSizeGb, E2_CPUS quota, surge upgrade, maxSurge, maxUnavailable, totalMaxNodeCount, autoscaler ceiling, upgrade convergence, born stale, PVC expansion, FileSystemResizePending, VPC design, GKE-managed Services range, subnet expansion contiguous, LoadBalancer health-check ranges, healthCheckNodePort, ip-masq-agent, nonMasqueradeCIDRs, RFC6598, default_snat_status, Cloud NAT, firewall priority 1000, destination_ranges, crane, DOCKER_CONFIG, Image Streaming, secondary boot disk, cold start phases, node startup latency, BackendConfig, loadBalancerIP, PSC ServiceAttachment, connect gateway, sandbox_config, autoscaling profile, data-access audit logs | `learnings-workload-debug.md`, `learnings-terraform.md`, `learnings-observability.md`, `learnings-network-policy.md`, `learnings-agent-sandbox.md`, `learnings-eks.md`, `learnings-gvisor.md` |
| [`agent-knowledge/references/learnings-notion.md`](learnings-notion.md) | Notion MCP page-editing mechanics: markdown rendering traps, safe section deletion, annotation-only edits that silently no-op, comment anchors orphaned by structural edits | notion, notion-update-page, notion-fetch, notion-get-comments, update_content, replace_content, include_all_blocks, include_resolved, include_discussions, page_last_edited_at, inline code in bold, literal asterisks, bullet from plus, section delete, anchor, rich-text annotations, silent no-op, table rebuild, orphaned comment thread, discussion id, cached snapshot | `learnings-confluence.md`, `learnings-agent-workflow.md` |
| [`agent-knowledge/references/learnings-container-images.md`](learnings-container-images.md) | Container image build and size: BuildKit inline vs registry cache, multi-stage layer attribution, what actually shrinks an image and what only moves bytes around | docker build, Dockerfile, BuildKit, BUILDKIT_INLINE_CACHE, inline cache, mode=min, mode=max, cache-from, buildx, docker-container driver, builder stage, multi-stage, layer size, image diff, crane export, dpkg, compression, build-arg secret, RUN --mount=type=secret, crane, layer byte accounting, copy-up waste, pull-through cache, ECR, locale-archive, strace coverage, image tier chain, gzip ratio | `learnings-helm-ci.md`, `learnings-gke.md`, `learnings-gvisor.md`, `learnings-python-pipelines.md` |
| [`agent-knowledge/references/learnings-uv.md`](learnings-uv.md) | The uv Python package manager: dependency-groups, workspace members, exact vs inexact sync, and the lockfile behaviours that surprise a pip user | uv, astral uv, PEP 735, dependency-groups, uv sync, uv run, uv lock, uv pip check, uv pip install, workspace member, --package, --group, --inexact, exact sync, default-groups, worktree .venv shadowing, pytest -c, workspace member list from lockfile | `learnings-container-images.md`, `learnings-python-pipelines.md` |
| [`agent-knowledge/references/learnings-juicefs.md`](learnings-juicefs.md) | JuiceFS CE on Kubernetes via the CSI driver: mount-pod lifecycle, block-cache sizing and the free-space thresholds that silently evict | juicefs, JuiceFS CE, juicefs-csi-driver, mount pod, block cache, cache-dir, cache-size, free-space-ratio, jfsCache, cleanupFull, metadata engine, metadata URL hash, mountPropagation, Redis keyspace growth, trash-days, directory quota, Python SDK uid, PV mountOptions order, metadata migration quiescence | `learnings-workload-debug.md`, `learnings-gke.md` |
| [`agent-knowledge/references/learnings-web-ui.md`](learnings-web-ui.md) | Self-contained no-build HTML UIs: single-file pages, CSS grid vs multicol for tiling, drag-and-resize without a framework, and render-skip for live-refreshing panels | self-contained HTML page, no-build dashboard, single-file HTML, CSS multicol, CSS grid, grid-auto-flow dense, addressable tile, drag-arrangeable panel, pointer events, localStorage layout, render skip, sips crop offset, auto-refreshing dashboard, shell collector contract | `learnings-observability.md` |
| [`agent-knowledge/references/learnings-coder.md`](learnings-coder.md) | Coder devbox platform behaviour at a pinned version, and what a freshly provisioned box gives a remote agent worker | coder, devbox, workspace, autostop, app status keepalive, user secrets, cloud-init, runcmd, remote agent worker, template push, path-pattern guard | `learnings-agent-workflow.md`, `learnings-terraform.md`, `learnings-code-review.md` |
| [`agent-knowledge/references/learnings-eks.md`](learnings-eks.md) | EKS managed node groups and their EKS-owned ASGs, the AL2023/`nodeadm` bootstrap, ALB/NLB behaviour, ECR cross-account pulls | EKS, managed node group, ASG, AZRebalance, PodDisruptionBudget, allocatable, AL2023, nodeadm, containerd config.toml, launch template, ALB provisioning, NLB IP targets, ECR, cross-account pull, self-hosted runner, access_config | `learnings-gke.md`, `learnings-gvisor.md`, `learnings-terraform.md`, `learnings-network-policy.md`, `learnings-workload-debug.md`, `learnings-k8s-sa.md` |
| [`agent-knowledge/references/learnings-gvisor.md`](learnings-gvisor.md) | gVisor/`runsc` sandbox behaviour: sentry memory model, mount annotations, containerd shim config, OOM attribution, release packaging | gvisor, runsc, sentry, memfd, dev.gvisor.spec.mount, pod_annotations, runsc.toml, systemd-cgroup, containerd shim, OOM victim, unshare, RuntimeClass, GKE Sandbox | `learnings-agent-sandbox.md`, `learnings-eks.md`, `learnings-gke.md`, `learnings-network-policy.md`, `learnings-workload-debug.md`, `learnings-observability.md`, `learnings-container-images.md` |
| [`agent-knowledge/references/learnings-llm-runtime.md`](learnings-llm-runtime.md) | LLM provider SDKs and agent runtimes: key plumbing, fallback chains, model identity, content-policy refusals, provider quota | litellm, SecretStr, API key round-trip, fallback chain, model id, capability flags, content block, red-team refusal, provider organization quota, poller job status | `learnings-agent-workflow.md`, `learnings-code-review.md`, `learnings-agent-sandbox.md`, `learnings-observability.md`, `learnings-helm-ci.md` |
| [`agent-knowledge/references/learnings-python-pipelines.md`](learnings-python-pipelines.md) | Python batch and data pipelines: process pools, object stores, huge payloads, Redis client behaviour (Postgres moved to `learnings-postgres.md`) | process pool, GIL, object store, connection pool, Content-Encoding gzip, json.loads memory, ast.parse MemoryError, drop-set analysis, read replica, statement timeout, content-digest dedupe, asyncpg, redis multiplexing, pg_has_role, ORM onupdate | `learnings-uv.md`, `learnings-validation-framework.md`, `learnings-observability.md`, `learnings-container-images.md`, `learnings-agent-workflow.md` |
| [`agent-knowledge/references/learnings-postgres.md`](learnings-postgres.md) | PostgreSQL server behaviour (role privileges, row and advisory locks, DDL concurrency, read replicas), the Python drivers and ORM in front of it (asyncpg, psycopg2, SQLAlchemy), Alembic migrations and how migrators are serialized, sized and rolled out alongside older images, and how to test all of it non-vacuously without Docker. Load on ANY Postgres, Alembic or migrator change. | postgres, PostgreSQL, Alembic, migration, migrator, read replica, max_standby_streaming_delay, hot_standby_feedback, SQLSTATE 40001 conflict with recovery, statement_timeout, LIKE prefix non-C collation, CROSS JOIN LATERAL newest-child, DISTINCT ON, json vs jsonb, pg_has_role vs GRANT, select_best_admin, CREATEROLE implicit membership, no possible grantors, asyncpg, asyncpg lock_timeout, SQLAlchemy DBAPIError, SSLContext mandatory TLS, psycopg2, vacuous fixture, onupdate timestamp, FOR NO KEY UPDATE SKIP LOCKED, FOR KEY SHARE, row-lock mode, pytest without docker, initdb, scram-sha-256, unix socket path limit, PYTHONPATH shadows editable, Alembic transaction_per_migration external transaction, advisory lock, pg_advisory_lock snapshot CIC deadlock, pg_try_advisory_lock poll, CREATE INDEX CONCURRENTLY INVALID index, lock_timeout never prevents deadlock, deadlock_timeout, tuple concurrently updated, REVOKE ALL TABLES vs ALTER, role bootstrap, migrator concurrency test gate, pg_authid SHARE lock, pg_blocking_pids, ALTER ROLE PASSWORD log leak, log_min_error_statement, encrypt_password, traceback keeps connection open, Postgres without Docker, Homebrew postgresql, ruff F811 fixtures, migrator Job activeDeadlineSeconds, backoffLimit, connection budget, pool_size max_overflow, Postgres connection ceiling, Alembic Can't locate revision, rollback image, mixed base head rollout, expand contract, break-glass release | `learnings-python-pipelines.md`, `learnings-argocd.md` |
| [`agent-knowledge/references/learnings-rabbitmq.md`](learnings-rabbitmq.md) | Broker-side RabbitMQ behaviour: consumer ordering right after a rollout (#1), quorum-queue memory at rest and simultaneous recovery on restart (#2), vhost deletion and inventory (#3), every replica competing for real jobs (#4), subscription coverage after a broker roll (#5), channel budget per consumer process (#6), checks before deleting a quorum queue (#7). | rabbitmq, RabbitMQ, quorum queue, QQ recovery, OOM loop, round-robin, new consumers appended last, competing consumers, consumer count, vhost delete, delete_vhost, list_vhosts, metrics overcount vhosts, mandatory publish dropped, single-active-consumer, parallel run consumes real jobs, partial resubscription after reconnect, channels per consumer process, quorum queue if-unused not_implemented | `learnings-workload-debug.md` |
| [`agent-knowledge/references/learnings-rate-limiting.md`](learnings-rate-limiting.md) | The global rate-limit stack end to end: envoyproxy/ratelimit config loading and its three fail-open defaults, the Helm float that poisons a shared config file, descriptor and key-TTL semantics and how to bound an attacker-keyed key space, timeout and pool axes, health endpoints, Kubernetes wiring, a least-privilege store ACL, metrics that are invisible until they fire, a pod-free live-test recipe, and the stall-versus-error distinction that decides whether fail-open engages. Plus the Valkey/Sentinel counter store it depends on: valkey-helm 1.0.0's known gaps, the values that roll every pod, the restart-guard deadlock, the stale-master window, and why `appendfsync everysec` does not bound failover loss. | envoyproxy/ratelimit, ratelimit service, global rate limit, rate limiting, throttle, token bucket, fixed window, epoch-aligned window, requests_per_unit, descriptors, hitsAddend, EXPIRATION_JITTER_MAX_SECONDS, key TTL, cache_key, REDIS_TIMEOUT, REDIS_IO_TIMEOUT, REDIS_POOL_ON_EMPTY_BEHAVIOR, RUNTIME_WATCH_ROOT, RUNTIME_IGNOREDOTFILES, USE_STATSD, REDIS_SOCKET_TYPE, /rlconfig, rlconfig debug port 6070, ratelimit_service_config_load_success, HEALTHY_WITH_AT_LEAST_ONE_CONFIG_LOADED, shadow_mode, rate_based_ban has no equivalent, ban key, fail open, stalled RLS, post-header stall, no complete RPC deadline, ACL allowlist incrby expire ping, radix plain AUTH, Valkey, valkey-helm 1.0.0, Sentinel, sentinel masterSet, restartFailoverWaitSeconds, down-after-milliseconds, master-restart-guard, preStopFailover, OrderedReady deadlock, bimodal write outage, stale master window, READONLY on replica, Sentinel auth-pass rotation, appendfsync everysec, min-replicas-to-write, AOF versus replication durability, aclUsers rolls statefulset, redis_exporter scrape endpoint leaks password, REDIS_EXPORTER_DISABLE_SCRAPE_ENDPOINT, redis_instance_info absent on outage, lazily created counters, noeviction fills, RLS call failure signals, should_rate_limit_error ratio, Anthropic per-key spend, MONTH 30-day window, shadow_mode, rule-order shadowing, callout deadline 10s, redirect charged to remote rate limit, webhook rate parity, throttle host selection vs descriptor budget, VPN source rotation, admission ceiling per source for load tests | `learnings-agentgateway.md`, `learnings-workload-debug.md`, `learnings-observability.md`, `learnings-k8s-sa.md`, `learnings-helm-ci.md`, `learnings-edge-waf.md` |
| [`agent-knowledge/references/learnings-edge-waf.md`](learnings-edge-waf.md) | PORTABLE behaviour of a Go ext_proc WAF on Coraza v3.8.1 and OWASP CRS LTS 4.25.2 (rule load order, scoring, argument limits, DetectionOnly signals, body cutoffs, silent ruleset truncation) and the method for load-testing one (Vegeta 12.13, go-ftw 2.8.0, pooled latency, artifact checks). | edge WAF, WAF, Coraza, coraza-coreruleset, OWASP CRS, CRS 4.25.2, paranoia level, PL1, anomaly scoring, 949110, SecArgumentsLimit, DetectionOnly, IsDetectionOnlyInterrupted, SecLang line truncation, body inspection cutoff, maxInspectedBodyBytes, large-body routes, ext_proc WAF server, go-ftw, Vegeta, pooled p99, load kit, mergeable histogram, fsnotify kqueue, synctest | `learnings-agentgateway.md`, `learnings-rate-limiting.md`, `learnings-validation-framework.md` |
| [`agent-knowledge/references/learnings-merge-queue.md`](learnings-merge-queue.md) | PORTABLE GitHub merge-queue and PR-bot behaviour: auto-merge and dequeue semantics, queue-removal reasons and actors, App-token permission caps, GraphQL filter semantics, peter-evans/create-pull-request outputs, Bulldozer, Kodiak and Greptile approval as merge gates. | merge queue, native merge queue, merge_group, RemovedFromMergeQueueEvent, dequeue reason, dequeuePullRequest, enablePullRequestAutoMerge, auto-merge, bot PR, create-pull-request, pull-request-operation, hold label, rearm sweep, Bulldozer, Kodiak, Greptile auto-approve, create-github-app-token permission cap, permission-merge-queues, GraphQL labels filter OR, headRefName across forks | `learnings-helm-ci.md`, `learnings-code-review.md` |
| [`agent-knowledge/references/learnings-knowledge-systems.md`](learnings-knowledge-systems.md) | Designing and measuring an agent-facing knowledge layer: the write path (capture gates, provenance, corroboration), the durable tier, the read path (ranking, tokenisation, honest result sets, read telemetry) and the gates between. Third-party designs cited `file:line`. | weak-match verdict, coverage floor, silent corpus drop, skipped-not-dropped, BM25 tuning, camelCase split recall trade, stopwords by document shape, section order beats ranking, ranked list subclass, capture gate, distill vs consolidate, rejection memory, conflict as a state, provenance merge takes the weakest, content-addressed raw source, read telemetry, record the miss, never prune on reads, derived-index equality, unwaivable paths, secret-gate false-positive rate, no network in the read path, doctor vs drift-check, prompt text is testable, output order and budget tests, CLI surface fixture, env fall-through, test isolation fixtures, mutation fixture must flip not tie, split the hot file, partition not two globs, skipped report blind to glob, multi-line entry drop, fold is a recall precision trade, three tokenizers drift, empty alternation, query replay dead weight, metric log replay inflation, position stamp, index tier boundary, chunk never truncate, question beats answer, no confidence signal, self-contamination, transcript corpus economics, head-card recall ceiling, token-compatible candidate generation, third-party memory system rejected, store events derive confidence, polarity not cosine, decay evidence prune harm, evidence gate weaker than doc, incremental watermark, freshness is batch, concurrent writers duplicate memories, cluster by claim, supersedes clause in memory body, annotate superseded entry in place, search-first startup recall, also matching list, index.md startup cost | `learnings-agent-workflow.md`, `learnings-validation-framework.md`, `learnings-code-review.md`, `consolidation-workflow.md` |
| [`agent-knowledge/references/learnings-harness-portability.md`](learnings-harness-portability.md) | Making an agent harness survive a change of employer or audience, and publishing a sanitized public twin of a private tree. Two recurring shapes: a value true of ONE estate hiding inside something billed as reusable, and a port that succeeds structurally while failing silently on the target's real data. | three-way merge not copy, twin-ahead is configurability, mtime tell, ported parser silent empty, assert non-empty on target data, script-string path gate, markdown-link CI gap, commit message re-exposes scrubbed diff, corpus anonymization, prose-provenance vs literal artifact, descriptor collision, denylist sweep case-sensitive, added lines only, org literal in a portable config, tier keyed on a cluster name, estate footprint, config clobbers environment, precedence snapshot, sh filename python shebang, differential fixture harness, README show don't assert, fixture env pop every var, nondeterministic output old-vs-old control, planted control corpus | `learnings-agent-workflow.md`, `learnings-knowledge-systems.md`, `learnings-code-review.md`, `learnings-helm-ci.md` |

## Instance tier — `agent-knowledge/orgs/<org>/`

The harness ships this table **empty by design**: instance knowledge is yours, not the project's.
Add one row per file the moment you seed an org (see [`../orgs/README.md`](../orgs/README.md)).
A file with no row here is findable only by `knowledge-search.sh` — an agent consulting the index
to decide what to open will never learn it exists.

Org files drop the `learnings-` prefix so no citation is ambiguous, and they number **independently
from 1** — cite as `orgs/<org>/<file>.md#N`. See
[`../../core/protocols/knowledge-tiers.md`](../../core/protocols/knowledge-tiers.md) for the
payload-vs-locator rule that decides which tier an entry belongs to.

> `ACTIVE_ORG` names the org for WRITES and prompts. It never narrows a READ: `knowledge-search.sh`
> searches every org directory unconditionally, including previous employers'.

**Keywords here are deliberately NOT the portable twin's keywords.** Copying them across is what
creates the misrouting this table exists to prevent — two rows competing for the same query, and the
larger keyword surface wins. Mine these from the file's own contents: the proper nouns that appear
nowhere in `references/` because they are true of exactly one estate.

| File | Keywords | Entries | Portable counterpart |
| --- | --- | --- | --- |
| `orgs/<org>/clusters.md` | *(example shape — delete this row when you add your own)* prod-01, staging-01, dev-01, `<region>`, `<account-id>`, `<gitops-controller>`, `<namespace names>`, `<ticket prefix>`, `<team names>` | n/a — prose registry | `learnings-gke.md`, `learnings-workload-debug.md` |


## Documentation folder convention

Domain documentation lives outside this repo, under the tree `$HARNESS_DOCS` points at
(set in `env.sh`). Always refer to it by the variable rather than an absolute path — a
hard-coded employer path is the single most common piece of instance leakage in a harness,
and it silently sends agents to the previous job's tree after a move.

Within `$HARNESS_DOCS/<topic>/`, use these standard subfolder names:

| Folder | Contents |
| --- | --- |
| playbooks | Step-by-step operational procedures |
| research | Investigation reports, feasibility studies |
| reports | Point-in-time audit/validation outputs (dated) |
| tests | Test plans and test result reports |
| tools | Scripts and utilities |
| design | Architecture proposals, experiment specs |
| summaries | Frozen project writeups (historical) |

## Tools

| Path | Purpose |
| --- | --- |
| [`tools/README.md`](../../tools/README.md) | External tool overview + install order |
| [`tools/bd/README.md`](../../tools/bd/README.md) | bd install and workflow (<https://github.com/steveyegge/beads>) |
| [`tools/graphify/README.md`](../../tools/graphify/README.md) | Graphify install and graph-first usage (<https://github.com/safishamsi/graphify>) |
| [`tools/rtk/README.md`](../../tools/rtk/README.md) | rtk install and command policy (<https://github.com/rtk-ai/rtk>) |
| [`tools/gcx/README.md`](../../tools/gcx/README.md) | Grafana CLI + `gcx skills install` bundle (<https://github.com/grafana/gcx>) |

## Hooks and runtime UX

| Path | Purpose |
| --- | --- |
| [`core/hooks/README.md`](../../core/hooks/README.md) | Hook catalog and design rules |
| [`core/hooks/generic/pre-task-check.sh`](../../core/hooks/generic/pre-task-check.sh) | Portable session-start hook |
| [`core/hooks/generic/post-task-memory.sh`](../../core/hooks/generic/post-task-memory.sh) | Portable `bd remember` helper with sanitization guard |
| [`core/hooks/generic/rtk-wrapper.sh`](../../core/hooks/generic/rtk-wrapper.sh) | Portable rtk command wrapper |
| [`core/hooks/generic/learning-gate.py`](../../core/hooks/generic/learning-gate.py) | Learning-capture gate (sub-agent hard gate + main-session soft nudge); records usage telemetry (reads + citations) |
| [`core/hooks/generic/kube-write-guard.py`](../../core/hooks/generic/kube-write-guard.py) | PreToolUse guard: a `kubectl`/`helm` write is allowed only when every context flag names an entry in `KUBE_WRITE_ALLOWED_CONTEXTS` and no flag redirects the cluster; other recognised writes are denied |
| [`core/hooks/factory-droid/rtk-autoprefix.py`](../../core/hooks/factory-droid/rtk-autoprefix.py) | PreToolUse hook preserving `sudo`/`env=`/`time` prefixes |
| [`core/hooks/factory-droid/pre-compact-bd-sync.py`](../../core/hooks/factory-droid/pre-compact-bd-sync.py) | PreCompact transcript parser → session checkpoint file + per-task comments |
| [`core/hooks/factory-droid/post-compact-prime-reminder.sh`](../../core/hooks/factory-droid/post-compact-prime-reminder.sh) | SessionStart `bd prime` + pre-compact checkpoint read-back |
| [`core/hooks/factory-droid/ctx-threshold-warn.py`](../../core/hooks/factory-droid/ctx-threshold-warn.py) | UserPromptSubmit hook nudging `/compact` past threshold |
| [`core/statusline/statusline.sh`](../../core/statusline/statusline.sh) | Minimal statusline with repo / branch / Graphify / bd indicators |
| [`core/statusline/statusline-context.py`](../../core/statusline/statusline-context.py) | Generic JSONL transcript parser used by statusline + threshold hook |

## Installation and adapters

| Path | Purpose |
| --- | --- |
| [`installation/prerequisites.md`](../../installation/prerequisites.md) | Required + optional tools with upstream links |
| [`installation/hook-installation.md`](../../installation/hook-installation.md) | Recommended hook points table |
| [`installation/new-org-setup.md`](../../installation/new-org-setup.md) | Agent runbook for re-pointing the harness at a new employer/client: what to ask, the single switch, seeding the org tier, credential hygiene, placement checks, silent failures |
| [`installation/command-denylist.md`](../../installation/command-denylist.md) | Runtime command denylist seed |
| [`adapters/README.md`](../../adapters/README.md) | Shared adoption flow + where-each-runtime-looks matrix |
| [`adapters/aider/README.md`](../../adapters/aider/README.md) | Aider adapter |
| [`adapters/claude-code/README.md`](../../adapters/claude-code/README.md) | Claude Code adapter |
| [`adapters/codex-cli/README.md`](../../adapters/codex-cli/README.md) | Codex CLI adapter |
| [`adapters/factory-droid/README.md`](../../adapters/factory-droid/README.md) | Factory Droid adapter |
| [`adapters/goose/README.md`](../../adapters/goose/README.md) | Goose adapter |
| [`adapters/opencode/README.md`](../../adapters/opencode/README.md) | OpenCode adapter |

## Templates and examples

| Path | Purpose |
| --- | --- |
| [`templates/README.md`](../../templates/README.md) | Template catalog |
| [`templates/AGENTS.template.md`](../../templates/AGENTS.template.md) | Drop-in `AGENTS.md` for your infra repo |
| [`templates/dispatch-prompt.template.md`](../../templates/dispatch-prompt.template.md) | Canonical dispatch prompt shape |
| [`templates/handoff-report.template.md`](../../templates/handoff-report.template.md) | Sub-agent handoff contract |
| [`templates/validation-contract.template.md`](../../templates/validation-contract.template.md) | Pass/fail assertion contract |
| [`templates/validation-report.template.json`](../../templates/validation-report.template.json) | Machine-readable validation report |
| [`templates/redaction-denylist.template.txt`](../../templates/redaction-denylist.template.txt) | Local denylist seed |
| [`templates/commands/consolidate.md`](../../templates/commands/consolidate.md) | Knowledge consolidation command template |
| [`templates/agents-core.template.md`](../../templates/agents-core.template.md) | Shared agent core: runtime-neutral identity, memory, search, capture (deploy to `~/.agent-knowledge/references/`) |
| [`templates/codex-overlay.template.md`](../../templates/codex-overlay.template.md) | Codex CLI overlay: sandbox, manual rtk, `codex exec` fan-out, hooks.json wiring |
| [`templates/factory-droid-overlay.template.md`](../../templates/factory-droid-overlay.template.md) | Factory Droid overlay: delegation routing, multi-chain orchestration, PR review dispatch, failure retrospective |
| [`examples/README.md`](../../examples/README.md) | Worked example catalog |
| [`examples/helm-chart-upgrade.md`](../../examples/helm-chart-upgrade.md) | End-to-end Helm chart upgrade flow exercising 6 sub-agents |
| [`examples/alert-investigation.md`](../../examples/alert-investigation.md) | Alert RCA via the gcx bundled skills |

## Sanitization

| Path | Purpose |
| --- | --- |
| [`sanitization/prepublish-checklist.md`](../../sanitization/prepublish-checklist.md) | Pre-publish gate: trufflehog + gitleaks + local denylist + format check |
| [`sanitization/check-index.py`](../../sanitization/check-index.py) | Verifies every path referenced in this index.md exists |
| [`sanitization/check-format.py`](../../sanitization/check-format.py) | Verifies no trailing whitespace / missing trailing newline across the repo |
