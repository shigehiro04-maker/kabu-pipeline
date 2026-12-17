#!/bin/bash
# クラウド用：fetch_live.py で live_indices.json を、fetch_mkt_intraday.py で idx_intraday.json（日中グラフ）を作り、
#   公開サイトのリポジトリへその2ファイルだけ送る（2026-12-17）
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

# 主要指数ダッシュボードのカードの日中グラフ（5分足）も取り直して一緒に送る（2026-12-17。失敗しても live_indices.json は送る）
INTRA="$BASE/data/charts/idx_intraday.json"
rm -f "$INTRA"
if [ -f "$BASE/fetch_mkt_intraday.py" ]; then
  ( cd "$BASE" && timeout 240 python3 fetch_mkt_intraday.py | tail -n 20 ) || echo "日中グラフの取得に失敗（live_indices.json だけ送ります）"
fi
FILES="live_indices.json"
[ -s "$INTRA" ] && FILES="$FILES idx_intraday.json"

# デプロイ鍵で公開リポジトリへ（日次更新と同じ鍵。live_indices.json だけを取り出して差し替える）
K="$RUNNER_TEMP/deploy_key_$SITE_REPO"
printf '%s\n' "$DEPLOY_KEY" > "$K"; chmod 600 "$K"
mkdir -p ~/.ssh; ssh-keyscan -t ed25519 github.com >> ~/.ssh/known_hosts 2>/dev/null
export GIT_SSH_COMMAND="ssh -i $K -o IdentitiesOnly=yes"
W="$RUNNER_TEMP/site-$SITE_REPO"

for i in 1 2 3; do
  rm -rf "$W"
  git clone -q --depth 1 --filter=blob:none --no-checkout "git@github.com:shigehiro04-maker/$SITE_REPO.git" "$W" || { sleep 10; continue; }
  git -C "$W" sparse-checkout set --no-cone $(for f in $FILES; do printf '/%s ' "$f"; done)
  git -C "$W" checkout -q
  cp "$OUT" "$W/live_indices.json"
  [ -s "$INTRA" ] && cp "$INTRA" "$W/idx_intraday.json"
  git -C "$W" config user.name "$SITE_REPO bot"
  git -C "$W" config user.email "$SITE_REPO@localhost"
  git -C "$W" add $FILES
  if git -C "$W" diff --cached --quiet; then echo "変わっていないので送りません"; exit 0; fi
  git -C "$W" commit -q -m "live $(TZ=Asia/Tokyo date '+%Y-%m-%d %H:%M')（クラウド）"
  # 日次更新がサイト全体を送り直した直後などで先を越されたら、取り直してもう一度
  if git -C "$W" push -q origin HEAD; then echo "✅ $SITE_REPO へ送りました"; exit 0; fi
  echo "送信に失敗（$i 回目）。取り直します"; sleep 15
done
echo "❌ $SITE_REPO へ送れませんでした"; exit 1
