@echo off
cd /d "%~dp0"
set "PY="
if exist ".venv_vision\Scripts\pythonw.exe" set "PY=.venv_vision\Scripts\python.exe"
if not defined PY python --version >nul 2>nul
if not defined PY if not errorlevel 1 set "PY=python"
if not defined PY py -3 --version >nul 2>nul
if not defined PY if not errorlevel 1 set "PY=py -3"
if not defined PY goto nopython
%PY% -X utf8 "摄像头桌宠.py" %*
if errorlevel 1 goto failed
exit /b 0

:nopython
echo [错误] 没有找到可用的 Python 3。
echo         请先安装 Python 3，并加入 PATH，然后重新双击本文件。
echo.
pause
exit /b 1

:failed
echo.
echo [提示] 桌宠没有正常结束。请把上面的错误信息截图发给开发者。
pause
exit /b 1
