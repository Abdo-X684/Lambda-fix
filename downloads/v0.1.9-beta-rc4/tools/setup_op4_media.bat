@echo off
setlocal EnableExtensions EnableDelayedExpansion
title Opposing Force music setup for gearbox

REM Run after extracting this package into the Half-Life installation folder.
for %%I in ("%~dp0..") do set "HLROOT=%%~fI"
set "MODDIR=%HLROOT%\gearbox_addon"
set "DEST=%MODDIR%\media"
if not exist "%MODDIR%\liblist.gam" (
  echo ERROR: gearbox_addon was not found beside the tools folder.
  exit /b 1
)
if not exist "%DEST%" mkdir "%DEST%"
set "COUNT=0"
for %%S in ("%HLROOT%\gearbox\media" "%HLROOT%\gearbox_downloads\media" "%HLROOT%\gearbox_hd\media") do (
  if exist "%%~S\*.mp3" (
    echo Copying original OP4 MP3 files from %%~S ...
    for %%F in ("%%~S\*.mp3") do (
      if not exist "%DEST%\%%~nxF" copy /Y "%%~F" "%DEST%\%%~nxF" >nul
      set /A COUNT+=1
    )
  )
)
if "!COUNT!"=="0" (
  echo ERROR: no original Opposing Force MP3 files found under gearbox/media.
  echo No music was downloaded or fabricated.
  exit /b 1
)
echo Done. Original OP4 music is in gearbox_addon\media.
echo Launch with: hl.exe -game gearbox_addon -console
exit /b 0
