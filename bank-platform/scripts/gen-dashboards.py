#!/usr/bin/env python3
"""Generate the CBMP Bank Grafana dashboards.

Writes deploy/helm/cbmp-bank/dashboards/*.json. The Helm chart turns each file
into a ConfigMap labelled grafana_dashboard=1, and Grafana's sidecar loads it
into the "CBMP Bank" folder. Edit the panels here, re-run, commit; Argo CD
ships the change.

    python3 scripts/gen-dashboards.py
"""
import json
import pathlib

OUT = pathlib.Path(__file__).resolve().parent.parent / "deploy/helm/cbmp-bank/dashboards"
PROM = {"type": "prometheus", "uid": "prometheus"}
LOKI = {"type": "loki", "uid": "loki"}
TEMPO = {"type": "tempo", "uid": "tempo"}
NS = 'namespace="$namespace"'
NOHEALTH = 'grpc_service!="grpc.health.v1.Health"'


class Board:
    """Lays panels out left-to-right on Grafana's 24-column grid."""

    def __init__(self, uid, title, description, tags, variables):
        self.uid, self.title, self.description, self.tags = uid, title, description, tags
        self.variables, self.panels = variables, []
        self.x = self.y = self.row_h = 0
        self.next_id = 1

    def _place(self, w, h):
        if self.x + w > 24:
            self.x, self.y, self.row_h = 0, self.y + self.row_h, 0
        pos = {"x": self.x, "y": self.y, "w": w, "h": h}
        self.x += w
        self.row_h = max(self.row_h, h)
        return pos

    def row(self, title):
        if self.x:
            self.x, self.y, self.row_h = 0, self.y + self.row_h, 0
        self.panels.append({"type": "row", "title": title, "id": self.next_id, "collapsed": False,
                            "gridPos": {"x": 0, "y": self.y, "w": 24, "h": 1}, "panels": []})
        self.next_id += 1
        self.y += 1

    def add(self, panel, w, h):
        panel["id"] = self.next_id
        panel["gridPos"] = self._place(w, h)
        self.next_id += 1
        self.panels.append(panel)

    def json(self):
        return {
            "uid": self.uid, "title": self.title, "description": self.description,
            "tags": ["cbmp-bank", "dso202"] + self.tags, "editable": True, "schemaVersion": 39,
            "time": {"from": "now-1h", "to": "now"}, "refresh": "30s", "timezone": "browser",
            "graphTooltip": 1, "templating": {"list": self.variables}, "panels": self.panels,
            "annotations": {"list": [{
                "builtIn": 1, "datasource": {"type": "grafana", "uid": "-- Grafana --"}, "enable": True,
                "hide": True, "iconColor": "rgba(0, 211, 255, 1)", "name": "Annotations & Alerts",
                "type": "dashboard"}]},
            "links": [{"type": "dashboards", "tags": ["cbmp-bank"], "asDropdown": True,
                       "title": "CBMP dashboards", "includeVars": True, "keepTime": True}],
        }


# Same colour for the same outcome on every panel, whatever order series arrive in.
STATUS_COLOURS = {
    "green": ["COMPLETED", "SUCCESS", "APPROVED", "ALLOW", "posted", "success", "200", "OK", "disbursed", "closed"],
    "red": ["FAILED", "REJECTED", "DECLINED", "BLOCK", "rejected", "bad_password", "locked", "unknown_user"],
    "orange": ["REVIEW", "PENDING_REVIEW", "PENDING", "replayed", "mfa_challenge", "429"],
}


def status_overrides():
    return [{"matcher": {"id": "byName", "options": name},
             "properties": [{"id": "color", "value": {"mode": "fixed", "fixedColor": colour}}]}
            for colour, names in STATUS_COLOURS.items() for name in names]


def targets(ds, *queries):
    out = []
    for i, q in enumerate(queries):
        expr, legend = (q, "") if isinstance(q, str) else q
        t = {"refId": chr(65 + i), "datasource": ds}
        if ds is LOKI:
            t.update(expr=expr, legendFormat=legend, queryType="range")
        else:
            t.update(expr=expr, legendFormat=legend, range=True)
        out.append(t)
    return out


