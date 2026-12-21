#!/bin/bash
# 東証版・米国版とも、主要指数ダッシュボードの全指数を15分ごとに更新する変更（2026-12-21）と、
# TradingView の相場ウィジェットを外す変更をクラウド（kabu-pipeline・us-pipeline）へ送り、いまの値の更新を1回動かして確かめる。
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
cd "$HOME/株分析" || exit 1
LOG="$HOME/株分析/logs/push_all15_$(date +%Y%m%d_%H%M).log"
{
echo "▶ 東証版・共用のプログラムを kabu-pipeline へ"
bash cloud/push_code.sh "主要指数を両市場とも15分ごとに・相場ウィジェットを外す" || exit 1
echo "▶ 米国版のプログラムを us-pipeline へ"
bash cloud/push_us_code.sh "主要指数を両市場とも15分ごとに・相場ウィジェットを外す" || exit 1
echo "▶ いまの値の更新を1回動かします"
gh workflow run live.yml -R shigehiro04-maker/kabu-pipeline && sleep 15
RID=$(gh run list -R shigehiro04-maker/kabu-pipeline --workflow live.yml --limit 1 --json databaseId --jq '.[0].databaseId')
gh run watch "$RID" -R shigehiro04-maker/kabu-pipeline --exit-status >/dev/null 2>&1
gh run view "$RID" -R shigehiro04-maker/kabu-pipeline --log | grep -E "指数 |送りました|送りません|失敗|取れません|休場|先物" | sed 's/^.*Z //' | tail -30
echo "✅ 完了。ページの書き換え（両市場の15分更新・ウィジェットを外す）は次の日次更新で公開されます"
} 2>&1 | tee "$LOG"
read -n 1 -s -r -p "何かキーを押すと閉じます"
