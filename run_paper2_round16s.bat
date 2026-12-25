@echo off
REM  Paper 2 - round 16s (repeat of step 16s only): re-score every result folder with the round-16 scorer and collect all
REM  summaries into ONE JSON (the previous packing flattened the per-folder summary files). No model calls; ~5 min.
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\activate.bat" call ".venv\Scripts\activate.bat"
set PYTHONUTF8=1
python -m agrisme_open.rescore_all --results results --collect results\rescored_summaries.json > results\rescore_all_log.txt
type results\rescore_all_log.txt
if exist "results\mixedrule4_seed1\summary.json" python -m agrisme_open.stats --bench benchmark\mixedrule_qa_v4.jsonl --runs results\mixedrule4_seed1 results\mixedrule4_seed2 results\mixedrule4_seed3 --greedy results\mixedrule4_qwen7b --ref hybrid_rules --out results\mixedrule4_stats_seeds_r16
if exist "results\ken_seed1\summary.json" python -m agrisme_open.stats --bench benchmark\mixedrule_qa_ken_v2.jsonl --runs results\ken_seed1 results\ken_seed2 results\ken_seed3 --greedy results\ken_qwen7b --ref hybrid_rules --out results\ken_stats_seeds_r16
powershell -NoProfile -Command "$f = @('results\rescore_all_log.txt','results\rescored_summaries.json') | Where-Object { Test-Path $_ }; $p = Get-ChildItem results -Directory | Where-Object { $_.Name -like '*stats_seeds_r16' } | ForEach-Object { $_.FullName }; Compress-Archive -Force -Path ($f + $p) -DestinationPath results\paper2_rescored_v16s.zip"
echo DONE. Send ONE file: results\paper2_rescored_v16s.zip
endlocal
pause
