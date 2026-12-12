@echo off
setlocal
net session >nul 2>&1 || (echo Please run as Administrator. & exit /b 1)
wsl -d CMS-PhongThi -u root -- bash /opt/lcoj-cms/core/manage_services.sh stop
if errorlevel 1 (echo Services did not stop cleanly. WSL remains running. & exit /b 1)
wsl -d CMS-PhongThi -u root -- service postgresql stop
if errorlevel 1 (echo PostgreSQL did not stop. WSL remains running. & exit /b 1)
for %%P in (8888 8890 8891) do (
 netsh interface portproxy delete v4tov4 listenaddress=0.0.0.0 listenport=%%P >nul 2>&1
)
wsl --terminate CMS-PhongThi
if errorlevel 1 exit /b 1
echo Exam services stopped.
