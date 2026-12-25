@echo off
REM ==========================================================================
REM  Paper 2 - round 10 (re-run of round 8/9 with the v15 rule index: title stripped + example questions): (a) dense rule detector instead of the keyword table, (b) out-of-template questions
REM  Needs the round-7 results, benchmark\mixedrule_qa_v4.jsonl, benchmark\mixedrule_qa_ken_v2.jsonl,
REM  data\agriprice_ken_eval.db and the code of agrisme_open_paper2_v15.zip.   Total ~1.5 h.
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
  echo [ERROR] agrisme_open\rule_detect.py not found. Copy the round-8 code agrisme_open_paper2_v15.zip first.
  goto :end
)
if not exist "%SQL_MODEL%" (
  echo [WARN] text-to-SQL model folder not found - the generator model will also write SQL.
  set SQL_MODEL=
)
if not exist results\rule_index mkdir results\rule_index
REM the rule index is rebuilt (new cache files *_v2.json); the round-8/9 caches are left untouched

REM ============================== VIET NAM ==================================
set AGRI_DOMAIN=vnm
echo.
echo ===== 8a: rule discovery + dense detector evaluation, Viet Nam =====
python -m agrisme_open.eval_rule_detect --bench benchmark\mixedrule_qa_v4.jsonl --agri benchmark\agriprice_qa.jsonl --docs docs --db data\agriprice_eval.db --out results\rule_detect_vnm
if errorlevel 1 goto :fail
set /p RULE_TAU=<results\rule_detect_vnm\tau.txt
echo Using RULE_TAU=%RULE_TAU% (chosen on Viet Nam, applied unchanged to Kenya)

echo.
echo ===== 8b: hybrid + rules with the dense detector, Viet Nam: table IR, extracted IR, and AgriPrice-QA =====
set RULE_DETECT=dense
python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_v4.jsonl --modes hybrid_rules --out results\mixedrule4_qwen7b_dense
if errorlevel 1 goto :fail
set RULE_SOURCE=llm
python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_v4.jsonl --modes hybrid_rules --out results\mixedrule4_qwen7b_dense_llmrule
if errorlevel 1 goto :fail
set RULE_SOURCE=table
python -m agrisme_open.run_experiments --bench benchmark\agriprice_qa.jsonl --modes hybrid_rules --out results\rules_v4_dense
if errorlevel 1 goto :fail
set RULE_DETECT=

echo.
echo ===== 8c: out-of-template questions, Viet Nam =====
python -m agrisme_open.build_oot --domain vnm --out benchmark\oot_vnm.jsonl
python -m agrisme_open.run_experiments --bench benchmark\oot_vnm.jsonl --modes llm_only hybrid hybrid_passage t2sql_decomp hybrid_rules --out results\oot_vnm --no-judge
if errorlevel 1 goto :fail
set RULE_DETECT=dense
set RULE_SOURCE=llm
python -m agrisme_open.run_experiments --bench benchmark\oot_vnm.jsonl --modes hybrid_rules --out results\oot_vnm_dense_llmrule --no-judge
if errorlevel 1 goto :fail
set RULE_DIRECT=1
python -m agrisme_open.run_experiments --bench benchmark\oot_vnm.jsonl --modes hybrid_rules --out results\oot_vnm_dense_direct --no-judge
if errorlevel 1 goto :fail
set RULE_DIRECT=
set RULE_SOURCE=table
set RULE_DETECT=

REM ================================ KENYA ===================================
set AGRI_DOMAIN=ken
echo.
echo ===== 8d: rule discovery + dense detector evaluation, Kenya, at the Viet Nam tau =====
python -m agrisme_open.eval_rule_detect --bench benchmark\mixedrule_qa_ken_v2.jsonl --agri "" --docs docs_ken --db data\agriprice_ken_eval.db --out results\rule_detect_ken
if errorlevel 1 goto :fail

echo.
echo ===== 8e: hybrid + rules with the dense detector, Kenya =====
set RULE_DETECT=dense
python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_ken_v2.jsonl --db data\agriprice_ken_eval.db --docs docs_ken --modes hybrid_rules --out results\ken_qwen7b_dense
if errorlevel 1 goto :fail
set RULE_SOURCE=llm
python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_ken_v2.jsonl --db data\agriprice_ken_eval.db --docs docs_ken --modes hybrid_rules --out results\ken_qwen7b_dense_llmrule
if errorlevel 1 goto :fail
set RULE_SOURCE=table
set RULE_DETECT=

echo.
echo ===== 8f: out-of-template questions, Kenya =====
python -m agrisme_open.build_oot --domain ken --out benchmark\oot_ken.jsonl
python -m agrisme_open.run_experiments --bench benchmark\oot_ken.jsonl --db data\agriprice_ken_eval.db --docs docs_ken --modes llm_only hybrid hybrid_passage t2sql_decomp hybrid_rules --out results\oot_ken --no-judge
if errorlevel 1 goto :fail
set RULE_DETECT=dense
set RULE_SOURCE=llm
python -m agrisme_open.run_experiments --bench benchmark\oot_ken.jsonl --db data\agriprice_ken_eval.db --docs docs_ken --modes hybrid_rules --out results\oot_ken_dense_llmrule --no-judge
if errorlevel 1 goto :fail
set RULE_DIRECT=1
python -m agrisme_open.run_experiments --bench benchmark\oot_ken.jsonl --db data\agriprice_ken_eval.db --docs docs_ken --modes hybrid_rules --out results\oot_ken_dense_direct --no-judge
if errorlevel 1 goto :fail
set RULE_DIRECT=

echo.
echo ===== Packing the result files to send back =====
powershell -NoProfile -Command "$p = @('results\rule_detect_vnm','results\rule_detect_ken','results\rule_index','results\mixedrule4_qwen7b_dense','results\mixedrule4_qwen7b_dense_llmrule','results\rules_v4_dense','results\oot_vnm','results\oot_vnm_dense_llmrule','results\oot_vnm_dense_direct','results\ken_qwen7b_dense','results\ken_qwen7b_dense_llmrule','results\oot_ken','results\oot_ken_dense_llmrule','results\oot_ken_dense_direct','benchmark\oot_vnm.jsonl','benchmark\oot_ken.jsonl') | Where-Object { Test-Path $_ }; Compress-Archive -Force -Path $p -DestinationPath results\paper2_results_v10.zip"
echo.
echo DONE. Send ONE file: results\paper2_results_v10.zip
goto :end

:fail
echo.
echo [STOPPED] The last step failed. Copy the error lines above and send them.

:end
endlocal
pause
