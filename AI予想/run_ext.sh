#!/bin/bash
cd "$(dirname "$0")"; P=../.venv/bin/python
for a in "jp A" "jp B" "us A"; do echo "### $(date '+%T') $a"; $P -W ignore aip_ext_backtest.py $a || echo "### 失敗 $a"; done; echo "### $(date '+%T') 全部完了"
