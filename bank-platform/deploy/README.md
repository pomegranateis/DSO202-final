# CBMP Bank on Kubernetes: Helm, GitOps and observability

This folder deploys the 16-service CBMP Bank to the **dso202** kind cluster from Practical 1, managed by
**Argo CD** from this Git repository, with Prometheus, Grafana, Loki, Tempo and OpenTelemetry for
observability, and autoscaling on custom metrics.

```
                         git push ──▶ GitHub Actions (test → multi-arch images → Docker Hub → bump tag)
                                                        │ commit: values.yaml imageTag
                                                        ▼
 browser ─▶ Traefik ingress ─▶ web-portal ─▶ api-gateway ─gRPC─▶ 14 domain services ─▶ PostgreSQL (14 DBs)
   *.localtest.me (NodePort 30080)                         │            │                etcd, Mailpit
                                                           │            └─ OTLP spans ─▶ OTel Collector ─▶ Tempo
                                                           └─ /metrics ─▶ Prometheus ─▶ prometheus-adapter ─▶ HPAs
                      Alloy ─ pod logs ─▶ Loki          Grafana: dashboards over Prometheus + Loki + Tempo
                                   Argo CD (app of apps) keeps all of the above equal to Git
```

## Where each requirement is met

| Requirement | Implementation | Files |
|---|---|---|
| **a. Helm charts** | One chart `cbmp-bank` renders all 16 services from a values list (no duplicated YAML): Deployments, Services, per-service DB Secrets, Postgres StatefulSet, etcd, Mailpit, Ingress, HPAs, PDBs, migration Jobs, CronJob, ServiceMonitor, alert rules, dashboards, quota | `helm/cbmp-bank/` |
| **b. GitOps with Argo CD** | App of apps: `dso202-root` creates one Application per component from `argocd/apps/`. Automated sync, prune and self-heal, sync waves for ordering, migration Jobs as Sync hooks. CI commits the image tag; Argo CD deploys it | `argocd/`, `../../.github/workflows/ci.yml` |
| **c. Monitoring & observability** | kube-prometheus-stack (Prometheus, Alertmanager, Grafana, node-exporter, kube-state-metrics), **OpenTelemetry** Collector → **Tempo** for traces, **Loki** + Alloy for logs, metrics-server | `platform/*-values.yaml` |
| **d. Autoscaling on custom metrics** | prometheus-adapter publishes `bank_gateway_requests_per_second` and `grpc_server_requests_per_second`; HPAs on api-gateway, auth, account, ledger and transfer services scale on them (plus CPU) | `platform/prometheus-adapter-values.yaml`, `helm/cbmp-bank/values.yaml` |
| **e. Dashboards** | Five Grafana dashboards in folder *CBMP Bank*: Business overview, Services (RED), Autoscaling & capacity, Infrastructure, Logs & traces, plus the stock Kubernetes dashboards | `helm/cbmp-bank/dashboards/`, `../scripts/gen-dashboards.py` |

## Adapting the design document to Linux

`design.docx` was written for an Apple Silicon (arm64) Mac with Docker Desktop. On the Linux x86_64 machine:

| Design doc (macOS M1) | What this deployment does instead |
|---|---|
| Build arm64 images | Build **multi-arch** images (linux/amd64 + linux/arm64) so the same tags run on Linux PCs and M1 Macs. Go cross-compiles per `TARGETARCH` and the portal builds on `BUILDPLATFORM`, so nothing is emulated (`scripts/push-images.sh`, Dockerfiles). |
| Give Docker Desktop 8–12 GB in its settings | Not needed: on Linux, kind nodes are containers on the host's own Docker engine and see all host memory. Keep about 6 GB free. |
| NodePorts unreachable from the Mac | kind maps host ports 80, 443 and 30080 to Traefik's NodePorts (`kind/dso202-cluster.yaml`), so `http://bank.localtest.me` works. This works the same on macOS. |
| ingress-nginx (common in guides) | **Traefik**: ingress-nginx was retired by Kubernetes SIG Network in March 2026. |
| kindest/node image | The pinned `kindest/node:v1.36.1` digest is a multi-arch manifest (amd64 + arm64); used unchanged. |
| RabbitMQ for notifications/audit/fraud events | **Not added.** The finished app already decouples these with a *transactional outbox* (events are written in the same DB transaction as the business change and delivered with retries). It gives the same guarantee the design asks for (a downstream outage never blocks or rolls back a payment) without another stateful service. Fraud scoring is deliberately synchronous and fails closed. |

