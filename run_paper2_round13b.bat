@echo off
REM ==========================================================================
REM  Paper 2 - round 13b: the rest of round 13 after the Qwen2.5-14B runs (which are already done):
REM  one model of ANOTHER family as extractor and generator (Viet Nam), Kenya with 3 sampled seeds, stats, packing.
REM  Every step that already has a results folder is skipped, so the script can be re-run after a failure.
REM
REM  SECOND_MODEL: meta-llama/Llama-3.1-8B-Instruct is gated -> either put your token below (set HF_TOKEN=hf_...)
REM  or use the ungated mirror NousResearch/Meta-Llama-3.1-8B-Instruct (same weights). Other ungated choices:
REM  microsoft/Phi-3.5-mini-instruct, HuggingFaceH4/zephyr-7b-beta.   ~4 h in total.
REM ==========================================================================
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\activate.bat" call ".venv\Scripts\activate.bat"
set PYTHONUTF8=1
set LLM_BACKEND=hf
set SQL_MODEL=models\t2sql-7b-leak5-merged
set RULE_SOURCE=table
REM set HF_TOKEN=hf_xxxxxxxxxxxxxxxxxxxxxxxx
set SECOND_MODEL=NousResearch/Meta-Llama-3.1-8B-Instruct
if not exist "%SQL_MODEL%" (
  echo [WARN] text-to-SQL model folder not found - the generator model will also write SQL.
  set SQL_MODEL=
)

set AGRI_DOMAIN=vnm
for %%M in (%SECOND_MODEL%) do (
  set LLM_MODEL=%%M
  echo ===== 13b: %%M as extractor and generator, Viet Nam =====
  if not exist "results\rule_ir4_%%~nxM\summary.json" (
    python -m agrisme_open.eval_rule_ir --bench benchmark\mixedrule_qa_v4.jsonl --out results\rule_ir4_%%~nxM
    if errorlevel 1 goto :fail
  )
  set RULE_SOURCE=table
  if not exist "results\mixedrule4_%%~nxM\summary.json" (
    python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_v4.jsonl --modes hybrid hybrid_rules --out results\mixedrule4_%%~nxM --no-judge
    if errorlevel 1 goto :fail
  )
  set RULE_SOURCE=llm
  if not exist "results\mixedrule4_%%~nxM_llmrule\summary.json" (
    python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_v4.jsonl --modes hybrid_rules --out results\mixedrule4_%%~nxM_llmrule --no-judge
    if errorlevel 1 goto :fail
  )
  set RULE_SOURCE=table
)

set LLM_MODEL=Qwen/Qwen2.5-7B-Instruct
set AGRI_DOMAIN=ken
echo ===== 13k: Kenya with 3 sampled seeds, hybrid and hybrid + rules =====
for %%s in (1 2 3) do (
  if not exist "results\ken_seed%%s\summary.json" (
    python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_ken_v2.jsonl --db data\agriprice_ken_eval.db --docs docs_ken --modes hybrid hybrid_rules --seed %%s --temperature 0.7 --no-judge --out results\ken_seed%%s
    if errorlevel 1 goto :fail
  )
)
python -m agrisme_open.stats --bench benchmark\mixedrule_qa_ken_v2.jsonl --runs results\ken_seed1 results\ken_seed2 results\ken_seed3 --greedy results\ken_qwen7b --ref hybrid_rules --out results\ken_stats_seeds

echo ===== Packing =====
powershell -NoProfile -Command "$p = Get-ChildItem results -Directory | Where-Object { $_.Name -like 'rule_ir4_*' -or $_.Name -like 'mixedrule4_*Instruct*' -or $_.Name -like 'ken_seed*' -or $_.Name -eq 'ken_stats_seeds' } | ForEach-Object { $_.FullName }; Compress-Archive -Force -Path $p -DestinationPath results\paper2_results_v13.zip"
echo DONE. Send ONE file: results\paper2_results_v13.zip
goto :end

:fail
echo.
echo [FAILED] see the error above. Fix it and run this script again - finished steps are skipped.

:end
endlocal
pause
