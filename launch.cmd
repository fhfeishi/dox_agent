@echo off
rem ------------------------------------------------------------
rem dox_agent Windows launcher; equivalent to launch.sh
rem ------------------------------------------------------------
chcp 65001 >nul
setlocal
set "PYTHONUTF8=1"

rem Use paths without brackets in this section: cmd parses rem lines
rem inside parenthesized blocks.
cd /d "%~dp0"
set "PROJECT_ROOT=%CD%"

rem Without .env the model key and paths fall back to defaults: warn instead of failing silently.
if not exist "%PROJECT_ROOT%\.env" echo No .env found; copy .env.example to .env and fill in the model key.

rem Set PORT/HOST before the preflight: launcher.py check reads the same
rem variables, and its own fallback is 8000.
if not defined PORT set "PORT=8000"
if not defined HOST set "HOST=127.0.0.1"

rem ------------------------------------------------------------
rem Basic dependencies: uv and Node.js are installed automatically when
rem missing, per user and without admin rights, into DOX_TOOLS_DIR
rem (default %LOCALAPPDATA%\dox_agent). The system PATH is not changed;
rem later runs pick the tools up from that directory.
rem ------------------------------------------------------------

if not defined DOX_TOOLS_DIR set "DOX_TOOLS_DIR=%LOCALAPPDATA%\dox_agent"
if exist "%DOX_TOOLS_DIR%\uv\uv.exe" set "PATH=%DOX_TOOLS_DIR%\uv;%PATH%"
if exist "%DOX_TOOLS_DIR%\node\node.exe" set "PATH=%DOX_TOOLS_DIR%\node;%PATH%"

where uv >nul 2>nul
if errorlevel 1 call :install_uv
if errorlevel 1 exit /b 1

where npm >nul 2>nul
if errorlevel 1 call :install_node
if errorlevel 1 exit /b 1

rem ------------------------------------------------------------
rem Python virtual environment
rem
rem Priority:
rem   1. the active VIRTUAL_ENV
rem   2. DOX_AGENT_VENV
rem   3. .venv in the project root
rem
rem An existing environment is never rebuilt. Only a missing target
rem directory is created. This differs from launch.sh only in layout:
rem Windows environments use Scripts\python.exe.
rem ------------------------------------------------------------

set "runtime="
if defined VIRTUAL_ENV set "runtime=%VIRTUAL_ENV%"
if not defined runtime if defined DOX_AGENT_VENV set "runtime=%DOX_AGENT_VENV%"
if not defined runtime set "runtime=%PROJECT_ROOT%\.venv"

rem Normalize forward slashes and relative paths against the project root.
rem Drive-letter paths (D:\...) and UNC paths (\...) are already absolute;
rem only bare relative paths get rooted under the project.
set "runtime=%runtime:/=\%"
set "ABS_PATH="
if "%runtime:~0,1%"=="\" set "ABS_PATH=1"
if "%runtime:~1,1%"==":" set "ABS_PATH=1"
if not defined ABS_PATH set "runtime=%PROJECT_ROOT%\%runtime%"
set "ABS_PATH="

if exist "%runtime%" (
  if not exist "%runtime%\Scripts\python.exe" (
    echo The environment directory exists but has no usable Python:
    echo   %runtime%
    echo To avoid overwriting it, this launcher never rebuilds that directory.
    echo Check or delete it manually, then run this script again.
    exit /b 1
  )
) else (
  echo No virtual environment found, creating: %runtime%
  call uv venv --seed --python=3.12 "%runtime%"
  if errorlevel 1 exit /b 1
)

rem Do not add the trailing backslash that for /f would escape out of.
for %%I in ("%runtime%") do set "runtime=%%~fI"
set "python=%runtime%\Scripts\python.exe"

rem ------------------------------------------------------------
rem Python version check
rem ------------------------------------------------------------

call "%python%" -c "import sys; sys.exit('virtual environment needs Python 3.12+, current: ' + '.'.join(map(str, sys.version_info[:3]))) if sys.version_info < (3, 12) else None"
if errorlevel 1 exit /b 1

echo Using virtual environment: %runtime%
for /f "delims=" %%V in ('""%python%" --version"') do echo Python: %%V

rem ------------------------------------------------------------
rem Frontend: build only when the sources changed since the last build,
rem before the port check, since a running service serves the new build too
rem (hash of src, index.html, package*.json and vite/tsconfig, recorded in
rem frontend\dist\.dox-build); REBUILD_FRONTEND=1 forces a build.
rem npm ci runs only when package-lock.json changed since the last install
rem (stamp file in node_modules). A failed build reinstalls dependencies
rem once, e.g. when node_modules came from another platform.
rem ------------------------------------------------------------

