# ple-harness

A verification-first autonomous agent harness for **Physical-Engineering's Last Exam (PLE)**, built for the Kaggle competition *Google - Agent Harness on Physical-Engineering's Last Exam*.

PLE is a benchmark of 85 expert-reviewed, long-horizon engineering tasks across structural, civil, electrical and mechanical engineering ([ple-bench.com](https://ple-bench.com/)). Each task hands the agent a messy project folder (drawings, specs, spreadsheets, soil borings, IFC/CAD files) and asks for a deliverable a licensed reviewer could stamp: a calculation memo, a spreadsheet, a clash-free IFC4 model, a lifecycle cost study.

> **Headline finding:** _TBD. Fill in after the ablations in `docs/EXPERIMENTS.md` are complete. State it in one sentence, with the dev-set numbers behind it._

## The idea

Frontier models do well on isolated engineering questions and stall on real project folders. The failures are specific and repeatable: misread drawing callouts, the wrong code clause, dropped unit conversions, and quitting early. This harness is built around those failures:

1. Read the whole project and turn the task prompt into an explicit **output contract** (required files, units, constraints).
2. Do the work with engineering-grade tools (drawing readers, unit-safe calculators, IFC/XLSX builders) instead of free-form text.
3. **Verify before finishing**: recompute numbers independently, validate geometry, and grade the result against a rubric in a fresh context.
4. Never stop early and never time out silently: a **done gate** blocks `done` until the contract is met, and a **watchdog** guarantees a `done` frame with best-so-far deliverables before the time limit.
5. Spend compute where it pays: a **compute controller** scales effort and retries per task, because Stage 2 ranks on the score-vs-cost Pareto frontier.

## Architecture

```
Evaluator ──(WebSocket: task prompt + project folder)──► serve.py ──► harness.py
 ▼
 INTAKE    Project indexer · Output contract · Discipline router
 ▼
 CONTROL   Planner · Context manager · Compute controller  ◄──┐
 ▼                                                            │
 TOOLS     Drawing readers · Calc and solvers · File builders │ failed check:
 ▼                                                            │ revise
 VERIFY    Numeric checks · Geometry checks · Rubric critic ──┘
 ▼
 GATE      Done gate + watchdog (never exit without `done` or `error`)
 ▼
 Deliverables on disk ──► `done` frame to the evaluator
```

The figure used in the Writeup lives at `docs/figures/architecture.svg`.

| Layer | Module | Job |
|---|---|---|
| Intake | Project indexer | Inventory every file; parse PDFs, DXF, IFC, XLSX into structured records |
| Intake | Output contract | Extract required deliverables, filenames, units and constraints from the prompt |
| Intake | Discipline router | Pick the structural, civil, electrical or mechanical playbook |
| Control | Planner | Split the task into work items; re-plan when checks fail |
| Control | Context manager | Persist a notes file and compact context across a multi-hour run |
| Control | Compute controller | Choose effort, retries and parallel verification attempts per work item |
| Tools | Drawing readers | Text layer plus vision crops of callouts; cross-check both reads |
| Tools | Calc and solvers | Unit-safe formulas and solver templates; every value carries provenance |
| Tools | File builders | Write and validate IFC4, XLSX and memo deliverables |
| Verify | Numeric checks | Unit and dimension checks, independent recomputation, provenance audit |
| Verify | Geometry checks | IFC schema validation, clash detection, grid alignment |
| Verify | Rubric critic | Judge-style scoring in a fresh context; lists concrete defects |
| Gate | Done gate and watchdog | Block early stops; send `done` before the time limit |

## How a task runs

1. `serve.py` accepts the task over WebSocket and starts `harness.py`.
2. The harness indexes the project, builds the output contract and loads the discipline playbook.
3. The planner produces work items. For each item the agent runs a tool loop inside the sandbox and writes a checkpoint of the deliverables to disk.
4. The verification layer checks the checkpoint. Failures go back to the planner with specific defects.
5. The done gate decides: finalize, revise, or stop because the budget is spent or scores have plateaued.
6. The watchdog sends `done` (or `error`) in every case, including crashes and low time.

## Repository layout

The competition template decides the exact top-level files. Treat this as the intended shape and keep the template's files intact.

```
.
├── submission.yaml        # model_api: one of the google-cloud/* ids (required)
├── serve.py               # WebSocket entrypoint (required)
├── harness.py             # agent entrypoint (required)
├── LICENSE                # Apache-2.0 or MIT (required)
├── pyproject.toml, uv.lock
├── harness/
│   ├── intake/            # indexer, contract, router
│   ├── control/           # planner, context, compute
│   ├── tools/             # readers, calc, builders, sandbox
│   ├── verify/            # numeric, geometry, critic, provenance, gate
│   ├── playbooks/         # structural.md, civil.md, electrical.md, mechanical.md
│   └── llm.py             # provider-agnostic client over the injected proxy URLs
├── eval/                  # run.py comes from the kit; our analysis scripts sit beside it
├── artifacts/             # unpacked dev outputs from eval/run.py (committed)
├── docs/                  # HANDOFF.md, EXPERIMENTS.md, PROTOCOL.md, figures/
└── tests/
```

## Quickstart

Run these from a checkout of [google-research/ple](https://github.com/google-research/ple), pointing at this repo. Replace `../ple-harness` with the path to your clone.

```bash
# 1. Install dependencies in this repo
cd ../ple-harness && uv sync && cd -

# 2. Validate the submission layout and config
uv run python -m kit check ../ple-harness

# 3. Generate dev outputs on the 29 public dev tasks
uv run python eval/run.py ../ple-harness

# 4. Validate the generated artifacts/ directory
uv run python -m kit artifacts ../ple-harness
```

Commit code, `submission.yaml` and `artifacts/` together:

```bash
git add -A && git commit -m "PLE harness submission"
git rev-parse HEAD   # the 40-character SHA goes at the top of the Writeup
```

## Configuration

**`submission.yaml`** sets `model_api` to one of the sponsored models. Stage 2 uses only this model.

| `model_api` | Family |
|---|---|
| `google-cloud/gemini-4-carbon`, `gemini-4-neon`, `gemini-4-hydrogen`, `gemini-4-argon` | Gemini |
| `google-cloud/gemini-3.8-flash`, `gemini-3.1-pro-preview` | Gemini |
| `google-cloud/gemma-4-26b` | Gemma (open weight) |
| `google-cloud/claude-opus-5-5` | Claude |
| `google-cloud/gpt-oss-120b` | Open weight |
| `google-cloud/glm-5.2` | GLM (open weight) |
| `google-cloud/llama-4-maverick` | Llama (open weight) |

The list can change during the competition. Check the [competition guide](https://ple-bench.com/competition/guide) before the final commit.

**Environment.** In Stage 2 the evaluator injects the model endpoint through `MODEL_BASE_URL` / `OPENAI_BASE_URL`, `ANTHROPIC_BASE_URL` and `GOOGLE_GEMINI_BASE_URL`. Custom API keys, external model servers and web search are blocked. The harness must read endpoints from these variables and never hard-code a provider.

**Local development** can use any self-hosted open-weight model or personal API key, with no Google Cloud billing. Set `JUDGE_MODEL` if you grade dev runs with a local judge, and record which model and judge produced every reported number. Organizers re-score `artifacts/` with the official judge.

## Constraints the harness is built around

| Constraint | Value |
|---|---|
| Install | Once, in a `debian:bookworm` build container; 30 min timeout; `/opt/harness` at most 2 GiB compressed |
| Smoke test | `serve` binds `0.0.0.0:$PORT` within 120 s, writes a test file, sends `done` |
| Runtime per task | 2 CPUs, 4 GB RAM, read-only `/opt/harness`, writable 1 GB `/tmp` and `$HOME`, 6-hour limit |
| Network | No web search, no custom keys, no external model servers |
| `artifacts/` | Unpacked directory, at most 512 MiB and 10,000 files, no Git LFS, no symlinks |
| Scoring | Verification scripts plus an LLM judge (Claude Opus 5.5), 0.0 to 1.0; no `done` or `error` frame means 0.0 |
| Stage 2 ranking | Mean of 3 runs over 56 hidden tasks, on the score-vs-cost Pareto frontier; minimum mean 0.138 |
| Integrity | Hard-coded outputs or failed reproducibility checks are disqualified |

## Results

_To be filled in from committed artifacts only. Do not report a number that `artifacts/` does not reproduce._

| Config | Model | Judge | Dev score (29 tasks) | Mean cost / task | Mean runtime |
|---|---|---|---|---|---|
| Baseline | TBD | TBD | TBD | TBD | TBD |
| Full harness | TBD | TBD | TBD | TBD | TBD |

Ablations, the cross-model comparison, the score-vs-cost plot and the failure breakdown are in `docs/EXPERIMENTS.md`.

## Building this repo with an agent

Start with [`docs/HANDOFF.md`](docs/HANDOFF.md). It holds the full spec, unknowns to resolve first, phased plan and definition of done.

## License

Apache-2.0 or MIT, as required by the competition. Confirm the choice and commit the `LICENSE` file before submitting.

## Citation

If you use the PLE benchmark in your research, please cite:

```bibtex
@misc{han2026ple,
  title         = {{PLE}: Physical-Engineering's Last Exam},
  author        = {Rujun Han and Yufan Zhuang and Arijit Ray and Han Yu and
                   Zhongying CuiZhu and George Lee and Yifei Ming and Binz Roy and
                   Varun Sakalkar and Vishy Tirumalashetty and Burak Gokturk and
                   Tomas Pfister and Chen-Yu Lee},
  year          = {2026},
  eprint        = {2610.30537},
  archivePrefix = {arXiv},
  primaryClass  = {cs.AI},
  url           = {https://arxiv.org/abs/2610.30537}
}
```