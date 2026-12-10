@echo off
cd /d "%~dp0\.."
python -m unittest discover -v -s tests -t .
