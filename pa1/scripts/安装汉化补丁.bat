@echo off
chcp 65001 >nul
setlocal
set "DEFAULT_GAME=d:\steam\steamapps\common\PlanetAlcatraz"
set "GAME_DIR=%~1"
if "%GAME_DIR%"=="" set "GAME_DIR=%DEFAULT_GAME%"

echo ============================================================
echo   《地牢清洁工 / Planet Alcatraz》俄语原版汉化补丁 v1.0 安装器
echo ============================================================
echo 目标目录: %GAME_DIR%

if not exist "%GAME_DIR%\Erasers.exe" (
    echo [错误] 未在目标目录找到 Erasers.exe！
    echo 请将本脚本拖拽或传参指定您的 Steam 俄语版 PlanetAlcatraz 目录。
    pause
    exit /b 1
)

copy /Y "%~dp0d3d9.dll" "%GAME_DIR%\d3d9.dll" >nul
copy /Y "%~dp0media99.bm" "%GAME_DIR%\media99.bm" >nul

echo.
echo [完成] 已无损安装以下 2 个补丁文件（未修改任何原版文件）：
echo   - %GAME_DIR%\d3d9.dll    (32位 CJK 动态字库与中文换行渲染模块)
echo   - %GAME_DIR%\media99.bm  (全量中文文本 + 本地化主菜单/Logo 贴图)
echo.
echo 请通过 Steam 正常启动游戏（确认 Steam 游戏属性-语言为 Русский 俄语）。
echo 如需卸载，运行同目录下的“卸载汉化补丁.bat”或删除上述 2 个文件即可。
pause
