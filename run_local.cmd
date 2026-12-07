@echo off
cd /d "%~dp0"
setlocal
set PYTHONPATH=
set PYTHONHOME=
set PYTHONUSERBASE=
set PYTHONNOUSERSITE=1
python -m streamlit run app.py
endlocal
pause
