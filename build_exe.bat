@echo off
rem Builds dist\DDL_Abc_Exporter\DDL_Abc_Exporter.exe
setlocal
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe python -m venv .venv || exit /b 1
.venv\Scripts\python -m pip install -q --disable-pip-version-check -r requirements.txt || exit /b 1
rem The package is also bundled as source, because mayapy runs worker.py.
.venv\Scripts\python -m PyInstaller --noconfirm --windowed --onedir --name DDL_Abc_Exporter --collect-data qdarktheme --add-data "ddl_abc_exporter\*.py;maya_worker\ddl_abc_exporter" --add-data "ddl_abc_exporter\help\*.md;ddl_abc_exporter\help" run_standalone.py || exit /b 1
echo Done: dist\DDL_Abc_Exporter\DDL_Abc_Exporter.exe
