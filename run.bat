@echo off
setlocal
cd /d "%~dp0"

REM ---- backend venv -------------------------------------------------------
if not exist "backend\.venv\Scripts\python.exe" (
  echo [Asclepius] Creating backend virtualenv...
  python -m venv backend\.venv || goto :err
)

echo [Asclepius] Syncing backend dependencies...
"backend\.venv\Scripts\python.exe" -m pip install -q -r backend\requirements.txt || goto :err

echo [Asclepius] Starting API on http://localhost:8000 ...
start "Asclepius backend" cmd /k "cd /d %~dp0backend && .venv\Scripts\python.exe -m uvicorn app.main:app --port 8000"

REM ---- frontend -----------------------------------------------------------
if not exist "frontend\node_modules\" (
  echo [Asclepius] Installing frontend dependencies (first run)...
  pushd frontend
  call npm install || popd & goto :err
  popd
)

echo [Asclepius] Starting dashboard on http://localhost:5173 ...
start "Asclepius frontend" cmd /k "cd /d %~dp0frontend && npm run dev"

timeout /t 4 >nul
start "" http://localhost:5173

echo.
echo [Asclepius] Both processes launched in their own windows.
echo             Close those windows to stop, or run scripts\reset_db.ps1 to wipe sim data.
exit /b 0

:err
echo [Asclepius] Something failed - see output above.
exit /b 1
