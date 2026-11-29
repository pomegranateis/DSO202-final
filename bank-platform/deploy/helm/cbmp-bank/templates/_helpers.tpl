{{/* Common labels. Call with (dict "root" $ "name" "<component>") */}}
{{- define "cbmp.labels" -}}
app.kubernetes.io/name: {{ .name }}
app.kubernetes.io/instance: {{ .root.Release.Name }}
app.kubernetes.io/part-of: cbmp-bank
app.kubernetes.io/version: {{ .root.Values.global.imageTag | quote }}
app.kubernetes.io/managed-by: {{ .root.Release.Service }}
helm.sh/chart: {{ printf "%s-%s" .root.Chart.Name .root.Chart.Version }}
{{- end }}

{{- define "cbmp.selectorLabels" -}}
app.kubernetes.io/name: {{ .name }}
app.kubernetes.io/instance: {{ .root.Release.Name }}
{{- end }}

{{/* Image for a bank component: <registry>/cbmp-<name>:<tag> */}}
{{- define "cbmp.image" -}}
{{ .root.Values.global.imageRegistry }}/cbmp-{{ .name }}:{{ .tag | default .root.Values.global.imageTag }}
{{- end }}

{{/* Database password for a service's role (lab default: <db>_dev_pw). */}}
{{- define "cbmp.dbPassword" -}}
{{ .svc.dbPassword | default (printf "%s_dev_pw" .svc.db) }}
{{- end }}

{{/* Environment shared by the Go services. */}}
{{- define "cbmp.commonEnv" -}}
- name: APP_ENV
  value: {{ .Values.global.appEnv | quote }}
- name: LOG_LEVEL
  value: {{ .Values.global.logLevel | quote }}
- name: ETCD_ENDPOINTS
  value: etcd:2379
- name: OTEL_EXPORTER_OTLP_ENDPOINT
  value: {{ .Values.otel.endpoint | quote }}
- name: POD_IP
  valueFrom:
    fieldRef:
      fieldPath: status.podIP
{{- end }}

{{/* Hardened container security context (distroless nonroot images). */}}
{{- define "cbmp.containerSecurity" -}}
allowPrivilegeEscalation: false
readOnlyRootFilesystem: true
capabilities:
  drop: [ALL]
{{- end }}

{{/* The images declare USER by name (distroless "nonroot", node "node");
     runAsNonRoot can only verify a numeric UID, so pin it. */}}
{{- define "cbmp.podSecurity" -}}
runAsNonRoot: true
runAsUser: {{ .uid | default 65532 }}
runAsGroup: {{ .uid | default 65532 }}
seccompProfile:
  type: RuntimeDefault
{{- end }}

{{/* Spread replicas of one component across the two worker nodes. */}}
{{- define "cbmp.spread" -}}
topologySpreadConstraints:
  - maxSkew: 1
    topologyKey: kubernetes.io/hostname
    whenUnsatisfiable: ScheduleAnyway
    labelSelector:
      matchLabels:
        {{- include "cbmp.selectorLabels" . | nindent 8 }}
{{- end }}

{{/* HorizontalPodAutoscaler on a custom per-pod metric plus CPU.
     Call with (dict "root" $ "name" "<deployment>" "hpa" <autoscaling values>) */}}
{{- define "cbmp.hpa" -}}
apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
metadata:
  name: {{ .name }}
  labels:
    {{- include "cbmp.labels" . | nindent 4 }}
  annotations:
    # After the Deployment it targets (wave 2) exists.
    argocd.argoproj.io/sync-wave: "3"
spec:
  scaleTargetRef:
    apiVersion: apps/v1
    kind: Deployment
    name: {{ .name }}
  minReplicas: {{ .hpa.minReplicas }}
  maxReplicas: {{ .hpa.maxReplicas }}
  metrics:
    - type: Pods
      pods:
        metric:
          name: {{ .hpa.metric }}
        target:
          type: AverageValue
          averageValue: {{ .hpa.targetAverageValue | quote }}
    {{- with .hpa.cpuUtilization }}
    - type: Resource
      resource:
        name: cpu
        target:
          type: Utilization
          averageUtilization: {{ . }}
    {{- end }}
  behavior:
    {{- toYaml .root.Values.autoscalingBehavior | nindent 4 }}
{{- end }}

{{/* PodDisruptionBudget: keep at least one pod during voluntary disruption. */}}
{{- define "cbmp.pdb" -}}
apiVersion: policy/v1
kind: PodDisruptionBudget
metadata:
  name: {{ .name }}
  labels:
    {{- include "cbmp.labels" . | nindent 4 }}
  annotations:
    # After the Deployment it targets (wave 2) exists.
    argocd.argoproj.io/sync-wave: "3"
spec:
  minAvailable: 1
  selector:
    matchLabels:
      {{- include "cbmp.selectorLabels" . | nindent 6 }}
{{- end }}
