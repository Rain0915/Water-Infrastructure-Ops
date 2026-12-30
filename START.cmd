@echo off
cd /d "%~dp0"
runtime\python.exe -E -s -B -X utf8 portable.py
if errorlevel 1 pause
