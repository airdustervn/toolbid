@echo off
title Cai dat Tool Bid
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0cai_dat.ps1"
