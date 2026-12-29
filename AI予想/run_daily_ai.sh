#!/bin/bash
# AI予想の毎日の更新（2026-12-22）。各版の run_daily.sh から呼ぶ。
#   run_daily_ai.sh jp|us        銘柄と指数の予想 → ページ・ダッシュボード用の per/・スクリーニング用の screen.json
#   run_daily_ai.sh jp|us idx    指数の予想とページだけ作り直す（東証版：主要指数を取り直した後）
# 失敗しても日次更新は止めない（各版の logs/run_daily.log に1行残す）。記録は logs/ai_yosou_daily.log。
# 時系列AI（Chronos）は専用の環境 ~/.cache/ai_yosou_venv（AIP_TS_PY で変えられる）。無ければ時系列AIは前回の予想のまま。
cd "$(dirname "$0")" || exit 1
m="$1"; part="${2:-all}"
case "$m" in jp) B="$HOME/株分析";; us) B="$HOME/米国株分析";; *) echo "jp か us"; exit 2;; esac
P="$HOME/株分析/.venv/bin/python"; T="${AIP_TS_PY:-$HOME/.cache/ai_yosou_venv/bin/python}"
mkdir -p "$B/logs"; LOG="$B/logs/ai_yosou_daily.log"
note() { echo "[$(date '+%F %T')] AI予想: $*" >> "$B/logs/run_daily.log"; }
st() {   # 失敗したら、どのプログラムかと出力の最後の3行を run_daily.log に残す
  local nm a; for a in "$@"; do case "$a" in *.py) nm="$(basename "$a")";; esac; done
  local t="$LOG.step"; echo "## $(date '+%F %T') $m $*" >> "$LOG"
  "$@" > "$t" 2>&1; local rc=$?; cat "$t" >> "$LOG"
  if [ $rc -ne 0 ]; then note "$nm $(echo "$*" | grep -o -- '--[a-z-]*' | tr '\n' ' ')に失敗：$(grep -v '^\s*$' "$t" | tail -3 | tr '\n' ' ' | cut -c1-400)"; fi
  rm -f "$t"; return $rc
}
if [ ! -f "$B/data/ai_yosou/models/meta.json" ]; then note "学習済みモデルが無いので作りません"; exit 0; fi
# 予備のサーバー（macos-15-intel）には torch が無い：予想は作り直さず、前回の予想のままページと per/ だけ作る
if ! "$P" -c 'import importlib.util as u, sys; sys.exit(u.find_spec("torch") is None)'; then
  note "torch が無い環境なので、前回の予想のまま表示します"
  st "$P" -W ignore aip_page.py "$m"; exit 0
fi
TSOK=1; [ -x "$T" ] || { TSOK=0; note "時系列AIの環境が無いので、時系列AIは前回の予想のまま"; }
if [ "$part" != idx ]; then
  if [ "$m" = us ]; then   # 米国の材料：SEC の差分は毎日、FINRA は新しい回があれば、分割・併合は月曜
    st "$P" -W ignore aip_fetch_ext.py sec_update
    st "$P" -W ignore aip_fetch_ext.py finra
    [ "$(date +%u)" = 1 ] && st "$P" -W ignore aip_fetch_ext.py splits
  fi
  # 材料つきの時系列AI（Kaggle の無料 GPU、10分前後）を裏で始める。ほかの予想と同時に進め、下で待つ（PREREG_予想の幅3.md。2026-12-25）
  KP=""; if [ -n "${KAGGLE_API_TOKEN:-}" ]; then "$P" -W ignore aip_band3_daily.py "$m" run > "$LOG.band3" 2>&1 & KP=$!; fi
  st "$P" -W ignore aip_predict.py "$m" --nn && st "$P" -W ignore aip_predict.py "$m"
  [ $TSOK = 1 ] && st "$T" -W ignore aip_ts_backtest.py "$m" --latest
  # 急騰・急落した銘柄の予想の幅を直す（PREREG_予想の幅2.md で合格した市場・方法だけ。2026-12-23）
  [ -f "band2_judge_$m.json" ] && st "$P" -W ignore aip_band2.py "$m" latest
  # 1か月・3か月先の値幅を材料つきの長さに替える（東証は3か月だけ）。失敗した日は今までの幅のまま
  if [ -n "$KP" ]; then
    # ほかの予想が終わってから待つのは最長3分（2026-12-28、Kaggle の順番待ちで更新が17分延びたため）。間に合わなければ今までの幅のまま
    for i in $(seq 1 36); do kill -0 "$KP" 2>/dev/null || break; sleep 5; done
    if kill -0 "$KP" 2>/dev/null; then kill "$KP" 2>/dev/null; echo "待つ上限（3分）を過ぎたので打ち切り" >> "$LOG.band3"; fi
    wait "$KP"; KRC=$?; { echo "## $(date '+%F %T') $m Kaggle（材料つきの幅）"; cat "$LOG.band3"; } >> "$LOG"
    if [ $KRC -eq 0 ]; then st "$P" -W ignore aip_band3_daily.py "$m" apply
    else note "材料つきの値幅を作れなかったので、今までの幅のまま：$(grep -v '^\s*$' "$LOG.band3" | tail -2 | tr '\n' ' ' | cut -c1-300)"; fi
    rm -f "$LOG.band3"
  fi
fi
st "$P" -W ignore aip_index.py ml "$m" --latest
[ $TSOK = 1 ] && st "$T" -W ignore aip_index.py ts "$m" --latest
S=""; [ "$m" = us ] && [ -d "$B/data/sentiment/news" ] && S="$B/data/sentiment"
if [ "$part" != idx ]; then st "$P" -W ignore aip_trial.py "$m" $S; st "$P" -W ignore aip_ref.py "$m" $S; fi
st "$P" -W ignore aip_page.py "$m"
# 毎月の点検（aip_review.py、月1回の学習し直しの前に作る）の合図を、新しいときだけ一度 run_daily.log に残す
R="$B/data/ai_yosou/review.json"
if [ -f "$R" ]; then
  "$P" - "$R" <<'PY' | while IFS= read -r ln; do note "点検の合図：$ln"; done
import json, sys
p = sys.argv[1]; r = json.load(open(p, encoding="utf-8"))
if r.get("alerts") and not r.get("notified"):
    for a in r["alerts"]: print(a)
    r["notified"] = True; json.dump(r, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
PY
fi
tail -n 4000 "$LOG" > "$LOG.tmp" && mv "$LOG.tmp" "$LOG"
exit 0
