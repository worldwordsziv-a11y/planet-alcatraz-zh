@echo off
chcp 65001 >nul
setlocal
set "DEFAULT_GAME=d:\steam\steamapps\common\PlanetAlcatraz"
set "GAME_DIR=%~1"
if "%GAME_DIR%"=="" set "GAME_DIR=%DEFAULT_GAME%"

echo ============================================================
echo   《地牢清洁工 / Planet Alcatraz》汉化补丁卸载器
echo ============================================================
if exist "%GAME_DIR%\d3d9.dll" del /F /Q "%GAME_DIR%\d3d9.dll"
if exist "%GAME_DIR%\media99.bm" del /F /Q "%GAME_DIR%\media99.bm"
if exist "%GAME_DIR%\pa_zh.log" del /F /Q "%GAME_DIR%\pa_zh.log"
echo [完成] 已清理补丁文件，游戏已恢复为 100%% 纯净俄语原版。
pause
