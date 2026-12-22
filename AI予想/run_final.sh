#!/bin/bash
cd "$(dirname "$0")"; P="../.venv/bin/python -W ignore"; export AIP_HIST=1
U="$HOME/米国株分析/Claude outputs/ai_preview/us"; J="$HOME/株分析/Claude outputs/ai_preview/jp"
AIP_OUT="$U" bash run_page.sh us train; $P aip_site.py us preview "$U" AAPL NVDA MSFT KO | tail -2
AIP_OUT="$J" $P aip_page.py jp; $P aip_site.py jp preview "$J" 7203 6758 9984 1301 | tail -2; $P check_leak.py us; echo "## 全部完了"
