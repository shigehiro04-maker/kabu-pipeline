#!/bin/bash
# ==============================================================================
# run_moneyflow.sh — マネーフロー（資金の流れ）のページを更新する（2026-11-30 追加）
# ==============================================================================
#   単体で動かす:  bash ~/株分析/run_moneyflow.sh
#   run_daily.sh からも毎営業日呼ばれます。
#   Yahoo Finance（ETFの株価・出来高）と FRED（金利・流動性）から無料で取得 → 計算 →
#   data/charts/moneyflow.html と moneyflow_summary.json を作る。
#   ログ:  ~/株分析/logs/moneyflow_YYYYMM.log
# ==============================================================================
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
export MPLBACKEND=Agg
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR" || exit 1
mkdir -p logs
PY="$DIR/.venv/bin/python"
[ -x "$PY" ] || PY="$(command -v python3)"
LOG="$DIR/logs/moneyflow_$(date +%Y%m).log"
echo "================ $(date '+%F %T') ================" >> "$LOG"
if [ -t 1 ]; then
  "$PY" -u "$DIR/マネーフロー/run.py" "$@" 2>&1 | tee -a "$LOG"; rc=${PIPESTATUS[0]}
else
  "$PY" -u "$DIR/マネーフロー/run.py" "$@" >> "$LOG" 2>&1; rc=$?
fi
echo "終了コード: $rc" >> "$LOG"
if [ $rc -ne 0 ]; then
  echo "[$(date '+%F %T')] マネーフローの更新に失敗（logs/$(basename "$LOG")）" >> logs/run_daily.log
fi
exit $rc
