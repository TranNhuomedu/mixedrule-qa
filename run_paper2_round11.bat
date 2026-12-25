@echo off
REM ==========================================================================
REM  Paper 2 - round 11: dense detector, final (v16): budgeting rules discovered (number words), and the
REM  router-gated variant RULE_DETECT=dense_router. Only the dense parts of round 10 are re-run (~1.2 h).
REM ==========================================================================
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\activate.bat" call ".venv\Scripts\activate.bat"
set PYTHONUTF8=1
set LLM_BACKEND=hf
set LLM_MODEL=Qwen/Qwen2.5-7B-Instruct
set SQL_MODEL=models\t2sql-7b-leak5-merged
set RULE_SOURCE=table
set RULE_DETECT=
set RULE_TAU=
if not exist "agrisme_open\rule_detect.py" (
  echo [ERROR] agrisme_open\rule_detect.py not found. Copy agrisme_open_paper2_v16.zip first.
  goto :end
)
if not exist "%SQL_MODEL%" (
  echo [WARN] text-to-SQL model folder not found - the generator model will also write SQL.
  set SQL_MODEL=
)
if not exist results\rule_index mkdir results\rule_index

set AGRI_DOMAIN=vnm
echo ===== 11a: detector evaluation, Viet Nam =====
python -m agrisme_open.eval_rule_detect --bench benchmark\mixedrule_qa_v4.jsonl --agri benchmark\agriprice_qa.jsonl --docs docs --db data\agriprice_eval.db --out results\rule_detect_vnm
if errorlevel 1 goto :fail
set /p RULE_TAU=<results\rule_detect_vnm\tau.txt
echo Using RULE_TAU=%RULE_TAU%

echo ===== 11b: Viet Nam, dense and dense_router =====
for %%d in (dense dense_router) do (
  set RULE_DETECT=%%d
  set RULE_SOURCE=table
  python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_v4.jsonl --modes hybrid_rules --out results\mixedrule4_qwen7b_%%d
  if errorlevel 1 goto :fail
  python -m agrisme_open.run_experiments --bench benchmark\agriprice_qa.jsonl --modes hybrid_rules --out results\rules_v4_%%d
  if errorlevel 1 goto :fail
  set RULE_SOURCE=llm
  python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_v4.jsonl --modes hybrid_rules --out results\mixedrule4_qwen7b_%%d_llmrule
  if errorlevel 1 goto :fail
  python -m agrisme_open.run_experiments --bench benchmark\oot_vnm.jsonl --modes hybrid_rules --out results\oot_vnm_%%d_llmrule --no-judge
  if errorlevel 1 goto :fail
  set RULE_DIRECT=1
  python -m agrisme_open.run_experiments --bench benchmark\oot_vnm.jsonl --modes hybrid_rules --out results\oot_vnm_%%d_direct --no-judge
  if errorlevel 1 goto :fail
  set RULE_DIRECT=
)
set RULE_SOURCE=table
set RULE_DETECT=

set AGRI_DOMAIN=ken
echo ===== 11c: detector evaluation, Kenya, at the Viet Nam tau =====
python -m agrisme_open.eval_rule_detect --bench benchmark\mixedrule_qa_ken_v2.jsonl --agri "" --docs docs_ken --db data\agriprice_ken_eval.db --out results\rule_detect_ken
if errorlevel 1 goto :fail

echo ===== 11d: Kenya, dense and dense_router =====
for %%d in (dense dense_router) do (
  set RULE_DETECT=%%d
  set RULE_SOURCE=table
  python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_ken_v2.jsonl --db data\agriprice_ken_eval.db --docs docs_ken --modes hybrid_rules --out results\ken_qwen7b_%%d
  if errorlevel 1 goto :fail
  set RULE_SOURCE=llm
  python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_ken_v2.jsonl --db data\agriprice_ken_eval.db --docs docs_ken --modes hybrid_rules --out results\ken_qwen7b_%%d_llmrule
  if errorlevel 1 goto :fail
  python -m agrisme_open.run_experiments --bench benchmark\oot_ken.jsonl --db data\agriprice_ken_eval.db --docs docs_ken --modes hybrid_rules --out results\oot_ken_%%d_llmrule --no-judge
  if errorlevel 1 goto :fail
  set RULE_DIRECT=1
  python -m agrisme_open.run_experiments --bench benchmark\oot_ken.jsonl --db data\agriprice_ken_eval.db --docs docs_ken --modes hybrid_rules --out results\oot_ken_%%d_direct --no-judge
  if errorlevel 1 goto :fail
  set RULE_DIRECT=
)
set RULE_SOURCE=table
set RULE_DETECT=

echo ===== Packing =====
powershell -NoProfile -Command "$p = @('results\rule_detect_vnm','results\rule_detect_ken','results\rule_index','results\mixedrule4_qwen7b_dense','results\mixedrule4_qwen7b_dense_llmrule','results\mixedrule4_qwen7b_dense_router','results\mixedrule4_qwen7b_dense_router_llmrule','results\rules_v4_dense','results\rules_v4_dense_router','results\oot_vnm_dense_llmrule','results\oot_vnm_dense_direct','results\oot_vnm_dense_router_llmrule','results\oot_vnm_dense_router_direct','results\ken_qwen7b_dense','results\ken_qwen7b_dense_llmrule','results\ken_qwen7b_dense_router','results\ken_qwen7b_dense_router_llmrule','results\oot_ken_dense_llmrule','results\oot_ken_dense_direct','results\oot_ken_dense_router_llmrule','results\oot_ken_dense_router_direct') | Where-Object { Test-Path $_ }; Compress-Archive -Force -Path $p -DestinationPath results\paper2_results_v11.zip"
echo DONE. Send ONE file: results\paper2_results_v11.zip
goto :end
:fail
echo [STOPPED] The last step failed. Copy the error lines above and send them.
:end
endlocal
pause
