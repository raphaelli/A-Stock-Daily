@echo off
chcp 65001 >nul 2>&1
title A-Stock-Daily Web 管理后台

set BASE_DIR=%~dp0
set PYTHON=C:\Users\Administrator\.workbuddy\binaries\python\envs\default\Scripts\python.exe

cd /d "%BASE_DIR%"

echo ============================================
echo A-Stock-Daily Web 管理后台
echo 启动时间: %date% %time%
echo 工作目录: %BASE_DIR%
echo ============================================
echo.

:: 检查端口是否被占用
netstat -ano | findstr ":5000.*LISTENING" >nul 2>&1
if %errorlevel%==0 (
    echo [WARN] 端口 5000 已被占用，尝试释放...
    for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":5000.*LISTENING"') do (
        taskkill /F /PID %%a >nul 2>&1
        echo [OK] 已终止占用进程 PID=%%a
    )
    timeout /t 2 /nobreak >nul
)

:: 启动 Flask（前台运行，窗口关闭才退出）
echo [OK] 正在启动 Flask...
echo [OK] 访问地址: http://localhost:5000
echo [OK] 按 Ctrl+C 可停止服务
echo.
"%PYTHON%" web_app.py

echo.
echo [INFO] Flask 已退出，按任意键关闭窗口...
pause >nul
