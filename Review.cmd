@echo off
cd /d "%~dp0"
title Midway - Recording review
python -B review.py %1
if errorlevel 1 pause
