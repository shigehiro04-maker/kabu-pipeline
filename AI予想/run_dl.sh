#!/bin/bash
cd "$(dirname "$0")"; P="../.venv/bin/python -W ignore"
for m in jp us; do for md in gbm nn; do echo "### $(date '+%T') $m $md"; $P aip_dl_backtest.py $m $md || { echo "### 失敗 $m $md"; break; }; done; done; echo "### $(date '+%T') 全部完了"
