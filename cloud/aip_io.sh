#!/bin/bash
# AI予想のデータ（学習済みモデル・確率の直し方・毎日の予想の記録・米国の材料）をリリース「ai-yosou」に出し入れする（2026-12-22）。
#   bash cloud/aip_io.sh restore jp|us   日次更新・学習し直しの前に取り出す（無ければ何もしない）
#   bash cloud/aip_io.sh save jp|us      後で保存（jp_latest.enc / us_latest.enc と日付つき3世代）
# 作業データ（state・us-state）には入れない（state_excludes.txt に data/ai_yosou）。検証の大きな結果（bt_ts・dl など）は送らない。
# パスワード: KABU_STATE_PASS（なければ ~/.config/kabu/state_pass）
set -euo pipefail
export COPYFILE_DISABLE=1
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
MODE="$1"; M="$2"
REPO="${KABU_STATE_REPO:-shigehiro04-maker/kabu-pipeline}"; TAG=ai-yosou; KEEP=3
case "$M" in jp) D="$HOME/株分析/data";; us) D="$HOME/米国株分析/data";; *) echo "jp か us" >&2; exit 2;; esac
[ -n "${KABU_STATE_PASS:-}" ] || KABU_STATE_PASS="$(cat "$HOME/.config/kabu/state_pass")"; export KABU_STATE_PASS
OPENSSL=/opt/homebrew/opt/openssl@3/bin/openssl
[ -x "$OPENSSL" ] || OPENSSL=/usr/local/opt/openssl@3/bin/openssl
[ -x "$OPENSSL" ] || OPENSSL=$(command -v openssl)
W="${RUNNER_TEMP:-/tmp}/aip_io_$$"; mkdir -p "$W"; trap 'rm -rf "$W"' EXIT
if [ "$MODE" = restore ]; then
  if gh release download "$TAG" -R "$REPO" -p "${M}_latest.enc" -D "$W" 2>/dev/null; then
    mkdir -p "$D"
    "$OPENSSL" enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass env:KABU_STATE_PASS < "$W/${M}_latest.enc" | tar --exclude='._*' -xzf - -C "$D"
    echo "AI予想のデータ（${M}）: $(du -sh "$D/ai_yosou" | cut -f1)・モデル $(ls "$D/ai_yosou/models" | wc -l | tr -d ' ') ファイル・記録 $(ls "$D/ai_yosou/history" 2>/dev/null | wc -l | tr -d ' ') 日分"
  else
    echo "AI予想のデータ（${M}）がまだありません"
  fi
  exit 0
fi
[ "$MODE" = save ] || { echo "restore か save" >&2; exit 2; }
[ -f "$D/ai_yosou/models/meta.json" ] || { echo "✘ $D/ai_yosou/models/meta.json がありません。保存しません" >&2; exit 1; }
STAMP=$(TZ=Asia/Tokyo date +%Y%m%d_%H%M); OUT="$W/${M}_$STAMP.enc"
tar -C "$D" --exclude='ai_yosou/bt_ts_*' --exclude='ai_yosou/bt_price_*' --exclude='ai_yosou/bt_lgb_*' \
    --exclude='ai_yosou/dl_*.parquet' --exclude='ai_yosou/ext_*.parquet' --exclude='ai_yosou/ext/leaky' --exclude='ai_yosou/ext/sentiment' \
    --exclude='ai_yosou/per' --exclude='ai_yosou/value_hist.parquet.bak' --exclude='.DS_Store' --exclude='._*' -cf - ai_yosou \
  | gzip -6 | "$OPENSSL" enc -aes-256-cbc -pbkdf2 -iter 200000 -salt -pass env:KABU_STATE_PASS > "$OUT"
"$OPENSSL" enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass env:KABU_STATE_PASS < "$OUT" | gzip -t
gh release view "$TAG" -R "$REPO" >/dev/null 2>&1 || gh release create "$TAG" -R "$REPO" --title "AI予想のデータ（暗号化）" \
   --notes "AI予想の学習済みモデル・毎日の予想の記録など。暗号化されており、パスワードなしでは読めません。" >/dev/null
for i in 1 2 3; do gh release upload "$TAG" "$OUT" -R "$REPO" --clobber && break; sleep 10; done
cp "$OUT" "$W/${M}_latest.enc"
for i in 1 2 3; do gh release upload "$TAG" "$W/${M}_latest.enc" -R "$REPO" --clobber && break; sleep 10; done
gh release view "$TAG" -R "$REPO" --json assets -q '.assets[].name' | grep -E "^${M}_[0-9]{8}_[0-9]{4}\.enc$" | sort -r | tail -n +$((KEEP + 1)) \
  | while read -r a; do gh release delete-asset "$TAG" "$a" -R "$REPO" -y >/dev/null || true; done
echo "AI予想のデータ（${M}）を保存しました（$(($(wc -c < "$OUT") / 1048576))MB）"
