@echo off
:: buildWikiCheck.cmd
:: Builds wikiCheck.exe from wikiCheck.py using PyInstaller.
:: Requires Python 3.8 or later on the Windows PATH.
:: Output: dist\wikiCheck.exe  (self-contained; ~15-20 MB)
::
:: jellyfish is installed automatically and improves Wikidata candidate
:: ranking via Jaro-Winkler name similarity.  The program runs correctly
:: without it, using difflib as a fallback.

setlocal
echo wikiCheck build
echo ===============

python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python was not found on the PATH.
    echo Install Python 3.8 or later from https://www.python.org/
    echo and choose "Add Python to PATH" during installation.
    exit /b 1
)

echo.
echo [1/3] Installing PyInstaller and jellyfish...
python -m pip install --upgrade pyinstaller jellyfish
if errorlevel 1 (
    echo WARNING: pip install encountered errors.
    echo Attempting to continue with whatever is already installed.
)

echo.
echo [2/3] Verifying jellyfish...
python -c "import jellyfish; print('  jellyfish OK')" 2>nul
if errorlevel 1 (
    echo   jellyfish not available -- difflib fallback will be used.
) else (
    echo   Jaro-Winkler name matching enabled.
)

echo.
echo [3/3] Building wikiCheck.exe...
pyinstaller --onefile --name wikiCheck --console wikiCheck.py
if errorlevel 1 (
    echo ERROR: PyInstaller build failed.
    exit /b 1
)

echo.
echo ============================================================
echo Build complete: dist\wikiCheck.exe
echo ============================================================
echo.
echo Usage examples (quotes optional):
echo   dist\wikiCheck.exe Mark Riccobono National Federation of the Blind
echo   dist\wikiCheck.exe Jacobus tenBroek disability rights
echo   dist\wikiCheck.exe Jamal Mazrui accessibility
echo   dist\wikiCheck.exe Stevie Wonder musician
echo   dist\wikiCheck.exe Battle of Gettysburg Civil War
echo   dist\wikiCheck.exe Americans with Disabilities Act 1990
echo   dist\wikiCheck.exe CRISPR gene editing technology
echo.
echo The report is saved as a .htm file in the current directory
echo and opened automatically in the default browser.
endlocal