def ts(title, *queries, unit="short", ds=PROM, stack=False, desc="", minimum=None, bars=False,
       legend_table=False, soft_max=None):
    defaults = {"unit": unit, "custom": {
        "drawStyle": "bars" if bars else "line", "lineWidth": 2, "fillOpacity": 60 if bars else 12,
        "showPoints": "never", "spanNulls": True, "gradientMode": "opacity",
        "stacking": {"mode": "normal" if stack else "none"}}}
    if minimum is not None:
        defaults["min"] = minimum
    if soft_max is not None:
        defaults["custom"]["axisSoftMax"] = soft_max
    legend = {"displayMode": "list", "placement": "bottom", "showLegend": True}
    if legend_table:
        legend = {"displayMode": "table", "placement": "right", "showLegend": True,
                  "calcs": ["mean", "max", "lastNotNull"], "sortBy": "Last *", "sortDesc": True}
    return {"type": "timeseries", "title": title, "description": desc, "datasource": ds,
            "targets": targets(ds, *queries),
            "fieldConfig": {"defaults": defaults, "overrides": status_overrides()},
            "options": {"legend": legend, "tooltip": {"mode": "multi", "sort": "desc"}}}


def stat(title, query, unit="short", desc="", thresholds=None, color_mode="value", decimals=None):
    steps = [{"color": "green", "value": None}]
    for value, color in (thresholds or []):
        steps.append({"color": color, "value": value})
    defaults = {"unit": unit, "thresholds": {"mode": "absolute", "steps": steps}}
    if decimals is not None:
        defaults["decimals"] = decimals
    return {"type": "stat", "title": title, "description": desc, "datasource": PROM,
            "targets": targets(PROM, query),
            "fieldConfig": {"defaults": defaults, "overrides": []},
            "options": {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
                        "colorMode": color_mode, "graphMode": "area", "textMode": "auto",
                        "justifyMode": "center"}}


def gauge(title, query, unit="percentunit", maximum=1, thresholds=((0.7, "orange"), (0.9, "red")), desc=""):
    steps = [{"color": "green", "value": None}] + [{"color": c, "value": v} for v, c in thresholds]
    return {"type": "gauge", "title": title, "description": desc, "datasource": PROM,
            "targets": targets(PROM, query),
            "fieldConfig": {"defaults": {"unit": unit, "min": 0, "max": maximum,
                                         "thresholds": {"mode": "absolute", "steps": steps}}, "overrides": []},
            "options": {"reduceOptions": {"calcs": ["lastNotNull"]}, "showThresholdMarkers": True}}


def bargauge(title, query, legend, unit="short", desc=""):
    return {"type": "bargauge", "title": title, "description": desc, "datasource": PROM,
            "targets": [dict(targets(PROM, (query, legend))[0], instant=True, range=False)],
            "fieldConfig": {"defaults": {"unit": unit, "min": 0, "color": {"mode": "continuous-BlYlRd"},
                                         "thresholds": {"mode": "absolute", "steps": [{"color": "green", "value": None}]}},
                            "overrides": []},
            "options": {"orientation": "horizontal", "displayMode": "gradient", "showUnfilled": True,
                        "reduceOptions": {"calcs": ["lastNotNull"]}}}


def table(title, queries, desc="", rename=None):
    tg = []
    for i, (expr, legend) in enumerate(queries):
        tg.append({"refId": chr(65 + i), "datasource": PROM, "expr": expr, "legendFormat": legend,
                   "instant": True, "range": False, "format": "table"})
    return {"type": "table", "title": title, "description": desc, "datasource": PROM, "targets": tg,
            "transformations": [{"id": "merge"},
                                {"id": "organize", "options": {"excludeByName": {"Time": True},
                                                               "renameByName": rename or {}}}],
            "fieldConfig": {"defaults": {"custom": {"align": "auto"}}, "overrides": []},
            "options": {"showHeader": True}}


def piechart(title, query, legend, desc=""):
    return {"type": "piechart", "title": title, "description": desc, "datasource": PROM,
            "targets": [dict(targets(PROM, (query, legend))[0], instant=True, range=False)],
            "options": {"pieType": "donut", "legend": {"displayMode": "table", "placement": "right",
                                                      "values": ["value", "percent"], "showLegend": True},
                        "reduceOptions": {"calcs": ["lastNotNull"]}},
            "fieldConfig": {"defaults": {"unit": "short"}, "overrides": status_overrides()}}


