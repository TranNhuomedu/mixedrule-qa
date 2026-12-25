@echo off
REM ==========================================================================
REM  Paper 2 - round 7: Kenya re-run after the fixes of v12 (entity names with parentheses, formula IR,
REM  avg_price repair, food commodities only) + VN extraction re-evaluation with the extended validator
REM  Before running: download "Kenya - Food Prices" (CSV, ~1.9 MB) from
REM     https://data.humdata.org/dataset/wfp-food-prices-for-kenya
REM  and save it as  data\raw\wfp_food_prices_ken.csv
REM  Needs the round-5 code (agrisme_open_paper2_v12.zip) with the docs_ken\ folder.
REM
REM  (6a) database + benchmark (seconds)       (6b) extraction 7B/3B (~10 min)
REM  (6c) end-to-end core configurations (~1.5 h)   (6d) decomposed text-to-SQL baseline (~1.5-4 h, optional)
REM ==========================================================================
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\activate.bat" call ".venv\Scripts\activate.bat"

set PYTHONUTF8=1
set LLM_BACKEND=hf
set LLM_MODEL=Qwen/Qwen2.5-7B-Instruct
set SQL_MODEL=models\t2sql-7b-leak5-merged
set AGRI_DOMAIN=ken
set RULE_SOURCE=table
set DB=data\agriprice_ken_eval.db
set DOCS=docs_ken
set BENCH=benchmark\mixedrule_qa_ken_v2.jsonl
set RUN_DECOMP=1

if not exist "docs_ken\rules.json" (
  echo [ERROR] docs_ken\rules.json not found. Copy the round-6 code agrisme_open_paper2_v12.zip first.
  goto :end
)
if not exist "data\raw\wfp_food_prices_ken.csv" (
  echo [ERROR] data\raw\wfp_food_prices_ken.csv not found. Download it from HDX first - see the top of this file.
  goto :end
)
if not exist "%SQL_MODEL%" (
  echo [WARN] text-to-SQL model folder not found - the generator model will also write SQL.
  set SQL_MODEL=
)

REM -------------------------------------------------------------------------
echo.
echo ===== 7a: Kenya database and MixedRule-QA-KEN benchmark =====
python -m agrisme_open.prepare_data --csv data\raw\wfp_food_prices_ken.csv --country ken --one-unit --db data\agriprice_ken.db --eval_db %DB% > results\ken_prepare_log.txt
if errorlevel 1 goto :fail
type results\ken_prepare_log.txt
python -m agrisme_open.build_mixedrule_qa --db %DB% --rules %DOCS%\rules.json --per_rule 60 --domain ken --vi_frac 0 --max_markets 15 --exclude_categories non-food --out %BENCH% > results\ken_build_log.txt
if errorlevel 1 goto :fail
type results\ken_build_log.txt
python -m agrisme_open.eval_rule_ir --bench %BENCH% --db %DB% --rules %DOCS%\rules.json --docs %DOCS% --oracle --out results\ken_rule_ir_oracle > nul
if errorlevel 1 goto :fail

REM -------------------------------------------------------------------------
echo.
echo ===== 7b: Rule extraction on the Kenya passages, 7B and 3B =====
python -m agrisme_open.eval_rule_ir --bench %BENCH% --db %DB% --rules %DOCS%\rules.json --docs %DOCS% --out results\ken_rule_ir_qwen7b
if errorlevel 1 goto :fail
set LLM_MODEL=Qwen/Qwen2.5-3B-Instruct
python -m agrisme_open.eval_rule_ir --bench %BENCH% --db %DB% --rules %DOCS%\rules.json --docs %DOCS% --out results\ken_rule_ir_qwen3b
if errorlevel 1 goto :fail
set LLM_MODEL=Qwen/Qwen2.5-7B-Instruct

