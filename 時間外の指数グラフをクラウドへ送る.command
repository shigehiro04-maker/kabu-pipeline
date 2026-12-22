#!/bin/bash
# ダウ・S&P500・NASDAQ100（夜間は日経平均も）の時間外のカードを、先物の5分足から描く日中グラフにする変更（2026-12-22）をクラウドへ送り、1回動かして確かめる。
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
cd "$HOME/株分析" || exit 1
LOG="$HOME/株分析/logs/push_futgraph_$(date +%Y%m%d_%H%M).log"
{
echo "▶ 東証版・共用のプログラムを kabu-pipeline へ"
bash cloud/push_code.sh "ダウ・S&P500・NASDAQ100の時間外のカードを日中グラフに" || exit 1
echo "▶ 米国版のプログラムを us-pipeline へ"
bash cloud/push_us_code.sh "ダウ・S&P500・NASDAQ100の時間外のカードを日中グラフに" || exit 1
echo "▶ いまの値の更新を1回動かします"
gh workflow run live.yml -R shigehiro04-maker/kabu-pipeline && sleep 15
RID=$(gh run list -R shigehiro04-maker/kabu-pipeline --workflow live.yml --limit 1 --json databaseId --jq '.[0].databaseId')
gh run watch "$RID" -R shigehiro04-maker/kabu-pipeline --exit-status >/dev/null 2>&1
gh run view "$RID" -R shigehiro04-maker/kabu-pipeline --log | grep -E "指数 |送りました|送りません|失敗|取れません|休場|先物|換算" | sed 's/^.*Z //' | tail -30
echo "✅ 完了。日中グラフは2〜3分で両サイトに出ます（「時点・先物」の短い表記は次の日次更新から）"
} 2>&1 | tee "$LOG"
read -n 1 -s -r -p "何かキーを押すと閉じます"
