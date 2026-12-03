@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" steel_product_app.py
if errorlevel 1 pause
