@echo off
rem Cai thu vien (lan dau hoac khi co thay doi) roi mo phan mem.
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
for %%V in (3.13 3.12 3.14) do (
    py -%%V -c "" >nul 2>&1 && (
        py -%%V tools\dev.py %*
        goto done
    )
)
python -c "import sys; sys.exit(not (3, 12) <= sys.version_info < (3, 15))" >nul 2>&1 && (
    python tools\dev.py %*
    goto done
)
echo Can cai Python 3.13 ban 64-bit: https://www.python.org/downloads/windows/
echo Khi cai, nho danh dau "Add python.exe to PATH".
pause
exit /b 1
:done
if errorlevel 1 (
    if not defined CI pause
    exit /b 1
)
