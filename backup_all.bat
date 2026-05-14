@echo off
setlocal

set "SRC=E:\Tasheed 2027"
set "DEST=E:\Tasheed 2027\backups"

if not exist "%DEST%" mkdir "%DEST%"

for /f "tokens=1-4 delims=/ " %%a in ('date /t') do set "d=%%c-%%b-%%a"
for /f "tokens=1-2 delims=:" %%a in ('time /t') do set "t=%%a%%b"
set "TS=%d%_%t%"
set "ZIP=%DEST%\tasheed_full_backup_%TS%.zip"

echo Creating: "%ZIP%"

powershell -NoProfile -ExecutionPolicy Bypass -Command "& { Add-Type -AssemblyName 'System.IO.Compression.FileSystem'; if(Test-Path -LiteralPath '%ZIP%'){Remove-Item -LiteralPath '%ZIP%' -Force}; [System.IO.Compression.ZipFile]::CreateFromDirectory('%SRC%', '%ZIP%'); }"
echo Backup completed.
pause