def text(content):
    return {"type": "text", "title": "", "options": {"mode": "markdown", "content": content}}


def var_namespace():
    return {"name": "namespace", "type": "constant", "query": "cbmp-bank", "hide": 2}


def var_service():
    return {"name": "service", "label": "Service", "type": "query", "datasource": PROM,
            "query": {"query": f'label_values(up{{{NS},service=~".+-service|api-gateway"}}, service)', "refId": "svc"},
            "definition": f'label_values(up{{{NS}}}, service)', "refresh": 2, "sort": 1,
            "multi": True, "includeAll": True, "allValue": ".*",
            "current": {"selected": True, "text": ["All"], "value": ["$__all"]}}


def var_node():
    return {"name": "node", "label": "Node", "type": "query", "datasource": PROM,
            "query": {"query": "label_values(kube_node_info, node)", "refId": "node"},
            "refresh": 2, "sort": 1, "multi": True, "includeAll": True, "allValue": ".*",
            "current": {"selected": True, "text": ["All"], "value": ["$__all"]}}


def var_search():
    return {"name": "search", "label": "Log contains", "type": "textbox", "query": "",
            "current": {"text": "", "value": ""}}


# ---------------------------------------------------------------------------
def business():
    b = Board("cbmp-business", "CBMP Bank / 1. Business overview",
              "Money movement, fraud and customer activity from the services' own counters.",
              ["business"], [var_namespace()])
    b.add(text("**CBMP Bank: business overview.** Every number comes from a counter the services increment "
               "inside the same request that moves money, so this view matches the ledger. Amounts are in "
               "Ngultrum (1 Nu. = 100 chhertrum). Tiles are running totals since the pods started; graphs follow the time picker."), 24, 3)
    b.row("Totals since the service pods started")
    b.add(stat("Transfers completed", f'sum(bank_transfers_total{{{NS},status="COMPLETED"}}) or vector(0)',
               decimals=0), 4, 4)
    b.add(stat("Value transferred", f'sum(bank_transfer_value_chhertrum_total{{{NS}}}) / 100',
               unit="prefix:Nu. ", decimals=0), 4, 4)
    b.add(stat("Ledger value posted", f'sum(bank_ledger_value_posted_chhertrum_total{{{NS}}}) / 100 or vector(0)',
               unit="prefix:Nu. ", decimals=0), 4, 4)
    b.add(stat("Held for fraud review", f'sum(bank_fraud_decisions_total{{{NS},decision="REVIEW"}}) or vector(0)',
               thresholds=[(1, "orange"), (20, "red")], decimals=0), 4, 4)
    b.add(stat("Failed / rejected transfers", f'sum(bank_transfers_total{{{NS},status=~"FAILED|REJECTED"}}) or vector(0)',
               thresholds=[(1, "orange"), (10, "red")], decimals=0), 4, 4)
    b.add(stat("Gateway availability", f'1 - ((sum(increase(bank_gateway_requests_total{{{NS},code=~"5.."}}[$__range])) or vector(0)) '
               f'/ clamp_min(sum(increase(bank_gateway_requests_total{{{NS}}}[$__range])), 1))',
               unit="percentunit", decimals=2, thresholds=[(0, "red"), (0.99, "orange"), (0.999, "green")],
               desc="Share of gateway responses that were not 5xx (SLO target 99.9%)."), 4, 4)
    b.row("Transfers (saga: limit -> fraud -> hold -> post -> release)")
    b.add(ts("Transfers per minute by outcome", (f'sum by (status) (rate(bank_transfers_total{{{NS}}}[$__rate_interval])) * 60', "{{status}}"),
             unit="short", stack=True, bars=True), 12, 8)
    b.add(ts("Saga duration (p50 / p95 / p99)",
             (f'histogram_quantile(0.50, sum by (le) (rate(bank_transfer_saga_seconds_bucket{{{NS}}}[$__rate_interval])))', "p50"),
             (f'histogram_quantile(0.95, sum by (le) (rate(bank_transfer_saga_seconds_bucket{{{NS}}}[$__rate_interval])))', "p95"),
             (f'histogram_quantile(0.99, sum by (le) (rate(bank_transfer_saga_seconds_bucket{{{NS}}}[$__rate_interval])))', "p99"),
             unit="s"), 12, 8)
    b.add(ts("Ledger value posted per minute (Nu.)", (f'sum by (reference_type) (rate(bank_ledger_value_posted_chhertrum_total{{{NS}}}[$__rate_interval])) * 60 / 100', "{{reference_type}}"),
             unit="prefix:Nu. ", stack=True), 12, 8)
    b.add(ts("Ledger journal entries by outcome", (f'sum by (outcome) (rate(bank_ledger_entries_total{{{NS}}}[$__rate_interval])) * 60', "{{outcome}}"),
             desc="'replayed' = an idempotent retry returned the original entry without posting again."), 12, 8)
    b.row("Risk, cards, payments, loans")
    b.add(ts("Fraud decisions per minute", (f'sum by (decision) (rate(bank_fraud_decisions_total{{{NS}}}[$__rate_interval])) * 60', "{{decision}}"),
             stack=True, bars=True), 8, 8)
    b.add(ts("Card authorisations per minute", (f'sum by (status) (rate(bank_card_authorizations_total{{{NS}}}[$__rate_interval])) * 60', "{{status}}"),
             stack=True, bars=True), 8, 8)
    b.add(ts("Bill payments per minute", (f'sum by (status) (rate(bank_payments_total{{{NS}}}[$__rate_interval])) * 60', "{{status}}"),
             stack=True, bars=True), 8, 8)
    b.add(piechart("Loan events (total)", f'sum by (event) (bank_loans_total{{{NS}}})', "{{event}}"), 8, 8)
    b.add(piechart("Sign-in outcomes (total)", f'sum by (outcome) (bank_auth_logins_total{{{NS}}})', "{{outcome}}"), 8, 8)
    b.add(ts("Notifications delivered", (f'sum by (channel, outcome) (rate(bank_notifications_total{{{NS}}}[$__rate_interval])) * 60', "{{channel}} {{outcome}}"),
             desc="Delivered from the transactional outbox; a mail outage delays these but never blocks a payment."), 8, 8)
    b.add(ts("Audit events recorded (hash-chained log)", (f'sum by (exported_service) (rate(bank_audit_events_total{{{NS}}}[$__rate_interval])) * 60', "{{exported_service}}"),
             stack=True), 24, 7)
    return b


