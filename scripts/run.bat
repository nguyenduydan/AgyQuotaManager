@echo off
chcp 65001 >nul
cd /d "%~dp0"
where pythonw >nul 2>&1 && (start "" pythonw app\agyquota.py & exit /b 0)
where python >nul 2>&1 && (start "" /min python app\agyquota.py & exit /b 0)
echo [Agy Quota] Khong tim thay Python. Vui long cai dat Python 3.10+ va chon "Add Python to PATH".
pause
exit /b 1
