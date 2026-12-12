@echo off
setlocal EnableExtensions
net session >nul 2>&1 || (echo Please run as Administrator. & exit /b 1)
set "THEMIS=D:\PhongThi\Themis"
set "THEMIS_WSL=/mnt/d/PhongThi/Themis"
if not exist D:\ (
 set "THEMIS=C:\PhongThi\Themis"
 set "THEMIS_WSL=/mnt/c/PhongThi/Themis"
)
if not exist "%THEMIS%\Tasks" mkdir "%THEMIS%\Tasks"
if not exist "%THEMIS%\Submit\Logs\Archive" mkdir "%THEMIS%\Submit\Logs\Archive"
if errorlevel 1 exit /b 1
start "" /min wsl -d CMS-PhongThi -u root -- sleep infinity
set "WSL_IP="
for /f "tokens=1" %%I in ('wsl -d CMS-PhongThi -- hostname -I') do if not defined WSL_IP set "WSL_IP=%%I"
if not defined WSL_IP (echo Could not find WSL IP. & exit /b 1)
for %%P in (8888 8890 8891) do (
 netsh interface portproxy delete v4tov4 listenaddress=0.0.0.0 listenport=%%P >nul 2>&1
 netsh interface portproxy add v4tov4 listenaddress=0.0.0.0 listenport=%%P connectaddress=%WSL_IP% connectport=%%P
 if errorlevel 1 exit /b 1
)
rem Admin binds WSL loopback, so a portproxy to the WSL LAN IP cannot reach it.
rem WSL localhost forwarding must be enabled for 127.0.0.1:8889.
wsl -d CMS-PhongThi -u root -- bash /opt/lcoj-cms/core/manage_services.sh start --themis-dir "%THEMIS_WSL%"
if errorlevel 1 (echo Failed to start services. & exit /b 1)
echo LAN IPv4 addresses:
powershell -NoProfile -Command "foreach ($x in (Get-NetIPAddress -AddressFamily IPv4)) { if ($x.IPAddress -notmatch '^(127\.|169\.254\.)') { $x.IPAddress } }"
echo Student: http://LAN-IP:8888
echo Scoreboard: http://LAN-IP:8890
start "" http://127.0.0.1:8889
start "" http://127.0.0.1:8890
