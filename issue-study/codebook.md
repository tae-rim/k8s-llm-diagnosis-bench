# Codebook: Kubernetes LLM serving failures

English translation of the codebook used for labeling. Each issue receives one label per dimension, for its main failure.

## Inclusion

| Code | Criterion |
|---|---|
| include | A failure that occurred while deploying or operating LLM serving on K8s or in containers, whatever the root-cause layer |
| `X1` | No K8s or container deployment context (e.g., local installation) |
| `X2` | Feature request or question without a failure report |
| `X3` | Too little information to judge the failure |

GPU Operator issues are included even without a mention of LLMs if they report a GPU infrastructure failure.

## Root-cause layer

| Code | Layer | Definition |
|---|---|---|
| L1 | GPU infrastructure | Driver, container toolkit or runtime setup, device plugin, NFD, MIG, GPU hardware |
| L2 | Container image / build | CUDA library paths in the image, GPU architecture builds, package dependencies |
| L3 | Deployment configuration | Helm charts, manifests, values, secrets, example and guide documents |
| L4 | Workload orchestration | Scheduling, gang scheduling, group lifecycle, probes, rolling updates, controller logic |
| L5 | Serving control plane | Router, service discovery, metrics and dashboards, autoscaling |
| L6 | Distributed communication | Multi-node RDMA/NCCL/NVSHMEM, Ray placement |
| L7 | Engine | Caused by the inference engine (vLLM, TRT-LLM, ...); a subtype is required |
| LU | Unknown | Cause never identified (mostly unresolved issues) |

L7 subtypes:
- `boundary`: engine-K8s boundary, e.g., health/readiness semantics, shutdown and signal handling, startup time vs. probes, memory settings (/dev/shm), GPU detection (environment variables, MIG), metric exposure
- `internal`: a bug in the engine's own logic that was observed in a K8s environment

## Symptom (what the user first observed)

| Code | Symptom |
|---|---|
| S1 | Installation or deployment fails (Helm, CRD, rendering errors) |
| S2 | Scheduling fails (stays Pending) |
| S3 | Startup fails (CrashLoopBackOff, never Ready, stuck in init) |
| S4 | Crash or restart while running |
| S5 | Hang (unresponsive or failing health checks while the process is alive) |
| S6 | Request errors (5xx, wrong routing, failed requests) |
| S7 | Silent failure (wrong result, setting not applied, or empty dashboard without an error) |
| S8 | Performance degradation (latency, throughput) |

## Trigger

| Code | Trigger |
|---|---|
| T1 | Version upgrade (engine, image, chart, driver, K8s) |
| T2 | New hardware, OS, or platform |
| T3 | First installation or setup |
| T4 | Operation (scaling, rolling update, restart, node change) |
| T5 | Specific request or load |
| T0 | Unknown |

## Resolution (judged from the content, not from the GitHub status)

| Code | Outcome |
|---|---|
| R1 | Fixed by the project (merged PR or release, including charts, manifests, and examples) |
| R2 | Solved by a user configuration change, or documentation only |
| R3 | Solved by updating an upstream dependency |
| R4 | Workaround only |
| R5 | Unresolved or abandoned |
| R6 | Not a bug (user mistake, hardware fault, duplicate) |
