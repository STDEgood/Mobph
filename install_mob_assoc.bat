@echo off
chcp 65001 > nul
setlocal

call :find_root "%~dp0"
if errorlevel 1 exit /b 1

cd /d "%ROOT%"
python -m mobph setup-assoc
pause
exit /b 0

:find_root
set "ROOT=%~1"
if exist "%ROOT%mobph\__init__.py" exit /b 0
for %%I in ("%~1..") do set "ROOT=%%~fI\"
if exist "%ROOT%mobph\__init__.py" exit /b 0
echo.
echo Error: cannot find the Mobph project.
echo Please put this .bat file inside the Mobph project folder.
echo.
pause
exit /b 1
