# mixedrule-qa

Code, benchmarks and corpora of the paper

> **Taking the Rule out of the Language Model: Rule-Grounded Evaluation of Mixed Questions in Hybrid
> Retrieval-Augmented Generation over Business Data** — Nhuom Van Tran (FPT University, Ha Noi, Viet Nam) and
> Hai Thanh Nguyen (Can Tho University, Can Tho, Viet Nam). Under review; citation details in `CITATION.cff`.

A *mixed question* applies a quantitative rule from a policy document to aggregates computed from a database. The
paper shows that hybrid RAG fails on them because the text-to-SQL component never sees the rule and the comparison is
left to the language model, and proposes a **rule module** (extractor → validator → planner → evaluator) that reads the
rule into a small schema (Rule IR) and computes the quantities, the comparison and the verdict in code. Everything runs
on one consumer GPU (NVIDIA RTX 5080, 16 GB) with open-weight models (Qwen2.5-7B / 14B, Qwen2.5-Coder-7B, BGE-M3).

The hybrid RAG baseline (router + QLoRA text-to-SQL + dense retrieval + forecasting tool) is the system of our earlier
paper *AgriPrice-RAG* (TAIMMA 2027); its code is included here unchanged apart from the rule module, and its own
repository is <https://github.com/TranNhuomedu/agriprice-rag> (tag `v1.0-paper1`).

## What is in the repository

| Path | Content |
|---|---|
| `agrisme_open/` | all code (one Python package; every script is run as `python -m agrisme_open.<name>`): pipeline, rule module (`rules.py`, `rule_detect.py`), benchmark generator (`build_mixedrule_qa.py`, `build_oot.py`), scorer, statistics (`stats.py`, `cluster_stats.py`, `answer_audit.py`), independent oracle (`oracle_check.py`), independent-implementation export/compare (`indep_semantics.py`), user-study tools |
| `benchmark/` | **MixedRule-QA**: Viet Nam and Kenya, development and test; extended rules, Vietnamese, the two independent sets, the out-of-template sets; and AgriPrice-QA. Every item carries its executed ground truth, reference IR and reference SQL |
| `docs/`, `docs_ken/`, `docs_ext/`, `docs_vi/` | policy corpora written by the authors (Viet Nam, Kenya, extended rule set, Vietnamese) with their `rules.json` (the Rule IR reference) |
| `docs_human/`, `docs_human2/` | the two **independent** policy texts written by people outside the team, used only as test sets |
| `docs_human_meta/` | the instructions those authors received and their verification sheets |
| `docs_indep/` | materials for the independent re-implementation of the rule semantics (Definition 3) and for the user study |
| `data/sft/` | the 603 question–SQL training pairs of the text-to-SQL model and its held-out families; `data/sft_leak*/` the leakage controls |
| `data/sft_extract/` | the 318 passage–IR pairs of the fine-tuned extractor (control viii) |
| `run_paper2_*.bat` | the exact Windows scripts that produced the reported runs, one per experiment round |
| `release_assets/` | the raw result folders of every reported run (`paper2_results_all.zip`), the benchmarks and corpora as one archive, and the two WFP extracts |