REM -------------------------------------------------------------------------
echo.
echo ===== 7c: End-to-end on Kenya: LLM-only, hybrid, hybrid + passage, hybrid + rules (table / extracted / templated) =====
python -m agrisme_open.run_experiments --bench %BENCH% --db %DB% --docs %DOCS% --modes llm_only hybrid hybrid_passage hybrid_rules --out results\ken_qwen7b
if errorlevel 1 goto :fail
set RULE_SOURCE=llm
python -m agrisme_open.run_experiments --bench %BENCH% --db %DB% --docs %DOCS% --modes hybrid_rules --out results\ken_qwen7b_llmrule
if errorlevel 1 goto :fail
set RULE_SOURCE=table
set RULE_DIRECT=1
python -m agrisme_open.run_experiments --bench %BENCH% --db %DB% --docs %DOCS% --modes hybrid_rules --out results\ken_qwen7b_direct --no-judge
if errorlevel 1 goto :fail
set RULE_DIRECT=

REM -------------------------------------------------------------------------
if "%RUN_DECOMP%"=="1" (
  echo.
  echo ===== 7d: Decomposed text-to-SQL baseline on Kenya - set RUN_DECOMP=0 at the top to skip =====
  python -m agrisme_open.run_experiments --bench %BENCH% --db %DB% --docs %DOCS% --modes t2sql_decomp --out results\ken_qwen7b_decomp
  if errorlevel 1 goto :fail
)

REM -------------------------------------------------------------------------
echo.
echo ===== 7e: Viet Nam re-evaluation with the extended validator - extraction 7B/3B and the extracted-IR pipeline =====
set AGRI_DOMAIN=vnm
set LLM_MODEL=Qwen/Qwen2.5-7B-Instruct
python -m agrisme_open.eval_rule_ir --bench benchmark\mixedrule_qa_v4.jsonl --out results\rule_ir4_qwen7b_v12
if errorlevel 1 goto :fail
set LLM_MODEL=Qwen/Qwen2.5-3B-Instruct
python -m agrisme_open.eval_rule_ir --bench benchmark\mixedrule_qa_v4.jsonl --out results\rule_ir4_qwen3b_v12
if errorlevel 1 goto :fail
set LLM_MODEL=Qwen/Qwen2.5-7B-Instruct
set RULE_SOURCE=llm
python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_v4.jsonl --modes hybrid_rules --out results\mixedrule4_qwen7b_llmrule_v12
if errorlevel 1 goto :fail
set RULE_SOURCE=table
set AGRI_DOMAIN=ken

REM -------------------------------------------------------------------------
echo.
echo ===== Summary tables =====
python -m agrisme_open.summarize_mixedrule results\ken_qwen7b results\ken_qwen7b_llmrule results\ken_qwen7b_direct results\ken_qwen7b_decomp --bench %BENCH% --out results\ken_table
python -m agrisme_open.stats --bench %BENCH% --greedy results\ken_qwen7b results\ken_qwen7b_llmrule results\ken_qwen7b_decomp --ref hybrid_rules --out results\ken_stats

echo.
echo ===== Packing the result files to send back =====
powershell -NoProfile -Command "$p = @('results\ken_prepare_log.txt','results\ken_build_log.txt','results\ken_rule_ir_oracle\summary.json','results\ken_rule_ir_qwen7b','results\ken_rule_ir_qwen3b','results\ken_qwen7b','results\ken_qwen7b_llmrule','results\ken_qwen7b_direct','results\ken_qwen7b_decomp','results\ken_table','results\ken_stats','benchmark\mixedrule_qa_ken_v2.jsonl','results\rule_ir4_qwen7b_v12','results\rule_ir4_qwen3b_v12','results\mixedrule4_qwen7b_llmrule_v12') | Where-Object { Test-Path $_ }; Compress-Archive -Force -Path $p -DestinationPath results\paper2_results_v7.zip"
echo.
echo DONE. Send ONE file: results\paper2_results_v7.zip
goto :end

:fail
echo.
echo [STOPPED] The last step failed. Copy the error lines above and send them.

:end
endlocal
pause
