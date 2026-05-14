@echo off
cd /d "E:\Tasheed 2027"
if exist venv\Scripts\activate.bat call venv\Scripts\activate.bat
python app.py
pause

