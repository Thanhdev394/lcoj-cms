@echo off
setlocal
wsl -d CMS-PhongThi -- sudo bash /opt/lcoj-cms/core/manage_services.sh stop
if errorlevel 1 (echo Services did not stop cleanly. WSL remains running. & exit /b 1)
wsl -d CMS-PhongThi -- sudo service postgresql stop
if errorlevel 1 (echo PostgreSQL did not stop. WSL remains running. & exit /b 1)
wsl --shutdown
if errorlevel 1 exit /b 1
echo Exam services stopped.
