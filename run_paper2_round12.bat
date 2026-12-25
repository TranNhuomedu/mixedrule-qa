@echo off
REM ==========================================================================
REM  Paper 2 - round 12 (second review): (a) independent oracle for the ground truth, (b) fair baselines with
REM  window few-shot SQL and template-assisted decomposition, (c) end-to-end ablations, (d) held-out TEST sets
REM  generated with a new seed and run with every design decision frozen.   Total ~6-7 h (overnight).
REM  Needs agrisme_open_paper2_v17.zip and the benchmarks/results of the previous rounds.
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
set RULE_TAU=0.575
if not exist "agrisme_open\oracle_check.py" (
  echo [ERROR] agrisme_open\oracle_check.py not found. Copy agrisme_open_paper2_v17.zip first.
  goto :end
)
if not exist "%SQL_MODEL%" (
  echo [WARN] text-to-SQL model folder not found - the generator model will also write SQL.
  set SQL_MODEL=
)

echo ===== 12a: independent oracle (pandas) vs benchmark ground truth, both domains =====
python -m agrisme_open.oracle_check --bench benchmark\mixedrule_qa_v4.jsonl --db data\agriprice_eval.db --out results\oracle_vnm
if errorlevel 1 goto :fail
python -m agrisme_open.oracle_check --bench benchmark\mixedrule_qa_ken_v2.jsonl --db data\agriprice_ken_eval.db --out results\oracle_ken
if errorlevel 1 goto :fail

set AGRI_DOMAIN=vnm
echo ===== 12b: fair baselines, Viet Nam: hybrid + passage + window few-shot; decomposition with the module's SQL templates =====
python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_v4.jsonl --modes hybrid_passage_fs t2sql_decomp_tpl --out results\mixedrule4_fairbase
if errorlevel 1 goto :fail

echo ===== 12c: end-to-end ablations, Viet Nam: no validator; top-1 chunk instead of keyword selection; LLM SQL from the IR =====
set RULE_SOURCE=llm
set RULE_VALIDATE=0
python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_v4.jsonl --modes hybrid_rules --out results\mixedrule4_abl_novalidator --no-judge
if errorlevel 1 goto :fail
set RULE_VALIDATE=1
set RULE_CHUNK=top1
python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_v4.jsonl --modes hybrid_rules --out results\mixedrule4_abl_top1chunk --no-judge
if errorlevel 1 goto :fail
set RULE_CHUNK=
set RULE_SOURCE=table
set RULE_LLM_SQL=1
python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_v4.jsonl --modes hybrid_rules --out results\mixedrule4_abl_llmsql --no-judge
if errorlevel 1 goto :fail
set RULE_LLM_SQL=
set RULE_VALIDATE=

echo ===== 12d: held-out TEST set, Viet Nam (new generator seed; nothing tuned on it) =====
python -m agrisme_open.build_mixedrule_qa --db data\agriprice_eval.db --per_rule 60 --domain vnm --seed 11 --out benchmark\mixedrule_qa_v4_test.jsonl > results\mixedrule4_test_build_log.txt
if errorlevel 1 goto :fail
type results\mixedrule4_test_build_log.txt
python -m agrisme_open.oracle_check --bench benchmark\mixedrule_qa_v4_test.jsonl --db data\agriprice_eval.db --out results\oracle_vnm_test
python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_v4_test.jsonl --modes llm_only hybrid hybrid_passage t2sql_decomp hybrid_rules --out results\mixedrule4_test_qwen7b
if errorlevel 1 goto :fail
set RULE_SOURCE=llm
python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_v4_test.jsonl --modes hybrid_rules --out results\mixedrule4_test_qwen7b_llmrule
if errorlevel 1 goto :fail
set RULE_DETECT=dense
python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_v4_test.jsonl --modes hybrid_rules --out results\mixedrule4_test_qwen7b_dense_llmrule
if errorlevel 1 goto :fail
set RULE_DETECT=
set RULE_SOURCE=table
set RULE_DIRECT=1
python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_v4_test.jsonl --modes hybrid_rules --out results\mixedrule4_test_qwen7b_direct --no-judge
if errorlevel 1 goto :fail
set RULE_DIRECT=

set AGRI_DOMAIN=ken
echo ===== 12e: fair baselines, Kenya =====
python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_ken_v2.jsonl --db data\agriprice_ken_eval.db --docs docs_ken --modes hybrid_passage_fs t2sql_decomp_tpl --out results\ken_fairbase
if errorlevel 1 goto :fail

echo ===== 12f: held-out TEST set, Kenya =====
python -m agrisme_open.build_mixedrule_qa --db data\agriprice_ken_eval.db --rules docs_ken\rules.json --per_rule 60 --domain ken --vi_frac 0 --max_markets 15 --exclude_categories non-food --seed 11 --out benchmark\mixedrule_qa_ken_v2_test.jsonl > results\ken_test_build_log.txt
if errorlevel 1 goto :fail
type results\ken_test_build_log.txt
python -m agrisme_open.oracle_check --bench benchmark\mixedrule_qa_ken_v2_test.jsonl --db data\agriprice_ken_eval.db --out results\oracle_ken_test
python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_ken_v2_test.jsonl --db data\agriprice_ken_eval.db --docs docs_ken --modes llm_only hybrid hybrid_passage t2sql_decomp hybrid_rules --out results\ken_test_qwen7b
if errorlevel 1 goto :fail
set RULE_SOURCE=llm
python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_ken_v2_test.jsonl --db data\agriprice_ken_eval.db --docs docs_ken --modes hybrid_rules --out results\ken_test_qwen7b_llmrule
if errorlevel 1 goto :fail
set RULE_DETECT=dense
python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_ken_v2_test.jsonl --db data\agriprice_ken_eval.db --docs docs_ken --modes hybrid_rules --out results\ken_test_qwen7b_dense_llmrule
if errorlevel 1 goto :fail
set RULE_DETECT=
set RULE_SOURCE=table
set RULE_DIRECT=1
python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_ken_v2_test.jsonl --db data\agriprice_ken_eval.db --docs docs_ken --modes hybrid_rules --out results\ken_test_qwen7b_direct --no-judge
if errorlevel 1 goto :fail
set RULE_DIRECT=

echo ===== Packing =====
powershell -NoProfile -Command "$p = @('results\oracle_vnm','results\oracle_ken','results\oracle_vnm_test','results\oracle_ken_test','results\mixedrule4_fairbase','results\mixedrule4_abl_novalidator','results\mixedrule4_abl_top1chunk','results\mixedrule4_abl_llmsql','results\mixedrule4_test_build_log.txt','results\mixedrule4_test_qwen7b','results\mixedrule4_test_qwen7b_llmrule','results\mixedrule4_test_qwen7b_dense_llmrule','results\mixedrule4_test_qwen7b_direct','results\ken_fairbase','results\ken_test_build_log.txt','results\ken_test_qwen7b','results\ken_test_qwen7b_llmrule','results\ken_test_qwen7b_dense_llmrule','results\ken_test_qwen7b_direct','benchmark\mixedrule_qa_v4_test.jsonl','benchmark\mixedrule_qa_ken_v2_test.jsonl') | Where-Object { Test-Path $_ }; Compress-Archive -Force -Path $p -DestinationPath results\paper2_results_v12.zip"
echo DONE. Send ONE file: results\paper2_results_v12.zip
goto :end
:fail
echo [STOPPED] The last step failed. Copy the error lines above and send them.
:end
endlocal
pause
