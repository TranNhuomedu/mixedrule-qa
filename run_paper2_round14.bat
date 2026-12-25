@echo off
REM ==========================================================================
REM  Paper 2 - round 14 (third review). Needs the round-14 code (agrisme_open_paper2_v18.zip).  ~5-6 h.
REM   14a  hybrid baseline with the UNTUNED Qwen2.5-Coder-7B-Instruct as text-to-SQL model (dev + test, VN)
REM   14b  decomposed + templates baseline with PROMPT PARITY (extractor's conventions and worked examples), VN + KEN
REM   14c  validator ablation on the held-out TEST sets (VN, KEN)
REM   14d  extended rule set (docs_ext: 10 new rule shapes incl. 6 formulas, absolute threshold, >=, quarter window)
REM   14e  Vietnamese policy corpus (docs_vi): extraction + end to end
REM   14f  out-of-template v2 (18 items: + double negation, disjunction, regional exception), both domains
REM   14g  two more sampled seeds (4, 5) for hybrid and hybrid + rules, VN
REM   14h  human-written rule set (docs_human) - runs only if docs_human\rules.json exists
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
set BENCH=benchmark\mixedrule_qa_v4.jsonl
set TEST=benchmark\mixedrule_qa_v4_test.jsonl
set KBENCH=benchmark\mixedrule_qa_ken_v2.jsonl
set KTEST=benchmark\mixedrule_qa_ken_v2_test.jsonl

if not exist "agrisme_open\cluster_stats.py" (
  echo [ERROR] round-14 code not found. Unzip agrisme_open_paper2_v18.zip over the project first.
  goto :end
)

echo ===== 14a: hybrid baseline with the untuned Qwen2.5-Coder-7B-Instruct text-to-SQL model =====
set SQL_MODEL=Qwen/Qwen2.5-Coder-7B-Instruct
python -m agrisme_open.run_experiments --bench %BENCH% --modes hybrid hybrid_passage --out results\mixedrule4_basecoder --no-judge
if errorlevel 1 goto :fail
python -m agrisme_open.run_experiments --bench %TEST% --modes hybrid hybrid_passage --out results\mixedrule4_test_basecoder --no-judge
if errorlevel 1 goto :fail
set SQL_MODEL=models\t2sql-7b-leak5-merged

echo ===== 14b: decomposed + module's templates with prompt parity, VN and Kenya =====
python -m agrisme_open.run_experiments --bench %BENCH% --modes t2sql_decomp_tpl2 --out results\mixedrule4_fairbase2 --no-judge
if errorlevel 1 goto :fail
set AGRI_DOMAIN=ken
python -m agrisme_open.run_experiments --bench %KBENCH% --db data\agriprice_ken_eval.db --docs docs_ken --modes t2sql_decomp_tpl2 --out results\ken_fairbase2 --no-judge
if errorlevel 1 goto :fail
set AGRI_DOMAIN=vnm

echo ===== 14c: validator ablation on the held-out test sets =====
set RULE_SOURCE=llm
set RULE_VALIDATE=0
python -m agrisme_open.run_experiments --bench %TEST% --modes hybrid_rules --out results\mixedrule4_test_abl_novalidator --no-judge
if errorlevel 1 goto :fail
set AGRI_DOMAIN=ken
python -m agrisme_open.run_experiments --bench %KTEST% --db data\agriprice_ken_eval.db --docs docs_ken --modes hybrid_rules --out results\ken_test_abl_novalidator --no-judge
if errorlevel 1 goto :fail
set AGRI_DOMAIN=vnm
set RULE_VALIDATE=
set RULE_SOURCE=table

echo ===== 14d: extended rule set (docs_ext) on the Viet Nam database =====
python -m agrisme_open.build_mixedrule_qa --db data\agriprice_eval.db --rules docs_ext\rules.json --per_rule 30 --domain vnm --seed 21 --vi_frac 0.25 --out benchmark\mixedrule_ext_vnm.jsonl > results\ext_build_log.txt
if errorlevel 1 goto :fail
type results\ext_build_log.txt
python -m agrisme_open.oracle_check --bench benchmark\mixedrule_ext_vnm.jsonl --db data\agriprice_eval.db --out results\oracle_ext
python -m agrisme_open.eval_rule_ir --bench benchmark\mixedrule_ext_vnm.jsonl --rules docs_ext\rules.json --docs docs_ext --out results\rule_ir_ext_qwen7b
if errorlevel 1 goto :fail
python -m agrisme_open.run_experiments --bench benchmark\mixedrule_ext_vnm.jsonl --docs docs_ext --modes hybrid hybrid_rules --out results\ext_qwen7b --no-judge
if errorlevel 1 goto :fail
set RULE_SOURCE=llm
python -m agrisme_open.run_experiments --bench benchmark\mixedrule_ext_vnm.jsonl --docs docs_ext --modes hybrid_rules --out results\ext_qwen7b_llmrule --no-judge
if errorlevel 1 goto :fail
set RULE_VALIDATE=0
python -m agrisme_open.run_experiments --bench benchmark\mixedrule_ext_vnm.jsonl --docs docs_ext --modes hybrid_rules --out results\ext_qwen7b_llmrule_novalidator --no-judge
if errorlevel 1 goto :fail
set RULE_VALIDATE=
set RULE_SOURCE=table
set RULE_DIRECT=1
python -m agrisme_open.run_experiments --bench benchmark\mixedrule_ext_vnm.jsonl --docs docs_ext --modes hybrid_rules --out results\ext_qwen7b_direct --no-judge
if errorlevel 1 goto :fail
set RULE_DIRECT=

echo ===== 14e: Vietnamese policy corpus (docs_vi) =====
python -m agrisme_open.build_mixedrule_qa --db data\agriprice_eval.db --rules docs_vi\rules.json --per_rule 30 --domain vnm --seed 31 --vi_frac 1.0 --out benchmark\mixedrule_vi.jsonl > results\vi_build_log.txt
if errorlevel 1 goto :fail
type results\vi_build_log.txt
python -m agrisme_open.oracle_check --bench benchmark\mixedrule_vi.jsonl --db data\agriprice_eval.db --out results\oracle_vi
python -m agrisme_open.eval_rule_ir --bench benchmark\mixedrule_vi.jsonl --rules docs_vi\rules.json --docs docs_vi --out results\rule_ir_vi_qwen7b
if errorlevel 1 goto :fail
python -m agrisme_open.run_experiments --bench benchmark\mixedrule_vi.jsonl --docs docs_vi --modes hybrid hybrid_rules --out results\vi_qwen7b --no-judge
if errorlevel 1 goto :fail
set RULE_SOURCE=llm
python -m agrisme_open.run_experiments --bench benchmark\mixedrule_vi.jsonl --docs docs_vi --modes hybrid_rules --out results\vi_qwen7b_llmrule --no-judge
if errorlevel 1 goto :fail
set RULE_SOURCE=table
set RULE_DIRECT=1
python -m agrisme_open.run_experiments --bench benchmark\mixedrule_vi.jsonl --docs docs_vi --modes hybrid_rules --out results\vi_qwen7b_direct --no-judge
if errorlevel 1 goto :fail
set RULE_DIRECT=

echo ===== 14f: out-of-template v2 (18 items per domain), dense detector =====
python -m agrisme_open.build_oot --domain vnm --out benchmark\oot_vnm_v2.jsonl
python -m agrisme_open.build_oot --domain ken --out benchmark\oot_ken_v2.jsonl
set RULE_DETECT=dense
set RULE_SOURCE=llm
python -m agrisme_open.run_experiments --bench benchmark\oot_vnm_v2.jsonl --modes hybrid hybrid_rules --out results\oot2_vnm_dense_llmrule --no-judge
if errorlevel 1 goto :fail
set RULE_DIRECT=1
python -m agrisme_open.run_experiments --bench benchmark\oot_vnm_v2.jsonl --modes hybrid_rules --out results\oot2_vnm_dense_direct --no-judge
if errorlevel 1 goto :fail
set RULE_DIRECT=
set AGRI_DOMAIN=ken
python -m agrisme_open.run_experiments --bench benchmark\oot_ken_v2.jsonl --db data\agriprice_ken_eval.db --docs docs_ken --modes hybrid hybrid_rules --out results\oot2_ken_dense_llmrule --no-judge
if errorlevel 1 goto :fail
set RULE_DIRECT=1
python -m agrisme_open.run_experiments --bench benchmark\oot_ken_v2.jsonl --db data\agriprice_ken_eval.db --docs docs_ken --modes hybrid_rules --out results\oot2_ken_dense_direct --no-judge
if errorlevel 1 goto :fail
set RULE_DIRECT=
set AGRI_DOMAIN=vnm
set RULE_DETECT=
set RULE_SOURCE=table

echo ===== 14g: two more sampled seeds, VN, hybrid and hybrid + rules =====
for %%s in (4 5) do (
  python -m agrisme_open.run_experiments --bench %BENCH% --modes hybrid hybrid_rules --seed %%s --temperature 0.7 --no-judge --out results\mixedrule4_seed%%s
  if errorlevel 1 goto :fail
)
python -m agrisme_open.cluster_stats --bench %BENCH% --runs results\mixedrule4_seed1 results\mixedrule4_seed2 results\mixedrule4_seed3 results\mixedrule4_seed4 results\mixedrule4_seed5 --ref hybrid_rules --out results\cluster_stats_vnm5
python -m agrisme_open.cluster_stats --bench %BENCH% --runs results\mixedrule4_seed1 results\mixedrule4_seed2 results\mixedrule4_seed3 --ref hybrid_rules --out results\cluster_stats_vnm
python -m agrisme_open.cluster_stats --bench %KBENCH% --runs results\ken_seed1 results\ken_seed2 results\ken_seed3 --ref hybrid_rules --out results\cluster_stats_ken
python -m agrisme_open.cluster_stats --bench %TEST% --runs results\mixedrule4_test_qwen7b --ref hybrid_rules --out results\cluster_stats_vnm_test
python -m agrisme_open.cluster_stats --bench %KTEST% --runs results\ken_test_qwen7b --ref hybrid_rules --out results\cluster_stats_ken_test

echo ===== 14h: human-written rule set (only if docs_human\rules.json and docs_human\human_policy.md exist) =====
if exist "docs_human\rules.json" (
  python -m agrisme_open.build_mixedrule_qa --db data\agriprice_eval.db --rules docs_human\rules.json --per_rule 30 --domain vnm --seed 41 --vi_frac 0.3 --perturb_frac 0 --out benchmark\mixedrule_human.jsonl > results\human_build_log.txt
  python -m agrisme_open.oracle_check --bench benchmark\mixedrule_human.jsonl --db data\agriprice_eval.db --out results\oracle_human
  python -m agrisme_open.eval_rule_ir --bench benchmark\mixedrule_human.jsonl --rules docs_human\rules.json --docs docs_human --out results\rule_ir_human_qwen7b
  python -m agrisme_open.run_experiments --bench benchmark\mixedrule_human.jsonl --docs docs_human --modes hybrid hybrid_rules --out results\human_qwen7b --no-judge
  set RULE_SOURCE=llm
  python -m agrisme_open.run_experiments --bench benchmark\mixedrule_human.jsonl --docs docs_human --modes hybrid_rules --out results\human_qwen7b_llmrule --no-judge
  set RULE_SOURCE=table
)

echo ===== Packing =====
powershell -NoProfile -Command "$p = Get-ChildItem results -Directory | Where-Object { $_.Name -like 'mixedrule4_basecoder' -or $_.Name -like 'mixedrule4_test_basecoder' -or $_.Name -like '*fairbase2' -or $_.Name -like '*_test_abl_novalidator' -or $_.Name -like 'ext_*' -or $_.Name -like 'rule_ir_ext*' -or $_.Name -like 'oracle_ext' -or $_.Name -like 'vi_*' -or $_.Name -like 'rule_ir_vi*' -or $_.Name -like 'oracle_vi' -or $_.Name -like 'oot2_*' -or $_.Name -like 'mixedrule4_seed4' -or $_.Name -like 'mixedrule4_seed5' -or $_.Name -like 'cluster_stats*' -or $_.Name -like 'human_*' -or $_.Name -like 'rule_ir_human*' -or $_.Name -like 'oracle_human' } | ForEach-Object { $_.FullName }; $f = @('results\ext_build_log.txt','results\vi_build_log.txt','results\human_build_log.txt','benchmark\mixedrule_ext_vnm.jsonl','benchmark\mixedrule_vi.jsonl','benchmark\mixedrule_human.jsonl','benchmark\oot_vnm_v2.jsonl','benchmark\oot_ken_v2.jsonl') | Where-Object { Test-Path $_ }; Compress-Archive -Force -Path ($p + $f) -DestinationPath results\paper2_results_v14.zip"
echo DONE. Send ONE file: results\paper2_results_v14.zip
goto :end

:fail
echo.
echo [FAILED] see the error above.

:end
endlocal
pause