Not in the repository (large or generated; see below for how to rebuild them): the price databases (`data/*.db`), the
fine-tuned adapters (`models/`) and the result folders (`results/`). The per-question prediction files, traces and
`summary.json` of every configuration and seed reported in the paper (184 result folders) are in
`release_assets/paper2_results_all.zip` (22 MB, 916 files); `release_assets/` also holds the benchmarks and corpora as
a single archive (`paper2_benchmarks_and_corpora.zip`) and the two WFP CSV extracts used (`wfp_raw_extracts.zip`),
frozen as downloaded since the live HDX files change. Release `v1.0`
(<https://github.com/TranNhuomedu/mixedrule-qa/releases/tag/v1.0>) is the revision the paper reports; `stats.py`,
`cluster_stats.py` and `answer_audit.py` regenerate every table from the prediction files. The WFP data are downloaded from the Humanitarian Data Exchange;
the models are trained in minutes with the scripts here.

## Setup (Windows or Linux)

```bash
git clone https://github.com/TranNhuomedu/mixedrule-qa.git
cd mixedrule-qa
python -m venv .venv && .venv\Scripts\activate        # Linux: source .venv/bin/activate
pip install torch --index-url https://download.pytorch.org/whl/cu128   # pick the wheel for your CUDA
pip install -r requirements.txt
```

### 1. Data (open, CC BY)

Download `wfp_food_prices_vnm.csv` from <https://data.humdata.org/dataset/wfp-food-prices-for-viet-nam> (and
`wfp_food_prices_ken.csv` from <https://data.humdata.org/dataset/wfp-food-prices-for-kenya> for the second domain) into
`data/raw/`, then build the SQLite stores; `--eval_db` is the copy with the last month withheld that every experiment uses:

```bash
python -m agrisme_open.prepare_data --csv data/raw/wfp_food_prices_vnm.csv --db data/agriprice.db --eval_db data/agriprice_eval.db
python -m agrisme_open.prepare_data --csv data/raw/wfp_food_prices_ken.csv --country ken --one-unit --db data/agriprice_ken.db --eval_db data/agriprice_ken_eval.db
```

### 2. Models

The LLM backend is chosen with environment variables: `LLM_BACKEND=hf` loads a Hugging Face model locally in 4-bit
(`LLM_MODEL=Qwen/Qwen2.5-7B-Instruct`); the default backend talks to any OpenAI-compatible local server (Ollama, vLLM).

Fine-tune the text-to-SQL model (the baseline's; about 7 minutes and under 10 GB of VRAM on an RTX 5080):

```bash
python -m agrisme_open.make_sft_data --db data/agriprice_eval.db --out data/sft            # template-generated question–SQL pairs
python -m agrisme_open.train_text2sql --base Qwen/Qwen2.5-Coder-7B-Instruct --data data/sft --out models/t2sql-7b-qlora --merge
python -m agrisme_open.eval_text2sql --split data/sft/dev.jsonl --tag ft                    # execution accuracy
```

Fine-tune the rule extractor (control viii; about 10 minutes):

```bash
python -m agrisme_open.make_extractor_sft --out data/sft_extract --variants 6 --paraphrase 4 --seed 18
python -m agrisme_open.train_text2sql --base Qwen/Qwen2.5-7B-Instruct --data data/sft_extract --out models/extract-7b-qlora --epochs 3
```

### 3. Benchmarks and experiments

```bash
python -m agrisme_open.build_benchmark --db data/agriprice.db --out benchmark/agriprice_qa.jsonl      # AgriPrice-QA (the baseline's own benchmark)
python -m agrisme_open.build_mixedrule_qa --db data/agriprice_eval.db --rules docs/rules.json --out benchmark/mixedrule_qa.jsonl   # MixedRule-QA
python -m agrisme_open.oracle_check --bench benchmark/mixedrule_qa_v4.jsonl --db data/agriprice_eval.db   # independent pandas oracle

# baseline: all configurations on AgriPrice-QA
LLM_BACKEND=hf LLM_MODEL=Qwen/Qwen2.5-7B-Instruct SQL_MODEL=models/t2sql-7b-qlora \
python -m agrisme_open.run_experiments --modes llm_only text_rag sql_rag hybrid hybrid_norouter --out results/qwen7b_ft

# hybrid RAG vs. hybrid + rule module on MixedRule-QA (RULE_SOURCE=table|llm, RULE_DETECT=dense, RULE_DIRECT=1, ...)
RULE_SOURCE=llm python -m agrisme_open.run_experiments --bench benchmark/mixedrule_qa_v4_test.jsonl --modes hybrid hybrid_rules --out results/mixedrule4_test
```

The `run_paper2_round*.bat` scripts list, round by round, every command and environment setting behind the tables of
the paper (independent sets, strip-title ablation, Vietnamese validator patterns, 14B baselines, fine-tuned extractor).
`rescore_all.py` re-scores existing prediction files with the current scorer; `stats.py` and `cluster_stats.py`
compute the bootstrap and McNemar statistics.

### 4. Dashboard

```bash
streamlit run agrisme_open/app.py
```

## Reproducibility notes

- Decoding is greedy (temperature 0) unless `--seed`/`--temperature` are given; 4-bit inference can differ in the last
  digit between GPUs and library versions.
- Ground truth of every benchmark item is computed by reference SQL (AgriPrice-QA) or by the planner **and** an
  independent pandas oracle (MixedRule-QA); `check_bench.py` and `oracle_check.py` re-verify a benchmark file.
- The two independent rule sets (`docs_human`, `docs_human2`) must not be used for any development; the paper reports
  them as test sets only.

## Licence

Code: MIT (see `LICENSE`). Corpora and benchmarks in this repository: CC BY 4.0. The WFP price data are published by
the World Food Programme under CC BY and are not redistributed here.
