@echo off
rem Double-click to pick cards, paste a list or open a deck, and get a print-ready PDF.
where python >nul 2>nul || (echo Python is not installed. & pause & exit /b 1)
start "Print Cards" /min python "%~dp0tools\mse\print_window.py"