def services():
    b = Board("cbmp-services", "CBMP Bank / 2. Services (RED)",
              "Rate, errors and duration for the API gateway and every gRPC domain service.",
              ["services", "red"], [var_namespace(), var_service()])
    b.row("API gateway (REST edge)")
    b.add(stat("Requests / s", f'sum(rate(bank_gateway_requests_total{{{NS}}}[$__rate_interval]))', unit="reqps", decimals=1), 4, 4)
    b.add(stat("5xx ratio", f'(sum(rate(bank_gateway_requests_total{{{NS},code=~"5.."}}[$__rate_interval])) or vector(0)) / clamp_min(sum(rate(bank_gateway_requests_total{{{NS}}}[$__rate_interval])), 1e-9)',
               unit="percentunit", decimals=2, thresholds=[(0.01, "orange"), (0.05, "red")]), 4, 4)
    b.add(stat("p95 latency", f'histogram_quantile(0.95, sum by (le) (rate(bank_gateway_request_duration_seconds_bucket{{{NS}}}[$__rate_interval])))',
               unit="s", decimals=3, thresholds=[(0.5, "orange"), (1, "red")]), 4, 4)
    b.add(stat("Rate-limited / min", f'sum(rate(bank_gateway_rate_limited_total{{{NS}}}[$__rate_interval])) * 60', decimals=1,
               thresholds=[(1, "orange")]), 4, 4)
    b.add(stat("Gateway pods", f'count(up{{{NS},service="api-gateway"}} == 1)', decimals=0), 4, 4)
    b.add(stat("Healthy service pods", f'count(up{{{NS},service=~".+-service"}} == 1)', decimals=0,
               desc="Domain-service pods answering Prometheus scrapes."), 4, 4)
    b.add(ts("Gateway requests by status code", (f'sum by (code) (rate(bank_gateway_requests_total{{{NS}}}[$__rate_interval]))', "{{code}}"),
             unit="reqps"), 12, 8)
    b.add(ts("Gateway latency (p50 / p95 / p99)",
             (f'histogram_quantile(0.50, sum by (le) (rate(bank_gateway_request_duration_seconds_bucket{{{NS}}}[$__rate_interval])))', "p50"),
             (f'histogram_quantile(0.95, sum by (le) (rate(bank_gateway_request_duration_seconds_bucket{{{NS}}}[$__rate_interval])))', "p95"),
             (f'histogram_quantile(0.99, sum by (le) (rate(bank_gateway_request_duration_seconds_bucket{{{NS}}}[$__rate_interval])))', "p99"),
             unit="s"), 12, 8)
    b.add(bargauge("Busiest routes (req/s)", f'topk(10, sum by (method, route) (rate(bank_gateway_requests_total{{{NS}}}[5m])))',
                   "{{method}} {{route}}", unit="reqps"), 12, 9)
    b.add(bargauge("Slowest routes (p95)", f'topk(10, histogram_quantile(0.95, sum by (le, method, route) (rate(bank_gateway_request_duration_seconds_bucket{{{NS}}}[5m]))))',
                   "{{method}} {{route}}", unit="s"), 12, 9)
    b.row("gRPC domain services ($service)")
    sel = f'{NS},service=~"$service",grpc_type="unary",{NOHEALTH}'
    b.add(ts("Requests / s by service", (f'sum by (service) (rate(grpc_server_handled_total{{{sel}}}[$__rate_interval]))', "{{service}}"),
             unit="reqps", legend_table=True), 24, 9)
    b.add(ts("Server-error ratio by service",
             (f'sum by (service) (rate(grpc_server_handled_total{{{sel},grpc_code=~"Internal|Unavailable|DeadlineExceeded|Unknown|DataLoss"}}[$__rate_interval])) '
              f'/ clamp_min(sum by (service) (rate(grpc_server_handled_total{{{sel}}}[$__rate_interval])), 1e-9)', "{{service}}"),
             unit="percentunit", minimum=0, soft_max=0.05, legend_table=True,
             desc="Codes that mean the service failed. Business rejections (InvalidArgument, FailedPrecondition, NotFound...) are excluded."), 12, 9)
    b.add(ts("p95 latency by service",
             (f'histogram_quantile(0.95, sum by (service, le) (rate(grpc_server_handling_seconds_bucket{{{NS},service=~"$service",{NOHEALTH}}}[$__rate_interval])))', "{{service}}"),
             unit="s", legend_table=True), 12, 9)
    b.add(ts("Responses by gRPC code", (f'sum by (grpc_code) (rate(grpc_server_handled_total{{{sel}}}[$__rate_interval]))', "{{grpc_code}}"),
             unit="reqps"), 12, 9)
    b.add(table("Methods (last 5 minutes)", [
        (f'sum by (service, grpc_method) (rate(grpc_server_handled_total{{{sel}}}[5m]))', ""),
        (f'histogram_quantile(0.95, sum by (service, grpc_method, le) (rate(grpc_server_handling_seconds_bucket{{{NS},service=~"$service",{NOHEALTH}}}[5m])))', ""),
    ], rename={"Value #A": "req/s", "Value #B": "p95 (s)", "grpc_method": "method"}), 24, 10)
    return b