call "%python%" src\launcher.py frontend check
if not errorlevel 1 goto frontend_done
pushd frontend
fc /b package-lock.json node_modules\.dox-lock >nul 2>nul
if errorlevel 1 call :npm_install
if errorlevel 1 (popd & exit /b 1)
echo Building the frontend ...
call npm run build
if errorlevel 1 (
  echo Frontend build failed; reinstalling dependencies and retrying once.
  call :npm_install
  if not errorlevel 1 call npm run build
)
if errorlevel 1 (set "built=0") else (set "built=1")
if "%built%"=="0" (
  if exist "dist\index.html" (
    echo Frontend build failed; serving the previous build in frontend\dist.
  ) else (
    echo Frontend build failed and no previous build exists.
    popd
    exit /b 1
  )
)
popd
if "%built%"=="1" call "%python%" src\launcher.py frontend stamp
:frontend_done

rem ------------------------------------------------------------
rem First-run initialisation (idempotent)
rem
rem The accounts store lives in .local\, which is not in the repository,
rem so a fresh machine has no administrators and nobody can open the
rem admin consoles. launcher.py seed creates the three accounts and the
rem department/section labels, and prints only when it actually did
rem something. Running it on every start is safe: it skips accounts that
rem already exist and only fills in labels that are missing.
rem
rem A failure must not stop the service: the page still works read-only.
rem ------------------------------------------------------------

call "%python%" src\launcher.py seed
if errorlevel 1 echo Warning: first-run initialisation failed; continuing without it.

rem ------------------------------------------------------------
rem Preflight check
rem ------------------------------------------------------------

call "%python%" src\launcher.py check
set "result=%errorlevel%"

if "%result%"=="10" (
  rem Already running: open the page; OPEN_BROWSER=0 skips it.
  call "%python%" src\launcher.py open
  exit /b 0
)
if not "%result%"=="0" exit /b %result%

rem ------------------------------------------------------------
rem Auxiliary services
rem ------------------------------------------------------------

call "%python%" src\launcher.py web
if errorlevel 1 exit /b 1

rem for /f clauses choke on parentheses in inline Python; use the exit code instead.
set "embedding_enabled=0"
"%python%" -c "from src.agent.config import get_settings; import sys; sys.exit(0 if get_settings().embedding_path.strip() else 1)"
if not errorlevel 1 set "embedding_enabled=1"

if "%embedding_enabled%"=="1" (
  call "%python%" src\launcher.py embedding
  if errorlevel 1 exit /b 1
)

rem ------------------------------------------------------------
rem Main service
rem ------------------------------------------------------------

rem Model preflight: endpoint and model name, always direct; a failure only warns.
call "%python%" src\launcher.py model
if errorlevel 1 echo Model check failed; the service still starts. Recheck it in the admin settings.

echo Open http://%HOST%:%PORT%
rem Open the default browser once the service answers; set OPEN_BROWSER=0 to skip.
start "" /b "%python%" src\launcher.py open
rem Ctrl+C stops at once without waiting for running reviews or reports (launcher.py serve).
call "%python%" src\launcher.py serve
exit /b %errorlevel%

rem ------------------------------------------------------------
rem Subroutines
rem ------------------------------------------------------------

:install_uv
echo uv was not found; installing it into %DOX_TOOLS_DIR%\uv ...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$env:UV_INSTALL_DIR='%DOX_TOOLS_DIR%\uv'; $env:UV_NO_MODIFY_PATH='1'; irm https://astral.sh/uv/install.ps1 | iex"
if not exist "%DOX_TOOLS_DIR%\uv\uv.exe" (
  echo Could not install uv. Install it from https://docs.astral.sh/uv/ and run launch.cmd again.
  exit /b 1
)
set "PATH=%DOX_TOOLS_DIR%\uv;%PATH%"
exit /b 0

:install_node
echo Node.js was not found; installing a portable LTS into %DOX_TOOLS_DIR%\node ...
powershell -NoProfile -ExecutionPolicy Bypass -File "%PROJECT_ROOT%\scripts\install_node.ps1" -Dest "%DOX_TOOLS_DIR%\node"
if not exist "%DOX_TOOLS_DIR%\node\npm.cmd" (
  echo Could not install Node.js. Install it from https://nodejs.org/ and run launch.cmd again.
  exit /b 1
)
set "PATH=%DOX_TOOLS_DIR%\node;%PATH%"
exit /b 0

:npm_install
echo Installing frontend dependencies (npm ci) ...
call npm ci
if errorlevel 1 exit /b 1
copy /y package-lock.json node_modules\.dox-lock >nul
exit /b 0
