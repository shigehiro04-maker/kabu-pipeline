#!/bin/bash
cd "$(dirname "$0")"; while pgrep -f run_dl.sh >/dev/null; do sleep 20; done
echo "### $(date '+%T') jp nn"; ../.venv/bin/python -W ignore aip_dl_backtest.py jp nn || echo "### 失敗 jp nn"; echo "### $(date '+%T') 全部完了"
