@echo off
REM ==========================================================================
REM  Paper 2 - run steps (1) to (4) on the RTX 5080 machine
REM  Put this file in the project folder (the one that contains the
REM  subfolders agrisme_open\, data\, docs\, models\), then double-click it
REM  or run it from a terminal where the .venv is already activated.
REM ==========================================================================
setlocal
cd /d "%~dp0"

if exist ".venv\Scripts\activate.bat" call ".venv\Scripts\activate.bat"

set PYTHONUTF8=1
set LLM_BACKEND=hf
set SQL_MODEL=models\t2sql-7b-leak5-merged
set RULE_SOURCE=table

if not exist "agrisme_open\rules.py" (
  echo [ERROR] agrisme_open\rules.py not found. Copy the paper-2 code first.
  goto :end
)
if not exist "data\agriprice.db" (
  echo [ERROR] data\agriprice.db not found. Run prepare_data first.
  goto :end
)
if not exist "%SQL_MODEL%" (
  echo [WARN] %SQL_MODEL% not found - the generator model will also write SQL.
  set SQL_MODEL=
)

REM -------------------------------------------------------------------------
echo.
echo ===== (0) Check that the benchmark matches YOUR database =====
python -m agrisme_open.check_bench --bench benchmark\agriprice_qa.jsonl --db data\agriprice_eval.db
if errorlevel 1 (
  echo Benchmark does not match the database - rebuilding it from data\agriprice.db ...
  python -m agrisme_open.build_benchmark --db data\agriprice.db
  if errorlevel 1 goto :fail
  python -m agrisme_open.check_bench --bench benchmark\agriprice_qa.jsonl --db data\agriprice_eval.db
  if errorlevel 1 goto :fail
)

REM -------------------------------------------------------------------------
echo.
echo ===== (1) AgriPrice-QA 42 questions: hybrid vs hybrid_rules =====
set LLM_MODEL=Qwen/Qwen2.5-7B-Instruct
python -m agrisme_open.run_experiments --modes hybrid hybrid_rules --out results\rules_v4
if errorlevel 1 goto :fail
python -m agrisme_open.diag_mixed results\rules_v4 --mode hybrid_rules --out results\rules_v4\mixed_diag.txt > nul

REM -------------------------------------------------------------------------
echo.
echo ===== (2) Build MixedRule-QA v4 =====
python -m agrisme_open.build_mixedrule_qa --db data\agriprice_eval.db --per_rule 60 --domain vnm --out benchmark\mixedrule_qa_v4.jsonl > results\mixedrule4_build_log.txt
if errorlevel 1 goto :fail
type results\mixedrule4_build_log.txt

REM -------------------------------------------------------------------------
echo.
echo ===== (3) Rule extraction quality (raw and validated) =====
python -m agrisme_open.eval_rule_ir --bench benchmark\mixedrule_qa_v4.jsonl --oracle --out results\rule_ir4_oracle
if errorlevel 1 goto :fail
set LLM_MODEL=Qwen/Qwen2.5-7B-Instruct
python -m agrisme_open.eval_rule_ir --bench benchmark\mixedrule_qa_v4.jsonl --out results\rule_ir4_qwen7b
if errorlevel 1 goto :fail
set LLM_MODEL=Qwen/Qwen2.5-3B-Instruct
python -m agrisme_open.eval_rule_ir --bench benchmark\mixedrule_qa_v4.jsonl --out results\rule_ir4_qwen3b
if errorlevel 1 goto :fail

REM -------------------------------------------------------------------------
echo.
echo ===== (4a) End-to-end: LLM-only, hybrid (paper 1), hybrid + rules =====
set LLM_MODEL=Qwen/Qwen2.5-7B-Instruct
set RULE_SOURCE=table
python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_v4.jsonl --modes llm_only hybrid hybrid_rules --out results\mixedrule4_qwen7b
if errorlevel 1 goto :fail
echo.
echo ===== (4b) hybrid + rules with the Rule IR extracted by the LLM =====
set RULE_SOURCE=llm
python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_v4.jsonl --modes hybrid_rules --out results\mixedrule4_qwen7b_llmrule
if errorlevel 1 goto :fail
set RULE_SOURCE=table
echo.
echo ===== (4c) ablation: rule result given to the generator as a raw dump =====
set RULE_EVIDENCE=raw
python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_v4.jsonl --modes hybrid_rules --out results\mixedrule4_qwen7b_rawevidence --no-judge
if errorlevel 1 goto :fail
set RULE_EVIDENCE=
echo.
echo ===== (4d) ablation: answer written from the rule result by code (no LLM generation) =====
set RULE_DIRECT=1
python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_v4.jsonl --modes hybrid_rules --out results\mixedrule4_qwen7b_direct --no-judge
if errorlevel 1 goto :fail
set RULE_DIRECT=
python -m agrisme_open.summarize_mixedrule results\mixedrule4_qwen7b results\mixedrule4_qwen7b_llmrule results\mixedrule4_qwen7b_rawevidence results\mixedrule4_qwen7b_direct --bench benchmark\mixedrule_qa_v4.jsonl --out results\mixedrule4_table

REM -------------------------------------------------------------------------
echo.
echo ===== Packing the result files to send back =====
powershell -NoProfile -Command "Compress-Archive -Force -Path results\rules_v4,results\mixedrule4_build_log.txt,results\rule_ir4_oracle\summary.json,results\rule_ir4_qwen7b,results\rule_ir4_qwen3b,results\mixedrule4_qwen7b,results\mixedrule4_qwen7b_llmrule,results\mixedrule4_qwen7b_rawevidence,results\mixedrule4_qwen7b_direct,results\mixedrule4_table,benchmark\mixedrule_qa_v4.jsonl -DestinationPath results\paper2_results_v4.zip"
echo.
echo DONE. Send ONE file: results\paper2_results_v4.zip
goto :end

:fail
echo.
echo [STOPPED] The last step failed. Copy the error lines above and send them.

:end
endlocal
pause
