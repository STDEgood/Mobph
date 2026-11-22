@echo off
chcp 65001 > nul
setlocal

call :find_root "%~dp0"
if errorlevel 1 exit /b 1

cd /d "%ROOT%"

if "%~1"=="" (
    echo No icon file specified.
    echo.
    echo Usage:
    echo   - Drag a .png or .ico file onto this .bat file
    echo   - Or run: set_mob_icon.bat path\to\icon.png
    echo.
    echo Falling back to the default Mobph icon.
    python -m mobph setup-assoc
) else (
    python -m mobph setup-assoc --icon "%~1"
)

pause
exit /b 0

:find_root
set "ROOT=%~1"
if exist "%ROOT%mobph\__init__.py" exit /b 0
for %%I in ("%~1..") do set "ROOT=%%~fI\"
if exist "%ROOT%mobph\__init__.py" exit /b 0
echo.
echo Error: cannot find the Mobph project.
echo.
pause
exit /b 1
