# Guarded retrieval-augmented planning for 45 nm TCAD calibration: code and records

Companion material for the paper *Evaluating Guarded Retrieval-Augmented Planning for 45 nm TCAD
Calibration with CMOS Circuit Transfer* (IEEE Access, under review).

This repository holds the code and records of the study. **Not included**, because they are licensed:
Synopsys Sentaurus manuals and examples (the retrieval corpus and its SQLite index), Sentaurus simulation
decks and templates derived from vendor examples (see "Simulation decks"), and the Cadence GPDK045 models and raw reference curves.
These, and the generated TDR structures, logs and current files, can be requested from the corresponding
author, subject to institutional and licence restrictions.

## Contents

| Folder | What it holds | Paper section |
|---|---|---|
| `code/validators/` | `proposal_validator.py` (initial), `proposal_validator_v2.py` (hardened, frozen for the 90-case suite), `validator_v3.py` (coupled rules and value-grounding check), `heldout_validator.py` (90-case suite generator and runner) | Held-out benchmark and validator test suite |
| `code/planning/` | Prompt (`qwen_request.py`), retrieval index builders and retrievers, first benchmark (`planning_benchmark.py`, `planning_summary.py`), 24-case suite (`validator_benchmark.py`), second benchmark (`planning_hard.py`), embeddings (`embed_all.py`), closed loop with random, Sobol and Bayesian baselines (`closed_loop.py`), loop statistics and figure, hybrid searches (`hybrid.py`, `hybrid2.py`) | Planning sections and closed loop |
| `code/device/` | Shared metric extractor (`compare_tcad_gpdk45.py`), LEVEL-1 card generator, mesh studies, re-calibration, full-curve, temperature/supply, corner and sensitivity scripts, virtual-source fit (`vsfit.py`) and Verilog-A model (`vs.va`), circuit comparison, round-trip checks | Device, interface and circuit sections |
| `config/` | Parameter limits used by the validator, calibration targets, device request | all |
| `data/benchmark1_planning/` | `runs.jsonl`: the 96 reported runs (12 requests, 4 retrieval conditions, 2 seeds). Files marked `INVALID_harness_bug` and `SUPERSEDED_identical_retrieval` are the earlier failed attempts described in the paper, kept for transparency | Table "Held-out planning benchmark" |
| `data/validator_suite_24/` | The 24 constructed cases and results for the initial and hardened validators | 24-case suite |
| `data/validator_suite_90/` | The 90-case suite (60 invalid, 30 valid) and results with and without the coupled rules | Table "Invalid proposals accepted" |
| `data/benchmark2_planning/` | `project_notes.json` (the eight test notes, ids 7001 to 7008), `requests.json` (all generated requests; the 31 used with the model are listed in `planning_hard.py`, `LLM_SUBSET`), `retrieval.json` (72 queries), `runs.jsonl` (124 runs, Qwen 14B), `runs_32b.jsonl` (the same 124 prompts, Qwen 32B) | Retrieval and second-benchmark tables |
| `data/closed_loop/` | `closed_loop.jsonl` (every simulated point of every method and seed), `attempts_*.jsonl` (every Qwen proposal, accepted or rejected, with validator messages) | Closed-loop table and figure |
| `data/closed_loop/additional_models/` | Qwen 32B (`*_32b*`), DeepSeek-Coder-V2 16B (`*_dsv2*`, NMOS only, stopped by the authors), first hybrid (`closed_loop_hybrid.jsonl`) and paired hybrids (`closed_loop_hybrid2.jsonl`) | Supplementary Table S7 |
| `data/arsenic_check/` | Arsenic under the NMOS gate: one row per NMOS run (454), the analysis script, and the metrics and dopant cuts of every run (`data.zip`) | Paragraph "Arsenic under the NMOS gate" |
| `data/device/` | Extracted metrics behind the device tables, virtual-source fit parameters, temperature sweep metrics | Device tables |

Each LLM record stores the model name and digest, decoding settings, seed, the ids of the retrieved
passages, a SHA-256 hash of the full prompt, the raw proposal and every validator decision. Retrieved
passage text is not stored, because it comes from licensed manuals.

## Where to find each item

