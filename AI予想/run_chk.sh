#!/bin/bash
cd "$(dirname "$0")"; P="../.venv/bin/python -W ignore"; S=~/米国株分析/data/ai_yosou/ext/sentiment; export AIP_HIST=1
U="$HOME/米国株分析/Claude outputs/ai_preview/us"; J="$HOME/株分析/Claude outputs/ai_preview/jp"
$P aip_ref.py us $S; $P aip_ref.py jp; AIP_OUT="$U" $P aip_page.py us; AIP_OUT="$J" $P aip_page.py jp
$P aip_site.py us preview "$U" AAPL NVDA MSFT KO | tail -1; $P aip_site.py jp preview "$J" 7203 6758 9984 1301 | tail -1; echo 完了
