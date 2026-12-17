@echo off
rem One-click publish to GitHub Pages (website stays online and updates itself daily).
rem Needs GitHub CLI:  winget install GitHub.cli
rem First run asks you to log in once (a browser page with a one-time code).
setlocal
cd /d "%~dp0"
chcp 65001 >nul

where gh >nul 2>nul
if errorlevel 1 (
  echo [ERROR] GitHub CLI not found. Install it first:  winget install GitHub.cli
  pause & exit /b 1
)

gh auth status >nul 2>nul
if errorlevel 1 (
  echo You need to log in to GitHub once. A browser page will NOT be opened automatically;
  echo open the printed URL yourself and enter the code.
  set BROWSER=echo
  call gh auth login --git-protocol https --web
  if errorlevel 1 ( echo [ERROR] login failed & pause & exit /b 1 )
)

for /f "delims=" %%i in ('gh api user --jq .login') do set LOGIN=%%i
if not defined LOGIN ( echo [ERROR] cannot get GitHub user name & pause & exit /b 1 )

set /p REPO=Repository name [%LOGIN%/____, press Enter for math-camp-hub]: 
if "%REPO%"=="" set REPO=math-camp-hub

git init -q 2>nul
git config user.name >nul 2>nul || git config user.name %LOGIN%
git config user.email >nul 2>nul || git config user.email %LOGIN%@users.noreply.github.com
git add -A
git diff --cached --quiet || git commit -q -m "Publish"

git remote get-url origin >nul 2>nul
if errorlevel 1 (
  gh repo create %REPO% --public --source=. --remote=origin --push
) else (
  git push -q -u origin HEAD
)
if errorlevel 1 ( echo [ERROR] push failed & pause & exit /b 1 )

rem Enable GitHub Pages with "GitHub Actions" as the source (ignore error if already enabled)
gh api -X POST repos/{owner}/{repo}/pages -f build_type=workflow >nul 2>nul

echo.
echo Running the first crawl + deploy...
gh workflow run daily-crawl.yml
timeout /t 8 /nobreak >nul
for /f "delims=" %%i in ('gh run list --workflow daily-crawl.yml --limit 1 --json databaseId --jq ".[0].databaseId"') do set RUN=%%i
if defined RUN gh run watch %RUN% --exit-status

echo.
echo Done. Website address:
gh api repos/{owner}/{repo}/pages --jq .html_url
pause
