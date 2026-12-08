@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "UV_EXE=uv"
where uv >nul 2>nul
if errorlevel 1 (
  if exist "%USERPROFILE%\.local\bin\uv.exe" set "UV_EXE=%USERPROFILE%\.local\bin\uv.exe"
)
echo 正在抓取 OpenAlex / PubMed / HuggingFace / 期刊与行业 RSS...
"%UV_EXE%" run --no-project --with trafilatura --with zhconv python fetcher.py
if errorlevel 1 python fetcher.py
echo.
echo 更新完成，数据已写入 data\items.json、data\items.js 与 data\feeds.opml。
if "%1"=="" pause
