@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "UV_EXE=uv"
where uv >nul 2>nul
if errorlevel 1 (
  if exist "%USERPROFILE%\.local\bin\uv.exe" set "UV_EXE=%USERPROFILE%\.local\bin\uv.exe"
)
echo 正在启动 AI + 微流控 信息咨询台本地服务...
echo 浏览器打开后可直接阅读原文、一键抓取最新数据、调用 AI 五维精读与多篇对比。
echo.
"%UV_EXE%" run --no-project --with trafilatura --with zhconv python server.py --open --fetch-if-empty
if errorlevel 1 (
  echo.
  echo 未检测到 uv，尝试使用系统 python 启动...
  python server.py --open --fetch-if-empty
)
pause