## Bootstrap from scratch (about 20 minutes, mostly image pulls)

Prerequisites: Docker, `kind` ≥ 0.31, `kubectl`, `helm` ≥ 3.14. Linux and macOS commands are the same.

```bash
cd bank-platform

# 1. Cluster (Practical 1 Listing 1 + ingress ports)
kind create cluster --config deploy/kind/dso202-cluster.yaml

# 2. Argo CD: the only Helm install done by hand
helm repo add argo https://argoproj.github.io/argo-helm
helm upgrade --install argocd argo/argo-cd --version 10.20.0 -n argocd --create-namespace \
  -f deploy/argocd/bootstrap/argocd-values.yaml --wait

# 3. Hand the cluster to Git
kubectl apply -f deploy/argocd/bootstrap/root-app.yaml
kubectl -n argocd get applications -w      # all Synced / Healthy when done
```

Argo CD then installs, in sync-wave order: the `dso202` project → metrics-server and kube-prometheus-stack
(CRDs) → Traefik, Loki, Tempo, Alloy, OTel Collector, prometheus-adapter → the bank (Secrets → Postgres, etcd,
Mailpit → migration Jobs → services).

To rebuild and push images yourself (needs `docker login`): `REGISTRY=docker.io/<user> TAG=1.0.1 ./scripts/push-images.sh`.

## URLs and sign-in

| URL | What | Sign in |
|---|---|---|
| http://bank.localtest.me | Bank portal | register a customer, or staff `admin@bank.local` / `Bank@12345` (also `ops@`, `loans@`, `fraud@`, `auditor@`) |
| http://api.localtest.me | API gateway (REST) | JWT from `POST /v1/auth/login` |
| http://mail.localtest.me | Mailpit: OTP codes and notifications | none |
| http://grafana.localtest.me | Grafana | `admin` / `dso202-admin` |
| http://argocd.localtest.me | Argo CD | `admin` / `kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' \| base64 -d` |

`*.localtest.me` is public DNS that resolves to 127.0.0.1. Prometheus has no ingress:
`kubectl -n monitoring port-forward svc/kube-prometheus-stack-prometheus 9090` → http://localhost:9090.

## The GitOps workflow

1. A developer pushes application code to `main`.
2. **CI** (`.github/workflows/ci.yml`) runs `go vet`, `go test` and `helm lint`, builds all 16 images for
   amd64 and arm64, pushes them as `docker.io/<user>/cbmp-<service>:sha-<commit>`, then commits that tag
   into `deploy/helm/cbmp-bank/values.yaml` (`[skip ci]`).
3. **Argo CD** notices the commit within a minute, renders the chart and syncs: Secrets → databases →
   migration Jobs (Sync hooks; a failing migration stops the rollout) → rolling update of the services
   (`maxUnavailable: 0`, readiness-gated).
4. Drift is reverted: `selfHeal` puts back anything changed by hand with `kubectl`, and `prune` deletes
   what was removed from Git. Rollback is `git revert`.

Sync hooks run on every sync of the bank app, so any commit under `deploy/helm/cbmp-bank` (even a dashboard
edit) re-runs the 14 migration Jobs. They are idempotent and finish in seconds, but 14 parallel
`AutoMigrate` runs do show up as "SLOW SQL" log lines while the cluster is under load.

Configuration changes (replica limits, alert thresholds, dashboards) follow the same path: edit the values
file or `scripts/gen-dashboards.py`, commit, push.

CI needs two repository secrets: `DOCKERHUB_USERNAME` and `DOCKERHUB_TOKEN` (a Docker Hub access token with
Read & Write scope). On a fork, also enable Actions in the repository's *Actions* tab.

## Observability

- **Metrics**: every service exposes `:9090/metrics` (gRPC server metrics plus business counters such as
  `bank_transfers_total`, `bank_ledger_value_posted_chhertrum_total`, `bank_fraud_decisions_total`). One
  ServiceMonitor scrapes all of them; Postgres has a `postgres-exporter` sidecar; Traefik, Loki, Tempo, Alloy
  and the collector expose their own.
