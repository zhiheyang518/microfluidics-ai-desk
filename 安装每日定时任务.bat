@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "TASK_NAME=AI_Microfluidics_Daily_Fetch"
set "RUN_TIME=08:30"
set "CMD=\"%~dp0立即抓取更新.bat\" --silent"

echo 正在注册 Windows 每日定时抓取任务...
echo 任务名称: %TASK_NAME%
echo 触发时间: 每天 %RUN_TIME%
echo 执行脚本: %~dp0立即抓取更新.bat
echo.
schtasks /Create /F /SC DAILY /ST %RUN_TIME% /TN "%TASK_NAME%" /TR "%CMD%"
if errorlevel 1 (
  echo 注册失败，请尝试右键“以管理员身份运行”，或在任务计划程序中手动创建。
) else (
  echo 注册成功！每天 %RUN_TIME% 将自动抓取最新论文与资讯（若已配置大模型与推送通道，将同步精读并推送）。
)
pause
