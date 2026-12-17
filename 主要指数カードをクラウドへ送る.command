#!/bin/bash
# 主要指数ダッシュボードのカードをマーケットの指数タイルの形にし、取引中は日中グラフも15分ごとに動かす変更（2026-12-17）を
# クラウド（kabu-pipeline・us-pipeline）へ送り、いまの値の更新を1回動かして確かめる。
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
cd "$HOME/株分析" || exit 1
LOG="$HOME/株分析/logs/push_idxtile_$(date +%Y%m%d_%H%M).log"
{
echo "▶ 東証版・共用のプログラムを kabu-pipeline へ"
bash cloud/push_code.sh "主要指数カードをタイルの形に・日中グラフを15分ごとに" || exit 1
echo "▶ 米国版のプログラムを us-pipeline へ"
bash cloud/push_us_code.sh "主要指数カードをタイルの形に・日中グラフを15分ごとに" || exit 1
echo "▶ いまの値の更新を1回動かします（取引時間外の市場は何もしません）"
gh workflow run live.yml -R shigehiro04-maker/kabu-pipeline -f markets=jp,us && sleep 15
RID=$(gh run list -R shigehiro04-maker/kabu-pipeline --workflow live.yml --limit 1 --json databaseId --jq '.[0].databaseId')
gh run watch "$RID" -R shigehiro04-maker/kabu-pipeline --exit-status >/dev/null 2>&1
gh run view "$RID" -R shigehiro04-maker/kabu-pipeline --log | grep -E "日中|点|送りました|送りません|失敗|時間外" | tail -40
echo "✅ 完了。ページの新しいカードは次の日次更新（東証 20:40・米国 翌朝6:30）で公開されます"
} 2>&1 | tee "$LOG"
read -n 1 -s -r -p "何かキーを押すと閉じます"
