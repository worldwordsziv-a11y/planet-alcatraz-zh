@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion
set "GAME_DIR=%~1"
if "%GAME_DIR%"=="" if not "%PA1_GAME_DIR%"=="" set "GAME_DIR=%PA1_GAME_DIR%"
if "%GAME_DIR%"=="" (
    for /f "tokens=2,*" %%A in ('reg query "HKCU\Software\Valve\Steam" /v SteamPath 2^>nul ^| find /i "SteamPath"') do set "STEAM_DIR=%%B"
    if defined STEAM_DIR (
        set "STEAM_DIR=!STEAM_DIR:/=\!"
        if exist "!STEAM_DIR!\steamapps\common\PlanetAlcatraz\Erasers.exe" set "GAME_DIR=!STEAM_DIR!\steamapps\common\PlanetAlcatraz"
    )
)
if "%GAME_DIR%"=="" set "GAME_DIR=C:\Program Files (x86)\Steam\steamapps\common\PlanetAlcatraz"

echo ============================================================
echo   《地牢清洁工 / Planet Alcatraz》汉化补丁卸载器
echo ============================================================
echo 目标目录: %GAME_DIR%
if exist "%GAME_DIR%\d3d9.dll" del /F /Q "%GAME_DIR%\d3d9.dll"
if exist "%GAME_DIR%\media99.bm" del /F /Q "%GAME_DIR%\media99.bm"
if exist "%GAME_DIR%\pa_zh.log" del /F /Q "%GAME_DIR%\pa_zh.log"
echo [完成] 已清理补丁文件，游戏已恢复为 100%% 纯净俄语原版。
pause
