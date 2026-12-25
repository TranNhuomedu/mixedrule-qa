@echo off
REM ==========================================================================
REM  Paper 2 - round 15: the INDEPENDENT rule set (docs_human: 11 rules written by a person outside the team).
REM  Needs the round-15 code (agrisme_open_paper2_v21.zip unzipped over the project).  ~1.5 h.
REM  v21: the corpus folder docs_human now holds ONLY the author's policy text (the spec and guide files had been indexed
REM  as documents in the v20 run, which contaminated retrieval and detection), so all round-15 results are recomputed.
REM   15a build the benchmark (no rewritten passages: the author's own wording only) + independent oracle check
REM   15b extraction from the author's passages (7B, raw and validated)
REM   15c end to end: hybrid, hybrid + rules with the rule table (verified / extracted / templated), and with the
REM       dense detector (verified / extracted); extracted without validator
REM   15d out-of-template: rule R8 (two consecutive months), dense detector, generator and templated
REM   15e verification sheet (20 items) for the independent author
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
set AGRI_DOMAIN=vnm
set HB=benchmark\mixedrule_human.jsonl

if not exist "agrisme_open\make_verification_sheet.py" (
  echo [ERROR] round-15 code not found. Unzip agrisme_open_paper2_v21.zip over the project first.
  goto :end
)

echo ===== cleaning the v20 results and the detector cache =====
for %%d in (human_qwen7b human_qwen7b_llmrule human_qwen7b_llmrule_novalidator human_qwen7b_direct human_qwen7b_dense human_qwen7b_dense_llmrule human_qwen7b_dense_direct oot_human_dense_llmrule oot_human_dense_direct rule_ir_human_qwen7b oracle_human cluster_stats_human) do (
  if exist "results\%%d" rmdir /s /q "results\%%d"
)
if exist "results\rule_index" del /q "results\rule_index\docs_human_*"
if not exist "docs_human_meta" mkdir "docs_human_meta"
if exist "docs_human\human_rules_spec.md" move /y "docs_human\human_rules_spec.md" "docs_human_meta\" >nul
if exist "docs_human\README_ENCODING.md" move /y "docs_human\README_ENCODING.md" "docs_human_meta\" >nul
if exist "docs_human\HUONG_DAN_NGUOI_VIET_QUY_TAC.md" move /y "docs_human\HUONG_DAN_NGUOI_VIET_QUY_TAC.md" "docs_human_meta\" >nul

echo ===== 15a: build =====
if not exist "%HB%" (
  python -m agrisme_open.build_mixedrule_qa --db data\agriprice_eval.db --rules docs_human\rules.json --per_rule 30 --domain vnm --seed 41 --vi_frac 0.5 --perturb_frac 0 --out %HB% > results\human_build_log.txt
  if errorlevel 1 goto :fail
)
type results\human_build_log.txt
python -m agrisme_open.oracle_check --bench %HB% --db data\agriprice_eval.db --out results\oracle_human
python -m agrisme_open.build_oot_human --db data\agriprice_eval.db --out benchmark\oot_human.jsonl

echo ===== 15b: extraction =====
if not exist "results\rule_ir_human_qwen7b\summary.json" (
  python -m agrisme_open.eval_rule_ir --bench %HB% --rules docs_human\rules.json --docs docs_human --out results\rule_ir_human_qwen7b
  if errorlevel 1 goto :fail
)

echo ===== 15c: end to end, rule table =====
if not exist "results\human_qwen7b\summary.json" (
  python -m agrisme_open.run_experiments --bench %HB% --docs docs_human --modes hybrid hybrid_rules --out results\human_qwen7b --no-judge
  if errorlevel 1 goto :fail
)
set RULE_SOURCE=llm
if not exist "results\human_qwen7b_llmrule\summary.json" (
  python -m agrisme_open.run_experiments --bench %HB% --docs docs_human --modes hybrid_rules --out results\human_qwen7b_llmrule --no-judge
  if errorlevel 1 goto :fail
)
set RULE_VALIDATE=0
if not exist "results\human_qwen7b_llmrule_novalidator\summary.json" (
  python -m agrisme_open.run_experiments --bench %HB% --docs docs_human --modes hybrid_rules --out results\human_qwen7b_llmrule_novalidator --no-judge
  if errorlevel 1 goto :fail
)
set RULE_VALIDATE=
set RULE_SOURCE=table
set RULE_DIRECT=1
if not exist "results\human_qwen7b_direct\summary.json" (
  python -m agrisme_open.run_experiments --bench %HB% --docs docs_human --modes hybrid_rules --out results\human_qwen7b_direct --no-judge
  if errorlevel 1 goto :fail
)
set RULE_DIRECT=

echo ===== 15c: end to end, dense detector =====
set RULE_DETECT=dense
if not exist "results\human_qwen7b_dense\summary.json" (
  python -m agrisme_open.run_experiments --bench %HB% --docs docs_human --modes hybrid_rules --out results\human_qwen7b_dense --no-judge
  if errorlevel 1 goto :fail
)
set RULE_SOURCE=llm
if not exist "results\human_qwen7b_dense_llmrule\summary.json" (
  python -m agrisme_open.run_experiments --bench %HB% --docs docs_human --modes hybrid_rules --out results\human_qwen7b_dense_llmrule --no-judge
  if errorlevel 1 goto :fail
)
set RULE_SOURCE=table
set RULE_DIRECT=1
if not exist "results\human_qwen7b_dense_direct\summary.json" (
  python -m agrisme_open.run_experiments --bench %HB% --docs docs_human --modes hybrid_rules --out results\human_qwen7b_dense_direct --no-judge
  if errorlevel 1 goto :fail
)
set RULE_DIRECT=

echo ===== 15d: out-of-template R8 =====
set RULE_SOURCE=llm
if not exist "results\oot_human_dense_llmrule\summary.json" (
  python -m agrisme_open.run_experiments --bench benchmark\oot_human.jsonl --docs docs_human --modes hybrid hybrid_rules --out results\oot_human_dense_llmrule --no-judge
  if errorlevel 1 goto :fail
)
set RULE_DIRECT=1
if not exist "results\oot_human_dense_direct\summary.json" (
  python -m agrisme_open.run_experiments --bench benchmark\oot_human.jsonl --docs docs_human --modes hybrid_rules --out results\oot_human_dense_direct --no-judge
  if errorlevel 1 goto :fail
)
set RULE_DIRECT=
set RULE_DETECT=
set RULE_SOURCE=table

echo ===== 15e: verification sheet for the independent author =====
python -m agrisme_open.make_verification_sheet --pred results\human_qwen7b_direct\predictions_hybrid_rules.jsonl --bench %HB% --n 20 --out results\human_verification_sheet.csv
python -m agrisme_open.cluster_stats --bench %HB% --runs results\human_qwen7b --ref hybrid_rules --out results\cluster_stats_human

echo ===== Packing =====
powershell -NoProfile -Command "$p = Get-ChildItem results -Directory | Where-Object { $_.Name -like 'human_qwen7b*' -or $_.Name -like 'rule_ir_human*' -or $_.Name -eq 'oracle_human' -or $_.Name -like 'oot_human*' -or $_.Name -eq 'cluster_stats_human' } | ForEach-Object { $_.FullName }; $f = @('results\human_build_log.txt','results\human_verification_sheet.csv','benchmark\mixedrule_human.jsonl','benchmark\oot_human.jsonl') | Where-Object { Test-Path $_ }; Compress-Archive -Force -Path ($p + $f) -DestinationPath results\paper2_results_v15.zip"
echo DONE. Send ONE file: results\paper2_results_v15.zip  (and results\human_verification_sheet.csv to the independent author)
goto :end

:fail
echo.
echo [FAILED] see the error above.

:end
endlocal
pause
