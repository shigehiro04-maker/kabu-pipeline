#!/bin/bash
# ドル円ページのデータの受け渡し（2026-12-21。usdjpy.yml・daily.yml から呼ぶ。Mac からも使える）
#   restore … リリース usdjpy の最新データ（4ファイル）を ドル円モデル/ に展開
#   save    … ドル円モデル/ の4ファイルを暗号化してリリース usdjpy に保存（最初の1回は Mac から）
#   push    … data/charts/usdjpy_data.json だけを公開サイト（kabu-charts）へ送る
set -euo pipefail
export COPYFILE_DISABLE=1
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"; M="$DIR/ドル円モデル"
REPO="${KABU_STATE_REPO:-shigehiro04-maker/kabu-pipeline}"; TAG=usdjpy
FILES=(data.csv usdjpy_ohlc.csv policy.json us_macro.csv)
W="${RUNNER_TEMP:-/tmp}/usdjpy_io_$$"; mkdir -p "$W"; trap 'rm -rf "$W"' EXIT
if [ "${1:-}" != push ]; then
  [ -n "${KABU_STATE_PASS:-}" ] || KABU_STATE_PASS="$(cat "$HOME/.config/kabu/state_pass")"; export KABU_STATE_PASS
  OPENSSL=/opt/homebrew/opt/openssl@3/bin/openssl; [ -x "$OPENSSL" ] || OPENSSL=/usr/local/opt/openssl@3/bin/openssl
  [ -x "$OPENSSL" ] || OPENSSL=$(command -v openssl)
fi
case "${1:-}" in
restore)
  gh release download "$TAG" -R "$REPO" -p usdjpy_latest.enc -D "$W"
  "$OPENSSL" enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass env:KABU_STATE_PASS < "$W/usdjpy_latest.enc" | tar --exclude='._*' -xzf - -C "$M"
  echo "✅ ドル円のデータを取り出しました（$(tail -1 "$M/data.csv" | cut -d, -f1) まで）";;
save)
  for f in "${FILES[@]}"; do [ -s "$M/$f" ] || { echo "$f がありません" >&2; exit 1; }; done
  gh release view "$TAG" -R "$REPO" >/dev/null 2>&1 || gh release create "$TAG" -R "$REPO" \
    --title "ドル円ページのデータ（暗号化）" --notes "usdjpy.yml が保存するドル円・日米金利・米指標のデータ。" >/dev/null
  tar -czf - -C "$M" "${FILES[@]}" | "$OPENSSL" enc -aes-256-cbc -salt -pbkdf2 -iter 200000 -pass env:KABU_STATE_PASS > "$W/usdjpy_latest.enc"
  gh release upload "$TAG" -R "$REPO" "$W/usdjpy_latest.enc" --clobber
  echo "✅ ドル円のデータを保存しました";;
push)
  J="$DIR/data/charts/usdjpy_data.json"; [ -s "$J" ] || { echo "usdjpy_data.json がありません" >&2; exit 1; }
  K="$W/key"; printf '%s\n' "$DEPLOY_KEY" > "$K"; chmod 600 "$K"
  mkdir -p ~/.ssh; ssh-keyscan -t ed25519 github.com >> ~/.ssh/known_hosts 2>/dev/null
  export GIT_SSH_COMMAND="ssh -i $K -o IdentitiesOnly=yes"
  for i in 1 2 3; do
    S="$W/site$i"
    git clone -q --depth 1 --filter=blob:none --no-checkout git@github.com:shigehiro04-maker/kabu-charts.git "$S" || { sleep 10; continue; }
    git -C "$S" sparse-checkout set --no-cone /usdjpy_data.json; git -C "$S" checkout -q
    cp "$J" "$S/usdjpy_data.json"
    git -C "$S" config user.name "kabu-charts bot"; git -C "$S" config user.email "kabu-charts@localhost"
    git -C "$S" add usdjpy_data.json
    git -C "$S" commit -q -m "usdjpy $(TZ=Asia/Tokyo date '+%Y-%m-%d %H:%M')（クラウド）" || { echo "変わっていません"; exit 0; }
    if git -C "$S" push -q origin HEAD; then echo "✅ kabu-charts へ送りました"; exit 0; fi
    echo "送信に失敗（$i 回目）。取り直します"; sleep 15
  done
  echo "❌ 送れませんでした"; exit 1;;
*) echo "使い方: $0 restore | save | push" >&2; exit 2;;
esac
