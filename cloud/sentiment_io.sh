#!/bin/bash
# センチメントのデータの取り出し・保存（GitHub Actions の us_sentiment.yml・jp_sentiment.yml から呼ぶ。Mac からも使える）
#   restore lists   … 作業データから銘柄一覧・指数の採用銘柄（東証版は決算短信の一覧も）だけ＋これまでのセンチメントのデータ
#   restore market  … 上に加えて、市場の心理の計算に使う株価（米国版：data/prices・主要指数/data）
#   save            … data/sentiment を暗号化してリリース（us-sentiment／jp-sentiment）に保存（最新＋日付つき3世代）
#   seed            … save と同じ（Mac のデータで最初の1回を作るとき）
# 東証版は SENT_MARKET=jp を付ける（既定は米国版）。
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
REPO="${KABU_STATE_REPO:-shigehiro04-maker/kabu-pipeline}"
if [ "${SENT_MARKET:-us}" = jp ]; then
  TAG=jp-sentiment; STATE_TAG=state; U="$HOME/株分析"
  LISTS=('*tickers/tse_tickers.csv' '*data/index_members.json' '*fundamentals/kessan_tanshin.csv')
  MARKET=()
else
  TAG=us-sentiment; STATE_TAG=us-state; U="$HOME/米国株分析"
  LISTS=('*tickers/us_tickers.csv' '*data/index_members.json')
  MARKET=('*data/prices/*' '*主要指数/data/*')
fi
[ -n "${KABU_STATE_PASS:-}" ] || KABU_STATE_PASS="$(cat "$HOME/.config/kabu/state_pass")"
export KABU_STATE_PASS
OPENSSL=/opt/homebrew/opt/openssl@3/bin/openssl; [ -x "$OPENSSL" ] || OPENSSL=$(command -v openssl)
W="${RUNNER_TEMP:-/tmp}/sent_io_$$"; mkdir -p "$W"; trap 'rm -rf "$W"' EXIT
dec() { "$OPENSSL" enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass env:KABU_STATE_PASS; }
enc() { "$OPENSSL" enc -aes-256-cbc -salt -pbkdf2 -iter 200000 -pass env:KABU_STATE_PASS; }

case "${1:-}" in
restore)
  pats=("${LISTS[@]}")
  [ "${2:-lists}" = market ] && pats+=("${MARKET[@]}")
  echo "▶ 作業データ（$STATE_TAG）から取り出し: ${pats[*]}"
  gh release download "$STATE_TAG" -R "$REPO" -p state_latest.enc -D "$W"
  dec < "$W/state_latest.enc" | gzip -dc | tar -xf - -C "$U" --wildcards "${pats[@]}" 2>&1 | grep -v LIBARCHIVE || true
  rm -f "$W/state_latest.enc"
  if gh release download "$TAG" -R "$REPO" -p sentiment_latest.enc -D "$W" 2>/dev/null; then
    mkdir -p "$U/data"; dec < "$W/sentiment_latest.enc" | tar -xzf - -C "$U/data"
    echo "✅ これまでのセンチメントのデータ: $(ls "$U/data/sentiment/news" 2>/dev/null | wc -l) 銘柄（ニュース）"
  else
    echo "（これまでのセンチメントのデータはまだありません）"
  fi
  ;;
save|seed)
  [ -d "$U/data/sentiment" ] || { echo "data/sentiment がありません" >&2; exit 1; }
  gh release view "$TAG" -R "$REPO" >/dev/null 2>&1 || \
    gh release create "$TAG" -R "$REPO" --title "センチメントのデータ（$TAG・暗号化）" \
      --notes "センチメントのワークフローが保存する data/sentiment（暗号化）。中身はニュース見出しの点数・決算の文章の論調・市場の心理。" >/dev/null
  d=$(date +%Y%m%d_%H%M)
  tar -czf - -C "$U/data" sentiment | enc > "$W/sentiment_$d.enc"
  cp "$W/sentiment_$d.enc" "$W/sentiment_latest.enc"
  gh release upload "$TAG" -R "$REPO" "$W/sentiment_latest.enc" "$W/sentiment_$d.enc" --clobber
  # 日付つきは新しい3つだけ残す
  gh release view "$TAG" -R "$REPO" --json assets --jq '.assets[].name' | grep -E '^sentiment_2[0-9_]+\.enc$' | sort -r | tail -n +4 | \
    while read -r a; do gh release delete-asset "$TAG" "$a" -R "$REPO" -y >/dev/null && echo "古い世代を削除: $a"; done
  echo "✅ 保存しました: $TAG/sentiment_$d.enc（$(du -h "$W/sentiment_latest.enc" | cut -f1)）"
  ;;
*) echo "使い方: [SENT_MARKET=jp] $0 restore [lists|market] | save" >&2; exit 2;;
esac