def autoscaling():
    b = Board("cbmp-autoscaling", "CBMP Bank / 3. Autoscaling & capacity",
              "HorizontalPodAutoscalers on custom metrics (prometheus-adapter) and the namespace capacity plan.",
              ["autoscaling", "capacity"], [var_namespace()])
    b.add(text("**How scaling works.** Prometheus scrapes request counters; *prometheus-adapter* exposes "
               "`bank_gateway_requests_per_second` and `grpc_server_requests_per_second` per pod through the "
               "Kubernetes custom metrics API; each HPA adds pods when the per-pod average passes its target "
               "(gateway 10 req/s, transfer 3, auth/account/ledger 5) or CPU passes 70%."), 24, 3)
    b.row("HorizontalPodAutoscalers")
    b.add(ts("Replicas: current vs desired",
             (f'sum by (horizontalpodautoscaler) (kube_horizontalpodautoscaler_status_current_replicas{{{NS}}})', "{{horizontalpodautoscaler}} current"),
             (f'sum by (horizontalpodautoscaler) (kube_horizontalpodautoscaler_status_desired_replicas{{{NS}}})', "{{horizontalpodautoscaler}} desired"),
             minimum=0), 12, 9)
    b.add(table("Autoscaler limits", [
        (f'max by (horizontalpodautoscaler) (kube_horizontalpodautoscaler_spec_min_replicas{{{NS}}})', ""),
        (f'max by (horizontalpodautoscaler) (kube_horizontalpodautoscaler_status_current_replicas{{{NS}}})', ""),
        (f'max by (horizontalpodautoscaler) (kube_horizontalpodautoscaler_spec_max_replicas{{{NS}}})', ""),
        (f'max by (horizontalpodautoscaler) (kube_horizontalpodautoscaler_spec_target_metric{{{NS},metric_target_type="average"}})', ""),
    ], rename={"Value #A": "min", "Value #B": "current", "Value #C": "max", "Value #D": "target / pod",
               "horizontalpodautoscaler": "HPA"}), 12, 9)
    b.add(ts("Gateway: requests/s per pod (HPA metric, target 10)",
             (f'sum by (pod) (rate(bank_gateway_requests_total{{{NS}}}[1m]))', "{{pod}}"),
             unit="reqps", minimum=0), 12, 9)
    b.add(ts("Domain services: gRPC requests/s per pod (HPA metric)",
             (f'sum by (pod) (rate(grpc_server_handled_total{{{NS},service=~"transfer-service|ledger-service|account-service|auth-service",grpc_type="unary",{NOHEALTH}}}[1m]))', "{{pod}}"),
             unit="reqps", minimum=0), 12, 9)
    b.row("Resources vs requests (capacity plan)")
    pod_app = 'label_replace({m}, "app", "$1", "pod", "(.+)-[a-z0-9]{{8,10}}-[a-z0-9]{{5}}")'
    b.add(ts("CPU used by component (cores)",
             ('sum by (app) (' + pod_app.format(m=f'rate(container_cpu_usage_seconds_total{{{NS},container!="",container!="POD"}}[$__rate_interval])') + ')', "{{app}}"),
             unit="short", stack=True), 12, 9)
    b.add(ts("Memory working set by component",
             ('sum by (app) (' + pod_app.format(m=f'container_memory_working_set_bytes{{{NS},container!="",container!="POD"}}') + ')', "{{app}}"),
             unit="bytes", stack=True), 12, 9)
    b.add(gauge("Quota: CPU requests used", f'sum(kube_resourcequota{{{NS},resource="requests.cpu",type="used"}}) / sum(kube_resourcequota{{{NS},resource="requests.cpu",type="hard"}})'), 6, 6)
    b.add(gauge("Quota: memory requests used", f'sum(kube_resourcequota{{{NS},resource="requests.memory",type="used"}}) / sum(kube_resourcequota{{{NS},resource="requests.memory",type="hard"}})'), 6, 6)
    b.add(gauge("Quota: memory limits used", f'sum(kube_resourcequota{{{NS},resource="limits.memory",type="used"}}) / sum(kube_resourcequota{{{NS},resource="limits.memory",type="hard"}})'), 6, 6)
    b.add(gauge("Quota: pods used", f'sum(kube_resourcequota{{{NS},resource="pods",type="used"}}) / sum(kube_resourcequota{{{NS},resource="pods",type="hard"}})'), 6, 6)
    b.add(ts("Memory used vs limit (top 10 pods)",
             (f'topk(10, sum by (pod) (container_memory_working_set_bytes{{{NS},container!="",container!="POD"}}) / sum by (pod) (kube_pod_container_resource_limits{{{NS},resource="memory"}}))', "{{pod}}"),
             unit="percentunit", minimum=0, desc="Close to 100% means the pod is about to be OOM-killed."), 12, 8)
    b.add(ts("CPU throttling (top 10 pods)",
             (f'topk(10, sum by (pod) (rate(container_cpu_cfs_throttled_periods_total{{{NS}}}[$__rate_interval])) / sum by (pod) (rate(container_cpu_cfs_periods_total{{{NS}}}[$__rate_interval])))', "{{pod}}"),
             unit="percentunit", minimum=0), 12, 8)
    return b


