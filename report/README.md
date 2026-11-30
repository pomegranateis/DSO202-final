# Report material: CBMP Bank on the dso202 cluster

**Documents to submit:** [`DSO202-Project-Proposal-CBMP-Bank.docx`](DSO202-Project-Proposal-CBMP-Bank.docx) (proposal, 9 pages)
and [`DSO202-Final-Report-CBMP-Bank.docx`](DSO202-Final-Report-CBMP-Bank.docx) (final report, 25 pages). Fill in the
yellow-highlighted placeholders (group number, member names and student numbers, sprint weeks) before submitting.

Screenshots and command output captured on 30 Nov 2026 from the running deployment (Linux x86_64 host,
kind cluster `dso202`, Argo CD syncing from `github.com/pomegranateis/DSO202-final`). Every evidence file
starts with the command that produced it and the capture time.

## Screenshots, by assessment criterion

**B. Configuration requirements & implementation: GitOps (b) and Helm (a)**

| File | Shows |
|---|---|
| `screenshots/01-argocd-applications-all-healthy.jpg` | All 10 Argo CD applications Synced and Healthy; sources are Git and pinned chart versions |
| `screenshots/02-argocd-cbmp-bank-synced-healthy.jpg` | The bank app: Synced to `main`, auto-sync on, 79 resources in sync, gateway "Healthy 6 pods" under load |
| `screenshots/03-argocd-history-automated-sync-from-git.jpg` | Deploy history: each Git commit rolled out by the automated sync policy, 36–46 s per deploy |

**Monitoring dashboard interface (5 marks) and dashboards requirement (e)**

| File | Shows |
|---|---|
| `screenshots/20-grafana-business-overview.jpg` | Transfers, value moved, ledger value, fraud holds, failures, gateway availability; transfers per minute and saga latency |
| `screenshots/21-grafana-business-risk-cards-payments.jpg` | Fraud decisions, card authorisations, bill payments, loans, sign-ins, notifications |
| `screenshots/22-grafana-services-gateway-red.jpg` | Gateway rate, errors, duration; three traffic phases; busiest and slowest routes |
| `screenshots/23-grafana-services-grpc-red.jpg` | gRPC requests, server-error ratio and p95 latency for all 14 domain services |
| `screenshots/25-grafana-infrastructure-cluster-nodes.jpg` | 3 nodes ready, 66 pods, 0 pending, 0 restarts, 0 alerts; CPU and memory per node |
| `screenshots/26-grafana-infrastructure-postgres-storage.jpg` | Postgres commits per database (14 DBs), database sizes, PVCs |
| `screenshots/30-grafana-autoscaling-hpa-replicas.jpg` | HPA replicas 2 → 6 (gateway) and 2 → 4 (auth) in two load tests; min/current/max table |
| `screenshots/31-grafana-autoscaling-per-pod-load-keepalive-vs-not.jpg` | Per-pod custom metric: run 1 (keep-alive) uneven 45/15/0 req/s, run 2 even ~10 req/s on all 6 pods |

**Observability stack (c): Prometheus, OpenTelemetry, Loki**

| File | Shows |
|---|---|
| `screenshots/27-grafana-logs-loki.jpg` | Loki: log volume per service, warnings/errors, JSON log lines with `trace_id` / `request_id` |
| `screenshots/28-grafana-service-map-and-traces.jpg` | Tempo service map (from OTel spans) and the slowest-trace table |
| `screenshots/29-tempo-trace-transfer-critical-path.jpg` | One transfer: 5 services, 39 spans, 2.46 s; critical path = `AccountService/PlaceHold` (row-lock contention in the race test) |
| `screenshots/29b-tempo-trace-waterfall-gateway-grpc-sql.jpg` | Span waterfall gateway → transfer-service → account-service → SQL |
| `screenshots/32-prometheus-targets-21-of-21-up.jpg` | The bank ServiceMonitor: 21/21 targets up |
| `screenshots/33-prometheus-cbmp-alert-rules.jpg` | The 10 CBMP alert rules loaded, all inactive |

**The application itself**

| File | Shows |
|---|---|
| `screenshots/10-portal-sign-in.jpg` | Portal served from Kubernetes |
| `screenshots/11-portal-customer-overview.jpg` | Customer view: balance, card purchase, bill payment, transfers |
| `screenshots/12-portal-auditor-ledger-balanced-chain-intact.jpg` | Auditor: trial balance balanced (debits = credits), audit hash chain intact (294 records) |
| `screenshots/13-mailpit-notifications.jpg` | 175 notification emails delivered through the outbox |

