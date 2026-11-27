@echo off
REM Telegram trading group -> Delta Exchange.
REM   run_trade_agent.bat            dry run (parses and reports only)
REM   run_trade_agent.bat --live     place real orders
REM   run_trade_agent.bat --check    verify keys, products and balance
cd /d "%~dp0"
if not exist venv\Scripts\python.exe (
    echo venv not found. Create it with: python -m venv venv
    exit /b 2
)
venv\Scripts\python.exe -m trade_sync.main %*
