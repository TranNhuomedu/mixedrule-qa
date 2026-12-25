@echo off
REM Round 4c: re-run the two configurations affected by the generator-evidence and passage-selection fixes (v8).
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

echo.
echo ===== (A) hybrid + rules, reference IR, with judge =====
python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_v4.jsonl --modes hybrid_rules --out results\mixedrule4c_qwen7b
if errorlevel 1 goto :fail

echo.
echo ===== (B) hybrid + rules, Rule IR extracted by the LLM, with judge =====
set RULE_SOURCE=llm
python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_v4.jsonl --modes hybrid_rules --out results\mixedrule4c_qwen7b_llmrule
if errorlevel 1 goto :fail
set RULE_SOURCE=table

echo.
echo ===== (C) 3B generator with the same rule module (generator-size check) =====
set LLM_MODEL=Qwen/Qwen2.5-3B-Instruct
python -m agrisme_open.run_experiments --bench benchmark\mixedrule_qa_v4.jsonl --modes hybrid hybrid_rules --out results\mixedrule4c_qwen3b --no-judge
if errorlevel 1 goto :fail
set LLM_MODEL=Qwen/Qwen2.5-7B-Instruct

echo.
echo ===== table =====
python -m agrisme_open.summarize_mixedrule results\mixedrule4_qwen7b results\mixedrule4b_qwen7b results\mixedrule4c_qwen7b results\mixedrule4c_qwen7b_llmrule results\mixedrule4b_qwen7b_rawevidence results\mixedrule4_qwen7b_direct results\mixedrule4c_qwen3b --bench benchmark\mixedrule_qa_v4.jsonl --out results\mixedrule4c_table

echo.
echo ===== Packing =====
powershell -NoProfile -Command "Compress-Archive -Force -Path results\mixedrule4c_qwen7b,results\mixedrule4c_qwen7b_llmrule,results\mixedrule4c_qwen3b,results\mixedrule4c_table -DestinationPath results\paper2_results_v4c.zip"
echo.
echo DONE. Send ONE file: results\paper2_results_v4c.zip
goto :end

:fail
echo.
echo [STOPPED] The last step failed. Copy the error lines above and send them.

:end
endlocal
pause
