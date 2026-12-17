#!/bin/bash
# クラウド用：fetch_live.py で live_indices.json を作り、公開サイトのリポジトリへその1ファイルだけ送る（2026-12-17）
#   使い方（.github/workflows/live.yml から）: bash cloud/live_push.sh <fetch_live.py のあるフォルダ> <kabu-charts|us-charts>
#   取引時間外なら fetch_live.py が何も作らないので、何も送らずに終わる。
set -uo pipefail
BASE="$1"; SITE_REPO="$2"
OUT="$BASE/data/charts/live_indices.json"
rm -f "$OUT"
( cd "$BASE" && python3 fetch_live.py --no-push $FORCE ) || { echo "取得に失敗しました"; exit 1; }
if [ ! -s "$OUT" ]; then
  echo "取引時間外か、取れた値が少なかったので送りません"
  exit 0
fi
cat "$OUT"; echo

# デプロイ鍵で公開リポジトリへ（日次更新と同じ鍵。live_indices.json だけを取り出して差し替える）
K="$RUNNER_TEMP/deploy_key_$SITE_REPO"
printf '%s\n' "$DEPLOY_KEY" > "$K"; chmod 600 "$K"
mkdir -p ~/.ssh; ssh-keyscan -t ed25519 github.com >> ~/.ssh/known_hosts 2>/dev/null
export GIT_SSH_COMMAND="ssh -i $K -o IdentitiesOnly=yes"
W="$RUNNER_TEMP/site-$SITE_REPO"

for i in 1 2 3; do
  rm -rf "$W"
  git clone -q --depth 1 --filter=blob:none --no-checkout "git@github.com:shigehiro04-maker/$SITE_REPO.git" "$W" || { sleep 10; continue; }
  git -C "$W" sparse-checkout set --no-cone /live_indices.json
  git -C "$W" checkout -q
  cp "$OUT" "$W/live_indices.json"
  git -C "$W" config user.name "$SITE_REPO bot"
  git -C "$W" config user.email "$SITE_REPO@localhost"
  git -C "$W" add live_indices.json
  if git -C "$W" diff --cached --quiet; then echo "変わっていないので送りません"; exit 0; fi
  git -C "$W" commit -q -m "live $(TZ=Asia/Tokyo date '+%Y-%m-%d %H:%M')（クラウド）"
  # 日次更新がサイト全体を送り直した直後などで先を越されたら、取り直してもう一度
  if git -C "$W" push -q origin HEAD; then echo "✅ $SITE_REPO へ送りました"; exit 0; fi
  echo "送信に失敗（$i 回目）。取り直します"; sleep 15
done
echo "❌ $SITE_REPO へ送れませんでした"; exit 1
