@echo off
REM ==========================================================================
REM  Paper 2 - round 17: the three experiments the reviewer asked for. Needs agrisme_open_paper2_v25.zip.
REM   17a  "strip title" ablation: the extractor inside the pipeline reads the chunk WITHOUT its document-title prefix
REM        (RULE_STRIP_TITLE=1), Viet Nam development and test sets, extracted IR.            ~40 min
REM   17b  Vietnamese validator patterns (VALIDATE_VI=1): extraction + extracted-IR pipeline on the Vietnamese corpus
REM        and on both independent sets (before = the existing runs; after = these).               ~1.5 h
REM   17c  planning baselines at 14B: decomposed text-to-SQL and Program-of-Thought with Qwen2.5-14B-Instruct on the
REM        Viet Nam development set (the 14B model exceeds the 16-GB GPU with the text-to-SQL model and runs partly
REM        from host memory: expect 4-8 h; run overnight; latency is not comparable and is not reported).
REM  Every step is skipped when its results folder exists, so the script can be re-run after a failure.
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

if not exist "agrisme_open\rescore_all.py" (
  echo [ERROR] round-17 code not found. Unzip agrisme_open_paper2_v25.zip over the project first.
  goto :end
)

echo ===== 17a: strip-title ablation (extracted IR, Viet Nam dev and test) =====
set RULE_STRIP_TITLE=1
if not exist "results\mixedrule4_qwen7b_llmrule_striptitle\summary.json" (
  python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_v4.jsonl --modes hybrid_rules --out results\mixedrule4_qwen7b_llmrule_striptitle --no-judge
  if errorlevel 1 goto :fail
)
if not exist "results\mixedrule4_test_qwen7b_llmrule_striptitle\summary.json" (
  python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_v4_test.jsonl --modes hybrid_rules --out results\mixedrule4_test_qwen7b_llmrule_striptitle --no-judge
  if errorlevel 1 goto :fail
)
set RULE_STRIP_TITLE=

echo ===== 17b: Vietnamese validator patterns =====
set VALIDATE_VI=1
if not exist "results\rule_ir_vi_qwen7b_vivalidator\summary.json" (
  python -m agrisme_open.eval_rule_ir --bench benchmark\mixedrule_vi.jsonl --rules docs_vi\rules.json --docs docs_vi --out results\rule_ir_vi_qwen7b_vivalidator
  if errorlevel 1 goto :fail
)
if not exist "results\vi_qwen7b_llmrule_vivalidator\summary.json" (
  python -m agrisme_open.run_experiments --bench benchmark\mixedrule_vi.jsonl --docs docs_vi --modes hybrid_rules --out results\vi_qwen7b_llmrule_vivalidator --no-judge
  if errorlevel 1 goto :fail
)
if not exist "results\rule_ir_human_qwen7b_vivalidator\summary.json" (
  python -m agrisme_open.eval_rule_ir --bench benchmark\mixedrule_human.jsonl --rules docs_human\rules.json --docs docs_human --out results\rule_ir_human_qwen7b_vivalidator
  if errorlevel 1 goto :fail
)
if not exist "results\human_qwen7b_llmrule_vivalidator\summary.json" (
  python -m agrisme_open.run_experiments --bench benchmark\mixedrule_human.jsonl --docs docs_human --modes hybrid_rules --out results\human_qwen7b_llmrule_vivalidator --no-judge
  if errorlevel 1 goto :fail
)
if not exist "results\rule_ir_human2_qwen7b_vivalidator\summary.json" (
  python -m agrisme_open.eval_rule_ir --bench benchmark\balanced_human2.jsonl --rules docs_human2\rules.json --docs docs_human2 --out results\rule_ir_human2_qwen7b_vivalidator
  if errorlevel 1 goto :fail
)
if not exist "results\human2_qwen7b_llmrule_vivalidator\summary.json" (
  python -m agrisme_open.run_experiments --bench benchmark\balanced_human2.jsonl --docs docs_human2 --modes hybrid_rules --out results\human2_qwen7b_llmrule_vivalidator --no-judge
  if errorlevel 1 goto :fail
)
set VALIDATE_VI=

echo ===== 17c: planning baselines with Qwen2.5-14B (Viet Nam development set) =====
set RULE_SOURCE=table
set LLM_MODEL=Qwen/Qwen2.5-14B-Instruct
if not exist "results\mixedrule4_baselines_14b\summary.json" (
  python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_v4.jsonl --modes t2sql_decomp pot --out results\mixedrule4_baselines_14b --no-judge
  if errorlevel 1 goto :fail
)
set LLM_MODEL=Qwen/Qwen2.5-7B-Instruct

echo ===== Packing =====
powershell -NoProfile -Command "$p = Get-ChildItem results -Directory | Where-Object { $_.Name -like '*striptitle' -or $_.Name -like '*vivalidator' -or $_.Name -eq 'mixedrule4_baselines_14b' } | ForEach-Object { $_.FullName }; Compress-Archive -Force -Path $p -DestinationPath results\paper2_results_v17.zip"
echo DONE. Send ONE file: results\paper2_results_v17.zip
goto :end

:fail
echo.
echo [FAILED] see the error above. Fix it and run this script again - finished steps are skipped.

:end
endlocal
pause
