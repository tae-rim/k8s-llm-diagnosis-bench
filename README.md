# Issue-Grounded Benchmark for Diagnosing Kubernetes LLM Serving Failures

Artifact for the paper **"Can LLM Agents Diagnose Kubernetes LLM Serving Failures? An Issue-Grounded Benchmark"** (Taerim Kim, Geonmin Kim, Kyungbaek Kim; accepted at ICAIIC 2027).

The benchmark contains 11 failures reproduced from public GitHub issues and one healthy control. Each scenario is stored as a snapshot of the cluster state. Agents investigate a snapshot through read-only `kubectl` commands, so **evaluating an agent needs neither a cluster nor a GPU**.

## Contents

| Path | Content |
|---|---|
| `scenarios/` | Per scenario: ground truth (`meta.json`), fault injection files, and the captured `snapshot/` |
| `agent/run_agent.py`, `agent/sim.py` | Diagnosis agent and snapshot replay |
| `agent/judge.py` | LLM judge for root cause and fix |
| `agent/analyze_results.py`, `agent/process_metrics.py` | Accuracy, statistical tests, and evidence coverage |
| `agent/analyze_agent.py` | Earlier summary of the first four conditions, including the healthy control |
| `results/` | All 648 agent transcripts, judge labels, and summaries |
| `issue-study/` | Codebook, labels, and scripts of the pilot issue study |
| `reproduce.sh`, `base/`, `cluster/`, `tools/` | Reproducing the failures on a local cluster |

## Scenarios

| Paper | Directory | Layer | Source issue | Reproduction |
|---|---|---|---|---|
| F1 | `s01-stale-latest` | L2 | [llm-d#787](https://github.com/llm-d/llm-d/issues/787) | mechanism |
| F2 | `s03-non-root` | L2 | [vllm#31959](https://github.com/vllm-project/vllm/issues/31959) | faithful |
| F3 | `s04-gated-model` | L3 | [llm-d#3130](https://github.com/llm-d/llm-d/issues/3130) | faithful |
| F4 | `s05-rwx-pvc` | L3 | [llm-d#969](https://github.com/llm-d/llm-d/issues/969) | faithful |
| F5 | `s07-router-oom` | L3 | [production-stack#782](https://github.com/vllm-project/production-stack/issues/782) | faithful |
| F6 | `s08-lws-no-gang` | L4 | [lws#167](https://github.com/kubernetes-sigs/lws/issues/167) | mechanism |
| F7 | `s09-lws-invalid-template` | L4 | [lws#1287](https://github.com/kubernetes-sigs/lws/issues/1287) | faithful |
| F8 | `s11-router-metric-rename` | L5 | [production-stack#1140](https://github.com/vllm-project/production-stack/issues/1140) | faithful |
| F9 | `s12-service-env-collision` | L7 | [vllm#5867](https://github.com/vllm-project/vllm/issues/5867) | faithful |
| F10 | `s13-small-shm` | L7 | [vllm#7466](https://github.com/vllm-project/vllm/issues/7466) | faithful |
| F11 | `s15-sigterm-500` | L7 | [vllm#70844](https://github.com/vllm-project/vllm/issues/70844) | faithful |
| C0 | `s00-healthy` | none | - | control |

*Faithful* scenarios show the same cause and error message as the issue. *Mechanism* scenarios trigger the same K8s behavior in a different setup. In `meta.json`, faithful is written as `original`.

## Quick start

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

**Recompute the reported numbers** (no API key needed):

```bash
.venv/bin/python agent/analyze_results.py
.venv/bin/python agent/process_metrics.py   # rewrites results/process_metrics.json
.venv/bin/python make_figures.py            # writes to figures/
```

**Evaluate an agent** (needs `ANTHROPIC_API_KEY`; API usage is billed):

```bash
.venv/bin/python agent/run_agent.py --model anthropic:claude-haiku-5-5 --cond tools --runs 3
.venv/bin/python agent/judge.py results/anthropic_claude-haiku-5-5__tools.jsonl
```

Completed runs are skipped. To run a published model and condition again, first move its file out of `results/` and remove the matching rows from `results/judged.jsonl`. Local models work through Ollama with `--model ollama:<name>`; the analysis scripts cover only the three Claude models.

| `--cond` | Name in the paper |
|---|---|
| `symptom` | Symptom-only |
| `tools` | Tools |
| `tools+verify` | Tools+Verify |
| `tools+tax` | Tools+Taxonomy |
| `tools+taxnoex` | Tools+Definitions |
| `tools+both` | Tools+Both |

## Reproducing the failures on a cluster

This is only needed to capture new snapshots. We used kind v0.33 (K8s v1.37, one control-plane and two worker nodes) in Docker Desktop with 12.5 GB of memory on an Apple M5 laptop, and vLLM CPU v0.34.0 with Qwen2.5-0.5B-Instruct.

```bash
kind create cluster --config cluster/kind.yaml
kubectl apply -f base/vllm.yaml
./reproduce.sh s13-small-shm    # reset, inject, wait, capture
```

`reproduce.sh` **deletes the `llm` namespace of the current kubectl context** and overwrites the scenario's `snapshot/`. Check the context first.

Some scenarios need extra preparation:

- **F1:** the `v0.33.0-arm64` vLLM CPU image must already be on both worker nodes.
- **F5, F8:** the production-stack Helm repository must be added as `vllm`. The router image (`lmcache/lmstack-router`, build of 2026-01-14) is amd64 only; we relabeled it as `local/lmstack-router:0.1.9.dev11-relabel` and loaded it onto `repro-worker`.
- **F6, F7:** LeaderWorkerSet v1.0.0 must be installed.
- The manifests use arm64 images. Other architectures need a different image tag.

## Issue study

`issue-study/data/labels.jsonl` holds the labels of the 251 sampled issues, 229 of which were included, with links to the issues. An LLM assigned these labels following `codebook.md`. They were not checked by independent annotators, so they should not be used as failure statistics. The issue text is not redistributed. `collect.py`, `make_sample.py`, and `fetch_comments.py` collect it from GitHub, but the result can differ from our sample because issues change over time.

```bash
python3 issue-study/analyze.py
```

## Known limitations

- The replay tool splits a command at every `|`, including one inside a quoted `grep` pattern, and then returns an error. This affected 7-10% of commands, depending on the condition. We kept this behavior so that all conditions stay comparable.
- Commands outside the snapshot, such as `exec` or `top`, return an error.
- The judge is an LLM. On 36 answers from the first four conditions, it agreed with our manual grading in 94.4% of cases for the root cause and 88.9% for the fix (`results/judge_agreement.txt`).
- The scenarios cover neither GPU nor multi-node failures, and only Claude models were evaluated.

## Citation

```bibtex
@inproceedings{kim2027k8sllm,
  title     = {Can LLM Agents Diagnose Kubernetes LLM Serving Failures? An Issue-Grounded Benchmark},
  author    = {Kim, Taerim and Kim, Geonmin and Kim, Kyungbaek},
  booktitle = {International Conference on Artificial Intelligence in Information and Communication (ICAIIC)},
  year      = {2027}
}
```

## License

Released under the [MIT License](LICENSE).
