@echo off
REM ==========================================================================
REM  Paper 2 - round 16: the SECOND independent rule set (docs_human2: 12 rules by a second person outside the team),
REM  with the balanced question generator (the passages are never changed; only commodity, market and reference month
REM  are chosen so that compare, change and count outcomes are balanced where the data allow it).
REM  Needs the round-16 code (agrisme_open_paper2_v22.zip unzipped over the project).  ~2 h.
REM   16a build the balanced benchmark + report of SHORT rules + independent oracle check + out-of-template items
REM   16b extraction from the author's passages (7B, raw and validated)
REM   16c end to end: hybrid, hybrid + rules with the rule table (verified / extracted / templated) and with the
REM       dense detector (verified / extracted / templated)
REM   16d out-of-template (R12, R7 q1, R11 q3, R10 q2): dense detector, generator and templated
REM   16e verification sheet (20 items) for the second author; cluster statistics
REM   16s every earlier result folder re-scored with the round-16 scorer (a bare "no" no longer counts as 0)
REM   16r regression: the round-15 templated run repeated with the round-16 code (must reproduce 62.0 % under the new scorer)
REM  The spec file of the author (human_rules_spec_2.md) must stay OUTSIDE docs_human2 (it is in docs_human_meta).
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
set HB=benchmark\balanced_human2.jsonl

if not exist "agrisme_open\build_balanced_qa.py" (
  echo [ERROR] round-16 code not found. Unzip agrisme_open_paper2_v22.zip over the project first.
  goto :end
)
if exist "docs_human2\human_rules_spec_2.md" move /y "docs_human2\human_rules_spec_2.md" "docs_human_meta\" >nul
if exist "results\rule_index" del /q "results\rule_index\docs_human2_*" 2>nul

echo ===== 16a: balanced benchmark, oracle, out-of-template =====
if not exist "%HB%" (
  python -m agrisme_open.build_balanced_qa --db data\agriprice_eval.db --rules docs_human2\rules.json --out %HB% --report results\balanced_human2_report.json --per_rule 30 --target 0.5 --max_tries 20000 --domain vnm --seed 16 --vi_frac 0.5 > results\human2_build_log.txt
  if errorlevel 1 goto :fail
)
type results\human2_build_log.txt
python -m agrisme_open.oracle_check --bench %HB% --db data\agriprice_eval.db --out results\oracle_human2
python -m agrisme_open.build_oot_human2 --db data\agriprice_eval.db --out benchmark\oot_human2.jsonl

echo ===== 16b: extraction =====
if not exist "results\rule_ir_human2_qwen7b\summary.json" (
  python -m agrisme_open.eval_rule_ir --bench %HB% --rules docs_human2\rules.json --docs docs_human2 --out results\rule_ir_human2_qwen7b
  if errorlevel 1 goto :fail
)

echo ===== 16c: end to end, rule table =====
if not exist "results\human2_qwen7b\summary.json" (
  python -m agrisme_open.run_experiments --bench %HB% --docs docs_human2 --modes hybrid hybrid_rules --out results\human2_qwen7b --no-judge
  if errorlevel 1 goto :fail
)
set RULE_SOURCE=llm
if not exist "results\human2_qwen7b_llmrule\summary.json" (
  python -m agrisme_open.run_experiments --bench %HB% --docs docs_human2 --modes hybrid_rules --out results\human2_qwen7b_llmrule --no-judge
  if errorlevel 1 goto :fail
)
set RULE_SOURCE=table
set RULE_DIRECT=1
if not exist "results\human2_qwen7b_direct\summary.json" (
  python -m agrisme_open.run_experiments --bench %HB% --docs docs_human2 --modes hybrid_rules --out results\human2_qwen7b_direct --no-judge
  if errorlevel 1 goto :fail
)
set RULE_DIRECT=

echo ===== 16c: end to end, dense detector =====
set RULE_DETECT=dense
if not exist "results\human2_qwen7b_dense\summary.json" (
  python -m agrisme_open.run_experiments --bench %HB% --docs docs_human2 --modes hybrid_rules --out results\human2_qwen7b_dense --no-judge
  if errorlevel 1 goto :fail
)
set RULE_SOURCE=llm
if not exist "results\human2_qwen7b_dense_llmrule\summary.json" (
  python -m agrisme_open.run_experiments --bench %HB% --docs docs_human2 --modes hybrid_rules --out results\human2_qwen7b_dense_llmrule --no-judge
  if errorlevel 1 goto :fail
)
set RULE_SOURCE=table
set RULE_DIRECT=1
if not exist "results\human2_qwen7b_dense_direct\summary.json" (
  python -m agrisme_open.run_experiments --bench %HB% --docs docs_human2 --modes hybrid_rules --out results\human2_qwen7b_dense_direct --no-judge
  if errorlevel 1 goto :fail
)
set RULE_DIRECT=

