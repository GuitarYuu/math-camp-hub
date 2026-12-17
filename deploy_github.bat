@echo off
rem Publish this project to GitHub Pages under the account that GitHub CLI is logged in to.
rem The website then stays online and updates itself every day, without this computer.
rem
rem Needs GitHub CLI (already installed for the current user if this folder exists):
rem   %LOCALAPPDATA%\Programs\GitHub CLI\bin\gh.exe      otherwise:  winget install GitHub.cli
rem First run asks you to log in once (open the printed URL yourself and enter the code;
rem no browser window is opened automatically).
setlocal
cd /d "%~dp0"

set "GH=gh"
where gh >nul 2>nul || if exist "%LOCALAPPDATA%\Programs\GitHub CLI\bin\gh.exe" set "GH=%LOCALAPPDATA%\Programs\GitHub CLI\bin\gh.exe"
"%GH%" --version >nul 2>nul || (echo [ERROR] GitHub CLI not found. Install it:  winget install GitHub.cli & pause & exit /b 1)

"%GH%" auth status >nul 2>nul
if errorlevel 1 (
  echo Log in to GitHub: open the URL printed below in your own browser and enter the code.
  set BROWSER=echo
  call "%GH%" auth login --git-protocol https --web --scopes workflow
  if errorlevel 1 ( echo [ERROR] login failed & pause & exit /b 1 )
)

for /f "delims=" %%i in ('"%GH%" api user --jq .login') do set LOGIN=%%i
if not defined LOGIN ( echo [ERROR] cannot get GitHub user name & pause & exit /b 1 )

set /p REPO=Repository name [press Enter for math-camp-hub]:
if "%REPO%"=="" set REPO=math-camp-hub

git init -q -b main 2>nul
git config user.name >nul 2>nul || git config user.name %LOGIN%
git config user.email >nul 2>nul || for /f "delims=" %%i in ('"%GH%" api user --jq .id') do git config user.email %%i+%LOGIN%@users.noreply.github.com
git add -A
git diff --cached --quiet || git commit -q -m "Publish"

echo.
echo Publishing %LOGIN%/%REPO% ...
rem git push is often reset on some networks; fall back to the GitHub REST API.
"%GH%" repo create %REPO% --public --source=. --remote=origin --push 2>nul
if errorlevel 1 (
  git remote get-url origin >nul 2>nul || git remote add origin https://github.com/%LOGIN%/%REPO%.git
  python tools\gh_api_push.py --repo %LOGIN%/%REPO%
)
if errorlevel 1 ( echo [ERROR] publish failed & pause & exit /b 1 )

rem Enable GitHub Pages with "GitHub Actions" as the source (ignore error if already enabled)
"%GH%" api -X POST repos/{owner}/{repo}/pages -f build_type=workflow >nul 2>nul

echo Running crawl + deploy on GitHub ...
"%GH%" workflow run daily-crawl.yml
timeout /t 10 /nobreak >nul
for /f "delims=" %%i in ('"%GH%" run list --workflow daily-crawl.yml --limit 1 --json databaseId --jq ".[0].databaseId"') do set RUN=%%i
if defined RUN "%GH%" run watch %RUN% --exit-status

echo.
echo Done. Website address:
"%GH%" api repos/{owner}/{repo}/pages --jq .html_url
pause
