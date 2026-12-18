@echo off
cd /d "%~dp0"
title Midway - Mystery Shuffle
python -B midway.py
if errorlevel 1 pause
