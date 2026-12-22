#!/bin/bash
# 予想とページの作り直し。 run_page.sh jp|us [train]   見本だけのときは AIP_OUT を付ける
cd "$(dirname "$0")"; P="../.venv/bin/python -W ignore"; T=$HOME/.cache/ai_yosou_venv/bin/python; m=$1; st(){ echo "## $(date '+%T') $*"; "$@" 2>&1 | grep -v -i -E "loading weights|warn"; }
if [ "$2" = train ]; then st $P aip_adopt_bt.py $m; st $P aip_dl_adopt.py $m; st $P aip_predict.py $m --train; st $P aip_predict.py $m --train-nn; st $P aip_summary.py $m; fi; st $P aip_predict.py $m --nn; st $P aip_predict.py $m
st $T aip_ts_backtest.py $m --latest; st $P aip_index.py ml $m --latest; st $T aip_index.py ts $m --latest
S=""; [ $m = us ] && S="$HOME/米国株分析/data/ai_yosou/ext/sentiment"; [ -d "$S" ] || S=""
st $P aip_trial.py $m $S; st $P aip_ref.py $m $S; st $P aip_page.py $m
