@echo off
REM  Paper 2 - item 5: compare the outside implementer's outputs.jsonl with the benchmark.
REM  Copy their outputs.jsonl into indep\<set>\ first (indep\vnm_test\outputs.jsonl etc.). Sets without outputs are skipped.
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\activate.bat" call ".venv\Scripts\activate.bat"
set PYTHONUTF8=1
if exist "indep\vnm_test\outputs.jsonl" python -m agrisme_open.indep_semantics compare --bench benchmark\mixedrule_qa_v4_test.jsonl --outputs indep\vnm_test\outputs.jsonl --out results\indep_vnm_test
if exist "indep\ken_test\outputs.jsonl" python -m agrisme_open.indep_semantics compare --bench benchmark\mixedrule_qa_ken_v2_test.jsonl --outputs indep\ken_test\outputs.jsonl --out results\indep_ken_test
if exist "indep\human1\outputs.jsonl" python -m agrisme_open.indep_semantics compare --bench benchmark\mixedrule_human.jsonl --outputs indep\human1\outputs.jsonl --out results\indep_human1
powershell -NoProfile -Command "$p = Get-ChildItem results -Directory | Where-Object { $_.Name -like 'indep_*' } | ForEach-Object { $_.FullName }; if ($p) { Compress-Archive -Force -Path $p -DestinationPath results\paper2_indep_results.zip }"
echo DONE. Send results\paper2_indep_results.zip together with the implementer's SEMANTICS.md.
endlocal
pause
