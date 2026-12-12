@echo off
setlocal
net session >nul 2>&1 || (echo Please run as Administrator. & exit /b 1)
where wsl >nul 2>&1 || (echo WSL is not installed. & exit /b 1)
powershell -NoProfile -Command "$names = (wsl.exe -l -q) -replace [char]0, ''; if ($names -contains 'CMS-PhongThi') { exit 0 } else { exit 1 }"
if errorlevel 1 (
  set "TAR=D:\CMS-PhongThi.tar"
  if not exist "D:\CMS-PhongThi.tar" call set "TAR=%%~dp0CMS-PhongThi.tar"
  call if not exist "%%TAR%%" (echo WSL archive not found. & exit /b 1)
  if not exist "C:\WSL\CMS-PhongThi" mkdir "C:\WSL\CMS-PhongThi"
  call wsl --import CMS-PhongThi C:\WSL\CMS-PhongThi "%%TAR%%" --version 2
  if errorlevel 1 exit /b 1
)
for %%P in (8888 8890 8891) do (
  netsh advfirewall firewall delete rule name="LCOJ TCP %%P" >nul 2>&1
  netsh advfirewall firewall add rule name="LCOJ TCP %%P" dir=in action=allow protocol=TCP localport=%%P profile=any remoteip=LocalSubnet
  if errorlevel 1 exit /b 1
)
echo WSL and LAN firewall setup complete.
