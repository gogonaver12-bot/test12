@echo off
chcp 65001 >nul
cd /d %~dp0
where python >nul 2>nul || (echo 파이썬이 없어요. https://www.python.org 에서 설치할 때 "Add to PATH" 체크 & pause & exit /b)
if not exist .venv (python -m venv .venv)
call .venv\Scripts\activate
pip install -q -r requirements.txt
if not exist .env (copy .env.example .env >nul & echo .env 파일에 무료 GEMINI_API_KEY 를 넣으면 품질이 좋아져요)
python -m bisa app
pause
