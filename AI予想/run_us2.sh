#!/bin/bash
cd "$(dirname "$0")"; P="../.venv/bin/python -W ignore"
while pgrep -f "aip_fetch_ext.py splits" >/dev/null; do sleep 3; done
grep -q "分割・併合" ../logs/ai_yosou_splits.log || { echo "### 失敗 splits"; exit 1; }
$P - <<'PY'
import json; d=json.load(open("adopt.json")); d["us"]={}; json.dump(d,open("adopt.json","w"),ensure_ascii=False)
PY
echo "### $(date '+%T') us A"; $P aip_ext_backtest.py us A || echo "### 失敗"; echo "### $(date '+%T') 全部完了"