def infrastructure():
    b = Board("cbmp-infrastructure", "CBMP Bank / 4. Infrastructure",
              "The dso202 kind cluster: nodes, pods, ingress, PostgreSQL and storage.",
              ["infrastructure"], [var_namespace(), var_node()])
    b.row("Cluster")
    b.add(stat("Nodes ready", 'sum(kube_node_status_condition{condition="Ready",status="true"})', decimals=0), 4, 4)
    b.add(stat("Pods running (all namespaces)", 'sum(kube_pod_status_phase{phase="Running"})', decimals=0), 4, 4)
    b.add(stat("Bank pods running", f'sum(kube_pod_status_phase{{{NS},phase="Running"}})', decimals=0), 4, 4)
    b.add(stat("Pods pending / failed", 'sum(kube_pod_status_phase{phase=~"Pending|Failed|Unknown"}) or vector(0)', decimals=0,
               thresholds=[(1, "orange"), (3, "red")], desc="Completed Job pods are not counted."), 4, 4)
    b.add(stat("Restarts (1h)", f'sum(increase(kube_pod_container_status_restarts_total{{{NS}}}[1h])) or vector(0)', decimals=0,
               thresholds=[(1, "orange"), (5, "red")]), 4, 4)
    b.add(stat("Firing alerts", 'count(ALERTS{alertstate="firing",severity!="none"}) or vector(0)', decimals=0,
               thresholds=[(1, "orange"), (3, "red")]), 4, 4)
    b.row("Nodes ($node)")
    # node-exporter labels series with the kind container hostname; map each
    # series to its Kubernetes node through the node-exporter pod's kube_pod_info.
    on_node = ' * on (pod) group_left (node) max by (pod, node) (kube_pod_info{pod=~".*node-exporter.*",node=~"$node"})'
    b.add(ts("CPU utilisation by node", ('1 - avg by (node) (rate(node_cpu_seconds_total{mode="idle"}[$__rate_interval])' + on_node + ')', "{{node}}"),
             unit="percentunit", minimum=0,
             desc="kind nodes are containers on one host, so every node sees the host's CPUs."), 12, 8)
    b.add(ts("Memory utilisation by node", ('max by (node) ((1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)' + on_node + ')', "{{node}}"),
             unit="percentunit", minimum=0,
             desc="kind nodes are containers sharing the host's memory, so the lines overlap."), 12, 8)
    b.add(ts("Pods per node", ('count by (node) (kube_pod_info{node=~"$node"})', "{{node}}"), minimum=0), 8, 8)
    b.add(ts("Network received by node", ('sum by (node) (rate(node_network_receive_bytes_total{device!~"lo|veth.*"}[$__rate_interval])' + on_node + ')', "{{node}}"),
             unit="Bps"), 8, 8)
    b.add(ts("Disk used (/var: images and volumes)", ('max by (node) ((1 - node_filesystem_avail_bytes{mountpoint="/var"} / node_filesystem_size_bytes{mountpoint="/var"})' + on_node + ')', "{{node}}"),
             unit="percentunit", minimum=0,
             desc="A kind node's / is an overlay node-exporter skips; /var is the real disk."), 8, 8)
    b.add(bargauge("Memory by namespace", 'sum by (namespace) (container_memory_working_set_bytes{container!="",container!="POD"})',
                   "{{namespace}}", unit="bytes"), 12, 8)
    b.add(bargauge("CPU by namespace (cores)", 'sum by (namespace) (rate(container_cpu_usage_seconds_total{container!="",container!="POD"}[5m]))',
                   "{{namespace}}"), 12, 8)
    b.row("Ingress (Traefik)")
    b.add(ts("Requests by entrypoint and code", ('sum by (entrypoint, code) (rate(traefik_entrypoint_requests_total[$__rate_interval]))', "{{entrypoint}} {{code}}"),
             unit="reqps", stack=True), 12, 8)
    b.add(ts("Requests by backend service", ('sum by (exported_service) (rate(traefik_service_requests_total[$__rate_interval]))', "{{exported_service}}"),
             unit="reqps", stack=True), 12, 8)
    b.row("PostgreSQL (one instance, one database per service)")
    b.add(stat("Postgres up", f'max(pg_up{{{NS}}})', decimals=0, thresholds=[(0, "red"), (1, "green")]), 4, 5)
    b.add(gauge("Connections used", f'sum(pg_stat_database_numbackends{{{NS}}}) / max(pg_settings_max_connections{{{NS}}})'), 4, 5)
    b.add(ts("Connections by database", (f'sum by (datname) (pg_stat_database_numbackends{{{NS},datname=~".+_db"}})', "{{datname}}"),
             stack=True, legend_table=True), 16, 10)
    b.add(ts("Commits / s by database", (f'sum by (datname) (rate(pg_stat_database_xact_commit{{{NS},datname=~".+_db"}}[$__rate_interval]))', "{{datname}}"),
             unit="ops", stack=True, legend_table=True), 16, 10)
    b.add(bargauge("Database size", f'sum by (datname) (pg_database_size_bytes{{{NS},datname=~".+_db"}})', "{{datname}}", unit="bytes"), 8, 10)
    b.add(bargauge("Persistent volume claims (size)", 'sum by (namespace, persistentvolumeclaim) (kube_persistentvolumeclaim_resource_requests_storage_bytes)',
                   "{{namespace}}/{{persistentvolumeclaim}}", unit="bytes",
                   desc="kind's local-path volumes do not report usage, so requested sizes are shown."), 8, 5)
    return b


