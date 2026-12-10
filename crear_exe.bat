@echo off
REM Genera InformesCobranza.exe (un solo archivo, sin consola). Ejecutar en Windows con Python 3.10+ instalado.
python -m pip install --upgrade pip
python -m pip install -r requirements.txt pyinstaller
python -m PyInstaller --noconfirm --onefile --windowed --name InformesMarinaVital ^
  --add-data "assets\marina_vital_logo.png;assets" ^
  --add-data "assets\marina_vital_template.xlsx;assets" app.py
echo.
echo Listo: el programa esta en la carpeta dist\InformesMarinaVital.exe
pause
