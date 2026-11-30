"""マネーフロー分析を実行する。

  python run.py            実データを取得して計算・出力（Yahoo Finance＋FRED、無料）
  python run.py --cached   前回取得したデータで再計算だけ行う
  python run.py --demo     ネット不要の合成データで動作確認
出力：output/moneyflow.html（ダッシュボード）, moneyflow.xlsx, CSV一式
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import analyze  # noqa: E402
import fetch  # noqa: E402
import report  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--cached", action="store_true")
    ap.add_argument("--inline-js", action="store_true", help="グラフ部品をHTMLに埋め込む（ネットなしで開ける）")
    ap.add_argument("--site", default=None, help="公開先フォルダ（既定：../data/charts があればそこ）")
    ap.add_argument("--no-site", action="store_true", help="サイトへは書かない")
    a = ap.parse_args()

    prices, fred = fetch.load(demo=a.demo, refresh=not a.cached)
    print("計算中…")
    r = analyze.run(prices, fred)
    html, page = report.write_html(r, demo=a.demo, inline_js=a.inline_js)
    site = a.site or (Path(__file__).resolve().parent.parent / "data" / "charts")
    if not a.demo and not a.no_site and Path(site).parent.exists():
        report.write_site(r, page, site)
        print(f"サイトへ書き出し: {Path(site) / 'moneyflow.html'}")
    xl = report.write_excel(r)
    if not a.demo:
        report.write_csv(r)
    print("\n".join("・" + s for s in r["lines"]))
    print(f"\n出力: {html}\n      {xl}")


if __name__ == "__main__":
    main()
