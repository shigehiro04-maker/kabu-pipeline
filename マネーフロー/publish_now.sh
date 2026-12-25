#!/bin/bash
# マネーフローのページだけを今すぐ公開する（kabu-charts に2ファイルを上書き。ほかのページには触らない）
#   bash ~/株分析/マネーフロー/publish_now.sh
# 次のクラウドの日次更新でサイト全体が作り直されるので、それまでのつなぎ。
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
REPO="shigehiro04-maker/kabu-charts"
SITE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/data/charts"
python3 "$SITE/../../self_host.py"   # グラフの部品はサイト内の vendor/ を読む
gh auth status >/dev/null 2>&1 || { echo "GitHub にログインしていません:  gh auth login" >&2; exit 1; }
for f in moneyflow.html moneyflow_dest.html moneyflow_tilt.html moneyflow_rates.html moneyflow_rel.html moneyflow_liq.html moneyflow_regime.html moneyflow_fc.html moneyflow_guide.html moneyflow_summary.json; do
  [ -f "$SITE/$f" ] || { echo "$SITE/$f がありません（先に bash ~/株分析/run_moneyflow.sh）" >&2; exit 1; }
  sha=$(gh api "repos/$REPO/contents/$f" --jq .sha 2>/dev/null || true)
  body=$(mktemp)
  python3 - "$SITE/$f" "$sha" > "$body" <<'PY'
import base64, json, sys
p, sha = sys.argv[1], sys.argv[2]
d = {"message": "マネーフローを公開", "content": base64.b64encode(open(p, "rb").read()).decode()}
if sha:
    d["sha"] = sha
print(json.dumps(d))
PY
  gh api -X PUT "repos/$REPO/contents/$f" --input "$body" --jq '.content.path' >/dev/null
  rm -f "$body"
  echo "✅ $f を公開しました"
done
echo "数分後に開けます: https://shigehiro04-maker.github.io/kabu-charts/moneyflow.html"
