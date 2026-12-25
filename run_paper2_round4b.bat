@echo off
REM Round 4b: re-run only the MixedRule-QA v4 configurations whose runs stopped early (a crash on numeric answers,
REM fixed in paper2_v7). llm_only and the direct ablation from round 4 are complete and are kept.
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\activate.bat" call ".venv\Scripts\activate.bat"
set PYTHONUTF8=1
set LLM_BACKEND=hf
set SQL_MODEL=models\t2sql-7b-leak5-merged
set LLM_MODEL=Qwen/Qwen2.5-7B-Instruct
set RULE_SOURCE=table
set RULE_EVIDENCE=
set RULE_DIRECT=
if not exist "benchmark\mixedrule_qa_v4.jsonl" (
  echo [ERROR] benchmark\mixedrule_qa_v4.jsonl not found - it must be the SAME file as in round 4.
  goto :end
)

echo.
echo ===== (4a) hybrid (paper 1) and hybrid + rules, with judge =====
python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_v4.jsonl --modes hybrid hybrid_rules --out results\mixedrule4b_qwen7b
if errorlevel 1 goto :fail

echo.
echo ===== (4b) hybrid + rules, Rule IR extracted by the LLM =====
set RULE_SOURCE=llm
python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_v4.jsonl --modes hybrid_rules --out results\mixedrule4b_qwen7b_llmrule
if errorlevel 1 goto :fail
set RULE_SOURCE=table

echo.
echo ===== (4c) ablation: raw rule dump as evidence =====
set RULE_EVIDENCE=raw
python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_v4.jsonl --modes hybrid_rules --out results\mixedrule4b_qwen7b_rawevidence --no-judge
if errorlevel 1 goto :fail
set RULE_EVIDENCE=

echo.
echo ===== (3b) rule extraction with the corrected prompt =====
python -m agrisme_open.eval_rule_ir --bench benchmark\mixedrule_qa_v4.jsonl --out results\rule_ir4b_qwen7b
if errorlevel 1 goto :fail
set LLM_MODEL=Qwen/Qwen2.5-3B-Instruct
python -m agrisme_open.eval_rule_ir --bench benchmark\mixedrule_qa_v4.jsonl --out results\rule_ir4b_qwen3b
if errorlevel 1 goto :fail

echo.
echo ===== table =====
python -m agrisme_open.summarize_mixedrule results\mixedrule4_qwen7b results\mixedrule4b_qwen7b results\mixedrule4b_qwen7b_llmrule results\mixedrule4b_qwen7b_rawevidence results\mixedrule4_qwen7b_direct --bench benchmark\mixedrule_qa_v4.jsonl --out results\mixedrule4b_table

echo.
echo ===== Packing =====
powershell -NoProfile -Command "Compress-Archive -Force -Path results\mixedrule4b_qwen7b,results\mixedrule4b_qwen7b_llmrule,results\mixedrule4b_qwen7b_rawevidence,results\rule_ir4b_qwen7b,results\rule_ir4b_qwen3b,results\mixedrule4b_table -DestinationPath results\paper2_results_v4b.zip"
echo.
echo DONE. Send ONE file: results\paper2_results_v4b.zip
goto :end

:fail
echo.
echo [STOPPED] The last step failed. Copy the error lines above and send them.

:end
endlocal
pause
