@echo off
REM ==========================================================================
REM  Paper 2 - round 13 (second review): model size and model family. Qwen2.5-14B-Instruct (4-bit, ~9 GB) and one
REM  model of another family as extractor and generator, Viet Nam; Kenya with 3 sampled seeds.  ~4-5 h.
REM  SECOND_MODEL: a Hugging Face id you can download (Llama needs an accepted licence + HF_TOKEN; alternatives:
REM  mistralai/Mistral-7B-Instruct-v0.3, google/gemma-2-9b-it, microsoft/Phi-3.5-mini-instruct).
REM ==========================================================================
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\activate.bat" call ".venv\Scripts\activate.bat"
set PYTHONUTF8=1
set LLM_BACKEND=hf
set SQL_MODEL=models\t2sql-7b-leak5-merged
set RULE_SOURCE=table
set SECOND_MODEL=meta-llama/Llama-3.1-8B-Instruct
if not exist "%SQL_MODEL%" (
  echo [WARN] text-to-SQL model folder not found - the generator model will also write SQL.
  set SQL_MODEL=
)
set AGRI_DOMAIN=vnm
for %%M in (Qwen/Qwen2.5-14B-Instruct %SECOND_MODEL%) do (
  set LLM_MODEL=%%M
  echo ===== 13: %%M as extractor and generator, Viet Nam =====
  python -m agrisme_open.eval_rule_ir --bench benchmark\mixedrule_qa_v4.jsonl --out results\rule_ir4_%%~nxM
  if errorlevel 1 goto :fail
  set RULE_SOURCE=table
  python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_v4.jsonl --modes hybrid hybrid_rules --out results\mixedrule4_%%~nxM --no-judge
  if errorlevel 1 goto :fail
  set RULE_SOURCE=llm
  python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_v4.jsonl --modes hybrid_rules --out results\mixedrule4_%%~nxM_llmrule --no-judge
  if errorlevel 1 goto :fail
  set RULE_SOURCE=table
)

set LLM_MODEL=Qwen/Qwen2.5-7B-Instruct
set AGRI_DOMAIN=ken
echo ===== 13k: Kenya with 3 sampled seeds, hybrid and hybrid + rules =====
for %%s in (1 2 3) do (
  python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_ken_v2.jsonl --db data\agriprice_ken_eval.db --docs docs_ken --modes hybrid hybrid_rules --seed %%s --temperature 0.7 --no-judge --out results\ken_seed%%s
  if errorlevel 1 goto :fail
)
python -m agrisme_open.stats --bench benchmark\mixedrule_qa_ken_v2.jsonl --runs results\ken_seed1 results\ken_seed2 results\ken_seed3 --greedy results\ken_qwen7b --ref hybrid_rules --out results\ken_stats_seeds

echo ===== Packing =====
powershell -NoProfile -Command "$p = Get-ChildItem results -Directory | Where-Object { $_.Name -like 'rule_ir4_*' -or $_.Name -like 'mixedrule4_*Instruct*' -or $_.Name -like 'ken_seed*' -or $_.Name -eq 'ken_stats_seeds' } | ForEach-Object { $_.FullName }; Compress-Archive -Force -Path $p -DestinationPath results\paper2_results_v13.zip"
echo DONE. Send ONE file: results\paper2_results_v13.zip
goto :end
:fail
echo [STOPPED] The last step failed. Copy the error lines above and send them.
:end
endlocal
pause