| Item | Location |
|---|---|
| Proposal schema and prompt | `code/planning/qwen_request.py`, `code/planning/planning_hard.py`, `code/planning/closed_loop.py` |
| Validation rules | `code/validators/`, limits in `config/` |
| Benchmark requests | `data/benchmark2_planning/requests.json`, `code/planning/planning_benchmark.py` |
| Retrieval configuration | `code/planning/retrieve_rag.py`, `retrieve_vector_rag.py`, `embed_all.py`, `planning_hard.py` |
| Random seeds | `seed` field of every record in `data/` |
| Parameter search records | `data/closed_loop/` |
| Extraction scripts | `code/device/compare_tcad_gpdk45.py`, `code/device/tcadlib.py` |
| Compact-model generation | `code/device/generate_calibrated_scs.py`, `code/device/vsfit.py`, `code/device/vs.va` |

## Settings used in the paper

* Main model: Qwen2.5-Coder-14B through Ollama, CPU only (`num_gpu 0`), temperature 0.1, context 8192 tokens,
  seeds as recorded in each file.
* Retrieval: SQLite FTS5/BM25; dense retrieval with `nomic-embed-text`; reciprocal-rank fusion; top three
  passages of at most 1,200 characters.
* Simulators: Synopsys Sentaurus T-2022.03-SP2, Cadence Spectre 21.1, GPDK045 rev. 4.0, TT corner, 27 °C, 1.1 V.
* Closed loop: three free parameters (channel or well doping 1–5e18 cm^-3, oxidation 0.05–1.0 min, spacer
  10–30 nm), ten simulations per run, score = largest error divided by its limit (pass if at most 1).

## Running the code

The scripts were run on one workstation and contain absolute paths. Before running, edit the path
constants at the top of `code/device/tcadlib.py`, `code/planning/planning_hard.py`,
`code/validators/validator_v3.py` and `code/validators/heldout_validator.py`, and the tool set-up commands
(`synopsys.cshrc`, the Spectre set-up and the GPDK045 include path) to match your installation.
Python 3.12 with NumPy and SciPy is required; the planning scripts also need a local Ollama server.

Typical order:
1. Build the retrieval index from your own licensed documentation (`build_local_rag.py`, `embed_all.py`).
2. Validator suites: `python3 validator_benchmark.py`, `python3 heldout_validator.py`.
3. Planning benchmarks: `python3 planning_benchmark.py`, `python3 planning_hard.py retrieval`,
   `python3 planning_hard.py llm 1`.
4. Closed loop: `python3 closed_loop.py baselines` (random, Sobol, Bayesian) and `python3 closed_loop.py llm`.
5. Device and circuit scripts in `code/device/` (need Sentaurus and Spectre).

The records in `data/` can be analysed without any licensed tool.

## Simulation decks

The Sentaurus decks were adapted from the `SimpleMOS` example installed with Sentaurus T-2022.03-SP2, so they are
not distributed here. `tcadlib.py` and `full_curve_validation.py` fill deck templates that you supply. Put them in
`code/device/local_decks/` or set `TCAD_DECK_DIR` to their folder. Fields are written `[[NAME]]`; the names are the
keyword arguments of the `fill(...)` calls in `tcadlib.py` and the dictionary `v` in `make_deck`.

| Template | Purpose |
|---|---|
| `sprocess.tpl` | Process flow |
| `anneal_1s1000.tpl`, `anneal_rta900.tpl` | The two anneals |
| `tilt.tpl`, `halo.tpl`, `native_oxide.tpl` | Optional implant tilt, halo implant and native-layer setting |
| `sdevice_idvg.tpl` | Gate-voltage sweep |
| `full_curve_solve.tpl` | Solve section for the full-curve runs |

The other device scripts read the project's own template folder, which is not included either. The process settings are
listed in the paper.

## Notes

* `planning_hard.py` treats an exception raised by the validator on a malformed field as a rejection.
  No run of the 14B model raised one; answers of the 32B model with a list as template name did.
* Requests, project notes and the 90 validator cases were written with an AI assistant, as stated in the
  paper; they are not an independent test set.

## Licence

Code (`code/`): MIT, see `LICENSE`. Data, configuration and documentation: CC BY 4.0, see `LICENSE-DATA.md`.

## Citation

See `CITATION.cff`. Archived on Zenodo; the DOI is shown on the record page.
