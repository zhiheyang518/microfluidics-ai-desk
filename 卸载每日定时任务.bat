@echo off
chcp 65001 >nul
set "TASK_NAME=AI_Microfluidics_Daily_Fetch"
schtasks /Delete /F /TN "%TASK_NAME%"
if errorlevel 1 (
  echo 未找到已注册的定时任务或卸载失败。
) else (
  echo 已卸载每日定时任务：%TASK_NAME%
)
pause
