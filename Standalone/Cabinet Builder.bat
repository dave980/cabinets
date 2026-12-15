@echo off
rem Starts the stand-alone Cabinet Builder (no Fusion needed).
rem Uses your own Python if it is installed, otherwise the copy of Python that comes with Fusion.
set "APP=%~dp0CabinetBuilder.pyw"
where pythonw >nul 2>nul
if %errorlevel%==0 (
    start "" pythonw "%APP%"
    exit /b
)
set "PY="
for /d %%D in ("%LOCALAPPDATA%\Autodesk\webdeploy\production\*") do (
    if exist "%%D\Python\pythonw.exe" set "PY=%%D\Python\pythonw.exe"
)
if defined PY (
    start "" "%PY%" "%APP%"
    exit /b
)
echo Python was not found. Install it from python.org (tick "Add python.exe to PATH") and try again.
pause