- **Traces**: the services export OTLP to `otel-collector.monitoring:4317`; the collector adds Kubernetes
  metadata and forwards to Tempo. Tempo's metrics-generator writes service-graph metrics back to Prometheus
  (Grafana service map). Gateway → gRPC → SQL spans share one trace ID.
- **Logs**: Alloy tails every pod through the Kubernetes API and ships to Loki; JSON fields `level` and
  `service` become labels, `trace_id` / `request_id` structured metadata. In Grafana a log line's trace ID
  links to the trace, and a trace links back to its logs.
- **Alerts** (`PrometheusRule cbmp-bank`): service down, gRPC server-error ratio > 5 %, gateway p95 > 1 s,
  gateway 5xx > 2 %, transfer-failure spike, fraud-review backlog, HPA pinned at max, restart loops, Postgres
  connections > 80 %, namespace quota > 90 %.

## Autoscaling on custom metrics

| Deployment | Custom metric (per pod) | Target | Also scales on | Min–max |
|---|---|---|---|---|
| api-gateway | `bank_gateway_requests_per_second` | 10 | CPU 70 % | 2–6 |
| transfer-service | `grpc_server_requests_per_second` | 3 | CPU 70 % | 2–5 |
| auth-, account-, ledger-service | `grpc_server_requests_per_second` | 5 | CPU 70 % | 2–4 |

Scale-up reacts immediately (2 pods per 15 s); scale-down waits 60 s (demo setting; use 300 s+ in
production). Deployments under an HPA have no `replicas` field in Git, so Argo CD never fights the HPA.

Demo:

```bash
kubectl -n cbmp-bank apply -f deploy/loadtest/gateway-load.yaml   # 60 req/s for 6 minutes
kubectl -n cbmp-bank get hpa -w
kubectl get --raw "/apis/custom.metrics.k8s.io/v1beta1/namespaces/cbmp-bank/pods/*/bank_gateway_requests_per_second" | jq '.items[] | {pod: .describedObject.name, value}'
```

Watch it in Grafana → *CBMP Bank / 3. Autoscaling & capacity*.

## High availability and capacity plan

### What keeps the bank available

| Failure | What happens | Mechanism |
|---|---|---|
| A pod crashes or hangs | Restarted; no traffic until ready again | Liveness `/healthz`, readiness gRPC health / `/readyz`, startup probe while the DB connects |
| A worker node is drained (`kubectl drain worker-node-1`) | Money-path services keep serving from the other node | 2+ replicas for gateway, portal, auth, account, ledger, transfer; `topologySpreadConstraints` across nodes; PodDisruptionBudgets `minAvailable: 1` |
| A release is bad | Old pods keep serving; rollout stops | `maxUnavailable: 0, maxSurge: 1` + readiness; migrations run first as Sync hooks, and a failed hook stops the sync; rollback = `git revert` |
| Traffic spike | More pods within ~30 s | HPAs on requests/s per pod (custom metrics) and CPU |
| Someone edits the cluster by hand | Reverted within ~1 minute | Argo CD `selfHeal` |
| Audit/notification service down | Payments still complete; events delivered later | Transactional outbox with retries (`FOR UPDATE SKIP LOCKED`, safe with replicas) |
| Fraud service down | Transfers fail closed (no unscored money movement) | Deliberate design choice |
| Crash in the middle of a transfer saga | Resumed by the recovery worker | Every saga step is idempotent |

**Known single points of failure (accepted for a laptop lab):** the one PostgreSQL pod, etcd, the single
Traefik replica, the kind control-plane node, and the host itself (all three "nodes" are containers on one
machine). Production would use CloudNativePG (primary + 2 replicas with automatic failover), a 3-member etcd,
2+ ingress replicas behind a cloud load balancer, and nodes in separate availability zones.

### Measured footprint (dso202 cluster, 30 Nov 2026)

Under the autoscaling test (60 req/s; gateway scaled to 6, auth-service to 4), from `kubectl top`:

| Namespace | Pods | CPU | Memory |
|---|---|---|---|
| cbmp-bank (16 services, Postgres, etcd, Mailpit) | 34 | 0.24 cores | 1.1 GiB |
| monitoring (Prometheus, Grafana, Alertmanager, Loki, Tempo, Alloy, OTel, adapter, exporters) | 13 | 0.20 cores | 1.9 GiB → 2.7 GiB* |
| argocd | 5 | 0.23 cores | 0.46 GiB |
| kube-system + ingress | 14 | 0.27 cores | 1.5 GiB |
| **Cluster total** (3 node containers) | 66 | ~1.7 cores | **~6.2 → 6.7 GiB*** |

