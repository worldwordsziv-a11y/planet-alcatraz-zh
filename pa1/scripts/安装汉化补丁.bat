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
echo   《地牢清洁工 / Planet Alcatraz》俄语原版汉化补丁 v1.1.4 安装器
echo ============================================================
echo 目标目录: %GAME_DIR%

if not exist "%GAME_DIR%\Erasers.exe" (
    echo [错误] 未在目标目录找到 Erasers.exe！
    echo 请将游戏文件夹拖拽到本脚本上，或传参/设置 PA1_GAME_DIR 指定 Steam 俄语版 PlanetAlcatraz 目录。
    pause
    exit /b 1
)

copy /Y "%~dp0d3d9.dll" "%GAME_DIR%\d3d9.dll" >nul
copy /Y "%~dp0media99.bm" "%GAME_DIR%\media99.bm" >nul

echo.
echo [完成] 已无损安装以下 2 个补丁文件（未修改任何原版文件）：
echo   - %GAME_DIR%\d3d9.dll    (32位 CJK 动态字库与中文换行/视频字幕渲染模块)
echo   - %GAME_DIR%\media99.bm  (全量中文文本 + 本地化主菜单/Logo 贴图)
echo.
echo 请通过 Steam 正常启动游戏（确认 Steam 游戏属性-语言为 Русский 俄语）。
echo 如需卸载，运行同目录下的“卸载汉化补丁.bat”或删除上述 2 个文件即可。
pause
