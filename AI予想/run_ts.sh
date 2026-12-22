#!/bin/bash
# 検証と最初の予想を順に1つずつ（Mac のメモリが 8GB なので同時に動かさない）
cd "$(dirname "$0")"; T=$HOME/.cache/ai_yosou_venv/bin/python; P=../.venv/bin/python
st(){ echo "### $(date '+%T') $*"; "$@" || echo "### 失敗 $*"; }
st $T aip_index.py ts
st $T aip_ts_backtest.py jp --latest
st $T aip_ts_backtest.py us --latest
st $P aip_predict.py us --train
st $P aip_summary.py idx
st $T aip_ts_backtest.py jp
st $P aip_summary.py jp
st $T aip_ts_backtest.py us
st $P aip_summary.py us
echo "### $(date '+%T') 全部完了"
