@echo off
rem Tao bo cai gui khach, ket qua nam trong thu muc dist.
call "%~dp0chay.bat" --dong-goi %*
if errorlevel 1 exit /b 1
if not defined CI pause
