@echo off
REM ==========================================================================
REM  Paper 2 - round 18: a FINE-TUNED rule extractor (supervisor's recommendation). Needs agrisme_open_paper2_v26.zip.
REM   18a  training pairs from the authors' corpora only (docs, docs_ken, docs_ext): originals, rewritten variants and
REM        LLM paraphrases in English and Vietnamese (numbers preserved). docs_vi, docs_human, docs_human2 are NEVER used.
REM   18b  QLoRA on Qwen2.5-7B-Instruct (same recipe as the text-to-SQL model), ~20 min.
REM   18c  extraction benchmarks with the adapter (held-out: Vietnamese corpus, both independent sets; in-distribution
REM        sanity: Viet Nam dev), raw and validated.
REM   18d  end-to-end extracted-IR pipeline with the adapter used ONLY for extraction (router and generator unchanged):
REM        Viet Nam test, Kenya test, Vietnamese corpus, both independent sets (table detector), ~3 h.
REM  Every step is skipped when its output exists.
REM ==========================================================================
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\activate.bat" call ".venv\Scripts\activate.bat"
set PYTHONUTF8=1
set LLM_BACKEND=hf
set LLM_MODEL=Qwen/Qwen2.5-7B-Instruct
set SQL_MODEL=models\t2sql-7b-leak5-merged
set RULE_SOURCE=llm
set RULE_DETECT=
set RULE_TAU=0.575
set AGRI_DOMAIN=vnm
set EXTRACT_ADAPTER=

if not exist "agrisme_open\make_extractor_sft.py" (
  echo [ERROR] round-18 code not found. Unzip agrisme_open_paper2_v26.zip over the project first.
  goto :end
)

echo ===== 18a: training pairs =====
if not exist "data\sft_extract\train.jsonl" (
  python -m agrisme_open.make_extractor_sft --out data\sft_extract --variants 6 --paraphrase 4 --seed 18 > results\sft_extract_log.txt
  if errorlevel 1 goto :fail
)
type results\sft_extract_log.txt

echo ===== 18b: QLoRA =====
if not exist "models\extract-7b-qlora\adapter_config.json" (
  python -m agrisme_open.train_text2sql --base Qwen/Qwen2.5-7B-Instruct --data data\sft_extract --out models\extract-7b-qlora --epochs 3 --max_len 1536 --bs 2 --grad_accum 8
  if errorlevel 1 goto :fail
)
set EXTRACT_ADAPTER=models\extract-7b-qlora

echo ===== 18c: extraction benchmarks with the fine-tuned extractor =====
if not exist "results\rule_ir_vi_ft\summary.json" python -m agrisme_open.eval_rule_ir --bench benchmark\mixedrule_vi.jsonl --rules docs_vi\rules.json --docs docs_vi --out results\rule_ir_vi_ft
if not exist "results\rule_ir_human_ft\summary.json" python -m agrisme_open.eval_rule_ir --bench benchmark\mixedrule_human.jsonl --rules docs_human\rules.json --docs docs_human --out results\rule_ir_human_ft
if not exist "results\rule_ir_human2_ft\summary.json" python -m agrisme_open.eval_rule_ir --bench benchmark\balanced_human2.jsonl --rules docs_human2\rules.json --docs docs_human2 --out results\rule_ir_human2_ft
if not exist "results\rule_ir4_ft\summary.json" python -m agrisme_open.eval_rule_ir --bench benchmark\mixedrule_qa_v4.jsonl --out results\rule_ir4_ft

echo ===== 18d: end to end, extracted IR, adapter for extraction only =====
if not exist "results\mixedrule4_test_ft_llmrule\summary.json" (
  python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_v4_test.jsonl --modes hybrid_rules --out results\mixedrule4_test_ft_llmrule --no-judge
  if errorlevel 1 goto :fail
)
set AGRI_DOMAIN=ken
if not exist "results\ken_test_ft_llmrule\summary.json" (
  python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_ken_v2_test.jsonl --db data\agriprice_ken_eval.db --docs docs_ken --modes hybrid_rules --out results\ken_test_ft_llmrule --no-judge
  if errorlevel 1 goto :fail
)
set AGRI_DOMAIN=vnm
if not exist "results\vi_ft_llmrule\summary.json" (
  python -m agrisme_open.run_experiments --bench benchmark\mixedrule_vi.jsonl --docs docs_vi --modes hybrid_rules --out results\vi_ft_llmrule --no-judge
  if errorlevel 1 goto :fail
)
if not exist "results\human_ft_llmrule\summary.json" (
  python -m agrisme_open.run_experiments --bench benchmark\mixedrule_human.jsonl --docs docs_human --modes hybrid_rules --out results\human_ft_llmrule --no-judge
  if errorlevel 1 goto :fail
)
if not exist "results\human2_ft_llmrule\summary.json" (
  python -m agrisme_open.run_experiments --bench benchmark\balanced_human2.jsonl --docs docs_human2 --modes hybrid_rules --out results\human2_ft_llmrule --no-judge
  if errorlevel 1 goto :fail
)
set RULE_DETECT=dense
if not exist "results\human2_ft_dense_llmrule\summary.json" (
  python -m agrisme_open.run_experiments --bench benchmark\balanced_human2.jsonl --docs docs_human2 --modes hybrid_rules --out results\human2_ft_dense_llmrule --no-judge
  if errorlevel 1 goto :fail
)
set RULE_DETECT=
set EXTRACT_ADAPTER=

echo ===== Packing =====
powershell -NoProfile -Command "$p = Get-ChildItem results -Directory | Where-Object { $_.Name -like '*_ft' -or $_.Name -like '*_ft_*' } | ForEach-Object { $_.FullName }; $f = @('results\sft_extract_log.txt','data\sft_extract\stats.json','data\sft_extract\train.jsonl','data\sft_extract\dev.jsonl','models\extract-7b-qlora\train_stats.json') | Where-Object { Test-Path $_ }; Compress-Archive -Force -Path ($p + $f) -DestinationPath results\paper2_results_v18.zip"
echo DONE. Send ONE file: results\paper2_results_v18.zip
goto :end

:fail
echo.
echo [FAILED] see the error above. Fix it and run this script again - finished steps are skipped.

:end
endlocal
pause