echo ===== 16d: out-of-template =====
set RULE_SOURCE=llm
if not exist "results\oot_human2_dense_llmrule\summary.json" (
  python -m agrisme_open.run_experiments --bench benchmark\oot_human2.jsonl --docs docs_human2 --modes hybrid hybrid_rules --out results\oot_human2_dense_llmrule --no-judge
  if errorlevel 1 goto :fail
)
set RULE_DIRECT=1
if not exist "results\oot_human2_dense_direct\summary.json" (
  python -m agrisme_open.run_experiments --bench benchmark\oot_human2.jsonl --docs docs_human2 --modes hybrid_rules --out results\oot_human2_dense_direct --no-judge
  if errorlevel 1 goto :fail
)
set RULE_DIRECT=
set RULE_DETECT=
set RULE_SOURCE=table

echo ===== 16e: verification sheet and cluster statistics =====
python -m agrisme_open.make_verification_sheet --pred results\human2_qwen7b_direct\predictions_hybrid_rules.jsonl --bench %HB% --n 20 --rules docs_human2\rules.json --docs docs_human2 --out results\human2_verification_sheet.csv
python -m agrisme_open.cluster_stats --bench %HB% --runs results\human2_qwen7b --ref hybrid_rules --out results\cluster_stats_human2

echo ===== 16s: re-score EVERY earlier result folder with the round-16 scorer (strict count rule; no model calls) =====
python -m agrisme_open.rescore_all --results results > results\rescore_all_log.txt
type results\rescore_all_log.txt
if exist "results\mixedrule4_seed1\summary.json" python -m agrisme_open.stats --bench benchmark\mixedrule_qa_v4.jsonl --runs results\mixedrule4_seed1 results\mixedrule4_seed2 results\mixedrule4_seed3 --greedy results\mixedrule4_qwen7b --ref hybrid_rules --out results\mixedrule4_stats_seeds_r16
if exist "results\ken_seed1\summary.json" python -m agrisme_open.stats --bench benchmark\mixedrule_qa_ken_v2.jsonl --runs results\ken_seed1 results\ken_seed2 results\ken_seed3 --greedy results\ken_qwen7b --ref hybrid_rules --out results\ken_stats_seeds_r16

echo ===== 16r: regression of the round-15 templated run with the round-16 code =====
set RULE_DIRECT=1
if not exist "results\human_qwen7b_direct_r16\summary.json" (
  python -m agrisme_open.run_experiments --bench benchmark\mixedrule_human.jsonl --docs docs_human --modes hybrid_rules --out results\human_qwen7b_direct_r16 --no-judge
)
set RULE_DIRECT=

echo ===== Packing =====
powershell -NoProfile -Command "$p = Get-ChildItem results -Directory | Where-Object { $_.Name -like 'human2_qwen7b*' -or $_.Name -like 'rule_ir_human2*' -or $_.Name -eq 'oracle_human2' -or $_.Name -like 'oot_human2*' -or $_.Name -eq 'cluster_stats_human2' -or $_.Name -eq 'human_qwen7b_direct_r16' } | ForEach-Object { $_.FullName }; $f = @('results\human2_build_log.txt','results\balanced_human2_report.json','results\human2_verification_sheet.csv','results\rescore_all_log.txt','results\rescored_summaries.json','benchmark\balanced_human2.jsonl','benchmark\oot_human2.jsonl','benchmark\mixedrule_qa_v4.jsonl','benchmark\mixedrule_qa_ken_v2.jsonl') | Where-Object { Test-Path $_ }; $s = Get-ChildItem results -Recurse -Include summary.json,per_question.csv | ForEach-Object { $_.FullName }; Compress-Archive -Force -Path ($p + $f) -DestinationPath results\paper2_results_v16.zip; Compress-Archive -Force -Path $s -DestinationPath results\paper2_rescored_summaries_v16.zip"
echo DONE. Send TWO files: results\paper2_results_v16.zip and results\paper2_rescored_summaries_v16.zip  (and results\human2_verification_sheet.csv to the second author)
goto :end

:fail
echo.
echo [FAILED] see the error above. Fix it and run this script again - finished steps are skipped.

:end
endlocal
pause
