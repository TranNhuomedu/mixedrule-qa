@echo off
REM ==========================================================================
REM  Paper 2 - round 5 (revision): stronger baselines + multi-seed evaluation
REM  Needs: results of round 4 (results\mixedrule4_qwen7b etc.) and benchmark\mixedrule_qa_v4.jsonl
REM  Put this file in the project folder and run it from a terminal where the .venv is activated.
REM
REM  (5a) four new baselines, greedy decoding, with judge           ~1.5-2.5 h
REM  (5b) multi-seed runs (sampling, temperature 0.7) of 7 configs  ~1.5-2 h per seed  (SEEDS below)
REM  (5c) statistics: mean +/- SD, bootstrap CI, McNemar            seconds
REM ==========================================================================
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\activate.bat" call ".venv\Scripts\activate.bat"

set PYTHONUTF8=1
set LLM_BACKEND=hf
set LLM_MODEL=Qwen/Qwen2.5-7B-Instruct
set SQL_MODEL=models\t2sql-7b-leak5-merged
set RULE_SOURCE=table
set BENCH=benchmark\mixedrule_qa_v4.jsonl
set SEEDS=1 2 3

if not exist "agrisme_open\baselines.py" (
  echo [ERROR] agrisme_open\baselines.py not found. Copy the round-5 code agrisme_open_paper2_v10.zip first.
  goto :end
)
if not exist "%BENCH%" (
  echo [ERROR] %BENCH% not found. Run round 4 first.
  goto :end
)
if not exist "%SQL_MODEL%" (
  echo [WARN] text-to-SQL model folder not found - the generator model will also write SQL.
  set SQL_MODEL=
)

REM -------------------------------------------------------------------------
echo.
echo ===== (5a) Stronger baselines (greedy): hybrid+passage, ReAct, Program-of-Thought, decomposed text-to-SQL =====
python -m agrisme_open.run_experiments --bench %BENCH% --modes hybrid_passage react pot t2sql_decomp --out results\mixedrule4_baselines
if errorlevel 1 goto :fail

REM -------------------------------------------------------------------------
echo.
echo ===== (5b) Multi-seed runs (temperature 0.7, seeds %SEEDS%) =====
for %%s in (%SEEDS%) do (
  echo --- seed %%s ---
  python -m agrisme_open.run_experiments --bench %BENCH% --modes llm_only hybrid hybrid_rules hybrid_passage react pot t2sql_decomp --seed %%s --temperature 0.7 --no-judge --out results\mixedrule4_seed%%s
  if errorlevel 1 goto :fail
)

REM -------------------------------------------------------------------------
echo.
echo ===== (5c) Statistics =====
python -m agrisme_open.stats --bench %BENCH% --runs results\mixedrule4_seed1 results\mixedrule4_seed2 results\mixedrule4_seed3 --greedy results\mixedrule4_qwen7b results\mixedrule4_baselines --ref hybrid_rules --out results\mixedrule4_stats
python -m agrisme_open.summarize_mixedrule results\mixedrule4_qwen7b results\mixedrule4_baselines --bench %BENCH% --out results\mixedrule4_table_baselines

REM -------------------------------------------------------------------------
echo.
echo ===== Packing the result files to send back =====
powershell -NoProfile -Command "Compress-Archive -Force -Path results\mixedrule4_baselines,results\mixedrule4_seed1,results\mixedrule4_seed2,results\mixedrule4_seed3,results\mixedrule4_stats,results\mixedrule4_table_baselines -DestinationPath results\paper2_results_v5.zip"
echo.
echo DONE. Send ONE file: results\paper2_results_v5.zip
goto :end

:fail
echo.
echo [STOPPED] The last step failed. Copy the error lines above and send them.

:end
endlocal
pause