def logs_traces():
    b = Board("cbmp-logs-traces", "CBMP Bank / 5. Logs & traces",
              "Loki logs and Tempo traces from OpenTelemetry. Click a trace ID in a log line to open the trace.",
              ["logs", "traces", "loki", "tempo"], [var_namespace(), var_service(), var_search()])
    # service!="" drops streams that are not bank services (e.g. load-test pods).
    stream = '{namespace="$namespace", service=~"$service", service!=""}'
    b.row("Logs (Loki)")
    b.add(ts("Log lines per minute by service", (f'sum by (service) (count_over_time({stream} [1m]))', "{{service}}"),
             ds=LOKI, stack=True, bars=True), 12, 8)
    b.add(ts("Warnings and errors per minute", (f'sum by (service, level) (count_over_time({{namespace="$namespace", service=~"$service", service!="", level=~"WARN|ERROR"}} [1m]))', "{{service}} {{level}}"),
             ds=LOKI, stack=True, bars=True), 12, 8)
    b.add({"type": "logs", "title": "Service logs (filter with 'Log contains')", "datasource": LOKI,
           "targets": [{"refId": "A", "datasource": LOKI, "queryType": "range",
                        "expr": f'{stream} |= "$search"'}],
           "options": {"showTime": True, "wrapLogMessage": True, "sortOrder": "Descending",
                       "enableLogDetails": True, "dedupStrategy": "none", "prettifyLogMessage": False}}, 24, 12)
    b.add({"type": "logs", "title": "Errors only", "datasource": LOKI,
           "targets": [{"refId": "A", "datasource": LOKI, "queryType": "range",
                        "expr": '{namespace="$namespace", level="ERROR"}'}],
           "options": {"showTime": True, "wrapLogMessage": True, "sortOrder": "Descending", "enableLogDetails": True}}, 24, 8)
    b.row("Traces (OpenTelemetry -> Tempo)")
    b.add({"type": "nodeGraph", "title": "Service map (from traces)", "datasource": TEMPO,
           "targets": [{"refId": "A", "datasource": TEMPO, "queryType": "serviceMap"}]}, 12, 12)
    b.add({"type": "table", "title": "Recent API requests (traces)", "datasource": TEMPO,
           "targets": [{"refId": "A", "datasource": TEMPO, "queryType": "traceql", "limit": 25, "tableType": "traces",
                        "query": '{ resource.service.name = "api-gateway" && span:kind = server && name !~ "GET /(healthz|readyz)" }'}],
           "options": {"showHeader": True}}, 12, 12)
    b.add({"type": "table", "title": "Slowest traces (> 200 ms)", "datasource": TEMPO,
           "targets": [{"refId": "A", "datasource": TEMPO, "queryType": "traceql", "limit": 25,
                        "tableType": "traces", "query": '{ resource.service.name = "api-gateway" && duration > 200ms && name !~ "GET /(healthz|readyz)" }'}],
           "options": {"showHeader": True}}, 24, 9)
    return b


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for build in (business, services, autoscaling, infrastructure, logs_traces):
        board = build()
        path = OUT / f"{board.uid}.json"
        path.write_text(json.dumps(board.json(), indent=1) + "\n")
        print(f"wrote {path.relative_to(OUT.parent.parent.parent.parent)} ({len(board.panels)} panels)")


if __name__ == "__main__":
    main()
