@echo off
REM  Paper 2 - pre-submission item 5: blind packages for an INDEPENDENT implementation of the rule semantics.
REM  Each folder below contains questions, the price table and the policy documents, but no expected answer and no Rule IR.
REM  Send one folder (as a zip) to the outside implementer together with nothing else. Needs agrisme_open_paper2_v28.zip.
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\activate.bat" call ".venv\Scripts\activate.bat"
set PYTHONUTF8=1
python -m agrisme_open.indep_semantics export --bench benchmark\mixedrule_qa_v4_test.jsonl --db data\agriprice_eval.db --docs docs --out indep\vnm_test
if errorlevel 1 goto :fail
python -m agrisme_open.indep_semantics export --bench benchmark\mixedrule_qa_ken_v2_test.jsonl --db data\agriprice_ken_eval.db --docs docs_ken --out indep\ken_test
if errorlevel 1 goto :fail
python -m agrisme_open.indep_semantics export --bench benchmark\mixedrule_human.jsonl --db data\agriprice_eval.db --docs docs_human --out indep\human1
if errorlevel 1 goto :fail
powershell -NoProfile -Command "Compress-Archive -Force -Path indep\vnm_test, indep\ken_test, indep\human1 -DestinationPath indep\indep_packages.zip"
echo DONE. Send indep\indep_packages.zip (or one folder) to the outside implementer. Do NOT send code or the paper.
goto :end
:fail
echo [FAILED] see the error above.
:end
endlocal
pause