## Evidence (terminal output)

| File | What it proves |
|---|---|
| `evidence/01-host-platform.txt` | Linux x86_64 host, Docker, kind, kubectl, Helm versions |
| `evidence/02-kind-cluster-nodes.txt`, `03-kind-create-cluster.txt` | The dso202 cluster from Practical 1: control-plane, worker-node-1, worker-node-2 |
| `evidence/04-kindest-node-multiarch.txt` | The pinned kindest/node image is multi-arch (amd64 + arm64) |
| `evidence/05-binaries-amd64-arm64.txt` | Services cross-compiled for both architectures; the original file was a macOS arm64 binary |
| `evidence/06-dockerhub-multiarch-images.txt` | All 16 images on Docker Hub for linux/amd64 and linux/arm64 |
| `evidence/07-argocd-applications.txt`, `18-argocd-final-state.txt` | Applications, sync waves, revisions; final cluster state |
| `evidence/08-migration-hook-jobs.txt` | 14 migration Jobs ran as Argo CD Sync hooks (wave 1) |
| `evidence/09-cbmp-bank-workloads.txt` | Deployments, StatefulSets, Services, Ingresses, PDBs, HPAs, CronJob, quota |
| `evidence/10-smoke-test-kubernetes.txt` | 30/30 end-to-end checks through the Traefik ingress |
| `evidence/11-hpa-scaling-under-load.txt` | Load test 1 (keep-alive): HPA every 15 s |
| `evidence/12-race-test-kubernetes.txt` | 10 concurrent transfers: exactly 3 succeed, no overspend; 5 more 30/30 smoke runs |
| `evidence/13-hpa-scaling-even-load.txt` | Load test 2 (new connection per request): HPA and per-pod req/s every 20 s |
| `evidence/14-gitops-self-heal.txt` | Manual scale-to-0 and Service delete reverted by Argo CD |
| `evidence/15-ha-pod-failure-under-traffic.txt` | 5 money-path pods force-killed under traffic: 3000/3000 HTTP 200, smoke test 30/30 |
| `evidence/16-custom-metrics-api.txt`, `17-hpa-describe.txt` | The custom metrics API serving per-pod values to the HPAs |
| `evidence/19-gitops-commit-history.txt` | Every change made through Git |
| `evidence/20-helm-lint-and-render.txt` | Chart lints clean; what it renders |
| `evidence/mac-artifacts/` | The stray macOS arm64 `card-service` binary removed from the repo (not needed; delete if you like) |

## Problems found while deploying (material for the report's discussion)

1. **Mac-built artefacts.** A 41 MB macOS arm64 binary was committed; it cannot run on Linux and made Argo CD's
   clone time out. Fixed by removing it and building multi-arch images without emulation.
2. **Portal image never built.** `web/Dockerfile` copied a `public/` folder that does not exist.
3. **Slow registries.** `registry.k8s.io`, `ghcr.io` and `proxy.golang.org` downloaded at a few KB/s, and the
   kubelet pulls one image at a time per node, so one slow image blocked the others. Images were pulled once
   on the host in parallel and side-loaded with `kind load`.
4. **Argo CD health semantics.** Ingresses stayed "Progressing" because Traefik on a NodePort publishes no
   address (fixed: `ingressendpoint.ip`); HPAs in wave 0 were "Degraded" before their Deployments existed
   (fixed: wave 3).
5. **Custom metric missing at idle.** Labelled Prometheus counters appear only after the first request; the
   adapter now reports 0 for idle gateway pods.
6. **Connection-level load balancing.** With keep-alive, pods added by the HPA got no traffic (45/15/0/0/0/0
   req/s); with a new connection per request load spread evenly (~10 req/s each). Services balance
   connections, not requests.
7. **Grafana memory.** At a 384 Mi limit Grafana's garbage collector burned ~4 CPU cores and queries took
   100 s; raised to 1 Gi (steady state ~530 Mi).
8. **Tempo out of memory.** After the load tests Tempo was OOM-killed (512 Mi) while replaying its WAL;
   raised to 1 Gi, and the OTel collector now drops Kubernetes probe spans (most of the trace volume).
9. **Quota headroom.** Under load the namespace used 82 % of a 3 Gi request quota, leaving no room for the
   migration Jobs of the next sync; raised to 4 Gi with a quota alert at 90 %.
