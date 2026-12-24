#!/bin/bash
# 東証版のページだけを作り直す（データの取り直しなし。2026-12-23）。米国版の run_site.sh と同じ役割。
#   体裁を直したときの「軽い更新」（.github/workflows/site_only.yml）から呼ぶ。手動: bash ~/株分析/run_site.sh
#   毎日の更新は run_daily.sh。ここで作らないページ（主要指数・ドル円・セクター・マネーフロー）は公開中のものを残す。
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; cd "$DIR" || exit 1
PY="$DIR/.venv/bin/python"; mkdir -p logs; LOG="logs/site_$(date +%F).log"; NG=0
step() { local n="$1"; shift; local t=$SECONDS; echo "===== $(date '+%T') $n" >> "$LOG"
  if "$@" >> "$LOG" 2>&1; then echo "  $((SECONDS - t))秒 $n"; else NG=$((NG + 1)); echo "✘ $((SECONDS - t))秒 ${n}に失敗"; tail -5 "$LOG"; fi; }
step "需給" "$PY" 需給分析/analyze_jukyu.py
step "スクリーニング" "$PY" make_fundamental_dashboard.py --src fundamentals/analysis_nofin/dashboard_data.json --out data/charts/fundamentals.html --title "東証スクリーニング" --badge "金融の安全性・収益性は評価しない"
step "理論株価のページ" "$PY" 理論株価/report_valuation.py
step "AI予想のページ" "$PY" -W ignore AI予想/aip_page.py jp
step "チャート" "$PY" make_all_charts.py
step "チャート形状" "$PY" make_pattern_page.py
step "売買シグナル" "$PY" make_signal_dashboard.py
step "業績ダッシュボード" "$PY" make_company_dashboards.py
step "会社情報" "$PY" make_company_links.py --market jp
step "センチメント" "$PY" sentiment/make_sentiment.py
step "株式分析ダッシュボード" "$PY" make_one_screen.py
step "ヒートマップ" "$PY" ヒートマップ/make_heatmap.py
step "マーケット概況" "$PY" make_market.py
step "銘柄一覧" "$PY" make_listing.py
step "トップ画面" "$PY" make_home.py
step "古い一覧ページの転送" "$PY" make_listing.py --redirect
echo "失敗 ${NG}件"; exit $NG