\* After the load tests Grafana (384 Mi) and Tempo (512 Mi) hit their memory limits: Grafana's garbage
collector burned ~4 cores, Tempo was OOM-killed replaying its write-ahead log. Both now have 1 Gi limits
with `GOMEMLIMIT`; they settle at ~530 Mi and ~820 Mi. The collector also drops Kubernetes probe spans,
which were most of the trace volume. Idle, the bank namespace uses ~0.8 GiB (25 pods).

The heaviest bank pods are Postgres (230 MiB, 14 databases) and auth-service under load (~80 MiB each,
Argon2id hashing); an idle Go service uses 15–35 MiB.

### Capacity plan

| Resource | Request / limit per pod | At minimum replicas | At every HPA's maximum |
|---|---|---|---|
| Domain service (×14) | 25m / 48 Mi → limit 500m / 128 Mi | 18 pods | 27 pods |
| api-gateway | 50m / 64 Mi → 1 core / 128 Mi | 2 | 6 |
| web-portal | 50m / 128 Mi → 1 core / 256 Mi | 2 | 2 |
| Postgres + exporter | 110m / 288 Mi → 1 Gi | 1 | 1 |
| **Namespace requests** (incl. etcd, Mailpit) | | **~0.8 cores, ~1.6 GiB** | **~1.2 cores, ~2.3 GiB** |

- The `cbmp-bank` ResourceQuota (4 cores / 4 GiB requests, 12 GiB limits, 80 pods) covers every HPA at its
  maximum plus the 14 migration Jobs Argo CD runs on each sync (~0.45 GiB), with ~30 % spare. An alert fires
  at 90 % quota use; another fires when an HPA has sat at its maximum for 10 minutes, which means the ceiling
  should go up.
- One gateway pod handled 10–45 req/s in the test with p95 under 5 ms, so the HPA target of 10 req/s per pod
  leaves large headroom. At maximum (6 pods) the gateway is sized for about 60 req/s before the target is
  exceeded; raise `maxReplicas` or the target before expecting more.
- Postgres `max_connections` is 300. Each domain-service pod opens at most 5 (`DB_MAX_OPEN_CONNS`), so the
  27 pods at full scale use at most 135 (45 %), plus up to 70 briefly while the 14 migration Jobs run. The
  connections alert fires at 80 %.
- Host: keep about 7 GiB of RAM free for the cluster. Prometheus keeps 2 days (≤ 4 GB); Loki 3 days, Tempo
  24 hours; volumes: Postgres 2 Gi, Loki 5 Gi, Tempo 5 Gi, etcd 1 Gi.
- Kubernetes Services balance *connections*, not requests. Clients that hold keep-alive connections (like
  the load generator with keep-alive on) keep talking to the pods they first reached, so pods added by an HPA
  get no share until clients reconnect. The load test therefore opens a new connection per request. The
  portal's server-side calls to the gateway reuse connections too (Node's `fetch` keeps them alive for a
  few seconds), so under steady portal traffic new gateway pods fill in only as connections recycle; a
  service mesh with per-request (L7) balancing would remove this limit.

## Troubleshooting

| Symptom | Fix |
|---|---|
| Application `Unknown` with `context deadline exceeded` | The repo or chart fetch is slow; timeouts are already 5 min (`argocd-values.yaml`). `kubectl -n argocd annotate app <name> argocd.argoproj.io/refresh=hard --overwrite` |
| Pods `ImagePullBackOff` | Docker Hub anonymous pull limit (100 pulls / 6 h per IP) or slow link; wait, or `kind load docker-image` the image |
| HPA shows `<unknown>` targets | prometheus-adapter needs about 1 minute of samples; check `kubectl get apiservice v1beta1.custom.metrics.k8s.io` |
| Port 80 already in use when creating the cluster | Another web server is on the host; stop it, or remove the port-80/443 mappings and use `http://bank.localtest.me:30080` |
| `docker compose` Postgres fails on 5433 | A host PostgreSQL owns it: `PG_PORT=5434 docker compose up -d` |
