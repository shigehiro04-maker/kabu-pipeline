#!/usr/bin/env python3
"""「銘柄一覧」（data/charts/list.html）を作る。各ページに分かれていた一覧表を1つにまとめたページ（2026-12-23）。
東証版・米国版で同じファイル。直したら両方のフォルダに置き、cloud/push_code.sh・push_us_code.sh で送る。

  list.html … 表・監視リスト・チャート形状・シグナル  /  list_x.js … スクリーニングの全項目（表の後に読む）
  list_summary.json … 銘柄数と終値の日付（トップページの入口 home_layout.py が使う）
・通信なし（約40秒）。データが変な状態（銘柄数が前回の8割未満など）なら書き出さず、前回のページを残す。
・金額は米国版＝ドル、東証版＝円（利用者の指定）。円換算の列（スコア一覧の「億円」）は使わない。
・画面は listing_template.html、スクリーニングの部品は listing_engine.py（make_fundamental_dashboard.py から切り出す）。

使い方:  .venv/bin/python make_listing.py [--out フォルダ]
         .venv/bin/python make_listing.py --redirect   … 古い一覧ページ6つを list.html への転送に替える（make_home.py の後）
         .venv/bin/python make_listing.py --restore    … 転送をやめて元に戻すときの説明を表示
"""
import csv, datetime, json, math, re, sys, unicodedata
from pathlib import Path

HERE = BASE = Path(__file__).resolve().parent
SITE = BASE / "data" / "charts"
sys.path.insert(0, str(BASE))
sys.dont_write_bytecode = True   # 本番フォルダに何も残さない
F = BASE / "fundamentals"
US = (BASE / "us_fetch_stocks.py").exists()
CUR = "ドル" if US else "円"


def num(v):
    try:
        x = float(str(v).strip().replace(",", ""))
    except (TypeError, ValueError):
        return None
    return None if math.isnan(x) or math.isinf(x) else x


def rnd(v, n):
    if v is None:
        return None
    r = round(v, n)
    return int(r) if r == int(r) else r


def table(p):
    p = Path(p)
    if not p.exists():
        print("なし:", p)
        return {}
    with open(p, encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f)
        k = "コード" if "コード" in rd.fieldnames else "code"
        return {r[k]: r for r in rd}


# 付箋 → 列。(キー, 見出し, 幅px, 表示の種類, 最初の向き, 説明)
TABS = [
 ("base", "基本", "株価の動きと規模", [
  ("mc", "時価総額", 104, "mc", -1, "株価×発行済株式数（ドル）"),
  ("val", "売買代金", 100, "mc", -1, "直近の営業日の売買代金（ドル）"),
  ("vol", "出来高", 112, "int", -1, "直近の営業日の出来高（株）"),
  ("vw", "VWAP", 92, "px", -1, "その日の出来高加重平均。5分足が無い銘柄は（高値＋安値＋終値）÷3"),
  ("r5", "5日", 76, "chg1", -1, "5営業日の騰落率"),
  ("r20", "20日", 76, "chg1", -1, "20営業日の騰落率"),
  ("r250", "250日", 84, "chg1", -1, "250営業日（約1年）の騰落率"),
  ("pos", "52週の位置", 92, "pct0", -1, "52週安値＝0%、52週高値＝100%"),
  ("per", "PER", 72, "per", 1, "株価収益率（倍）。直近の本決算の利益が基準"),
  ("dy", "配当利回り", 88, "pct2", -1, "直近の年間配当÷株価"),
  ("ed", "次の決算", 96, "date", 1, "次の決算発表日。「予」は推定日"),
  ("lot", "単位株数", 80, "int", 1, "売買の単位")]),
 ("fin", "割安・財務", "株価の割安さと会社の体力", [
  ("per", "PER", 72, "per", 1, ""), ("fper", "予想PER", 82, "per", 1, "会社の今期の利益予想が基準（倍）"), ("pbr", "PBR", 72, "pbr", 1, "株価純資産倍率（倍）"),
  ("psr", "PSR", 72, "psr", 1, "株価売上高倍率（倍）"),
  ("ev", "EV/EBITDA", 92, "x1", 1, "企業価値÷EBITDA（倍）"),
  ("tv", "理論株価との差", 112, "chg0", -1, "理論株価÷株価−1。プラスは理論株価のほうが高い（割安）"),
  ("dy", "配当利回り", 88, "pct2", -1, ""), ("roe", "ROE", 76, "pct", -1, "純利益÷自己資本"),
  ("roa", "ROA", 76, "pct", -1, "純利益÷総資産"), ("eqr", "自己資本比率", 104, "pct", -1, "自己資本÷総資産"),
  ("fs", "Fスコア", 78, "of9", -1, "財務の改善を9項目で採点（9点満点）"),
  ("ev5", "総合評価", 84, "of5", -1, "スクリーニングの総合評価（5段階）")]),
 ("biz", "業績", "直近の本決算", [
  ("fy", "決算期", 84, "ym", -1, "直近の本決算"),
  ("rev", "売上高", 104, "mcn", -1, "ドル。ドル以外で決算する会社は為替で換算"),
  ("sg", "増収率", 80, "chg1", -1, "売上高の前期比"),
  ("op", "営業利益", 104, "mcn", -1, "ドル"), ("og", "営業増益率", 92, "chg1", -1, "営業利益の前期比"),
  ("fog", "今期の予想増益", 112, "chg1", -1, "会社の今期予想の営業利益の前期比"),
  ("opm", "営業利益率", 92, "pct", -1, "営業利益÷売上高"), ("ni", "純利益", 104, "mcn", -1, "ドル"),
  ("eps", "EPS", 78, "usd", -1, "1株あたり純利益（ドル）"),
  ("cagr", "売上の年平均成長", 118, "chg1", -1, "過去数期の売上高の年平均成長率"),
  ("fcf", "FCF利回り", 88, "pct", -1, "フリーキャッシュフロー÷時価総額")]),
 ("tec", "テクニカル", "チャートの形と指標", [
  ("shp", "形（3か月）", 118, "shp", -1, "直近60営業日の値動きを25通りに分類した形。並べ替えは騰落の大きい順"),
  ("m1", "1か月", 84, "chg1", -1, "21営業日の騰落率"), ("m3", "3か月", 84, "chg1", -1, "63営業日の騰落率"),
  ("d25", "25日線乖離", 90, "chg1", -1, "終値と25日移動平均の差"), ("d75", "75日線乖離", 90, "chg1", -1, "終値と75日移動平均の差"),
  ("rsi", "RSI", 66, "n0", 1, "30以下で売られすぎ、70以上で買われすぎ"),
  ("rci9", "RCI(9)", 72, "n0", 1, "−80以下で売られすぎ、80以上で買われすぎ"),
  ("rci26", "RCI(26)", 76, "n0", 1, "中期の RCI"),
  ("hi", "52週高値まで", 100, "chg1", -1, "52週高値からの下落率"),
  ("vx", "出来高倍率", 88, "x2", -1, "直近5日の平均÷50日の平均")]),
 ("sig", "シグナル", "売買シグナル", [
  ("ov", "総合判定", 96, "ov", -1, "テクニカルとファンダを合わせた判定。並べ替えは2つの点数の合計"),
  ("ts", "テクニカル", 96, "sgt", -1, "−100〜+100。プラスは買い側"),
  ("tt", "トレンド系", 110, "sgr", -1, "移動平均・MACD・一目均衡表・出来高の点数"),
  ("to", "オシレーター系", 116, "sgo", -1, "RSI・ボリンジャーの点数。プラスは売られすぎ（逆張りの買い）"),
  ("fd", "ファンダ", 96, "sgf", -1, "割安さ・収益性・成長・安全性などの点数"),
  ("inm", "IN判定", 104, "inm", 1, "売買の目安。計算上の目安で、売買をすすめるものではない"),
  ("inz", "INの目安", 136, "rng", -1, "IN の価格の範囲（ドル）。転換待ちは、終値で上抜けたら検討する価格"),
  ("stp", "損切り", 86, "px", -1, "損切りの目安（ドル）"), ("t1", "利確1", 86, "px", -1, "利確の目安（ドル）"),
  ("rr", "損益の比", 82, "x1", -1, "利確1までの値幅÷損切りまでの値幅（リスクリワード）"),
  ("evt", "最近のイベント", 270, "evt", 1, "クロス・過熱など")]),
 ("sup", "需給", "空売りと保有者" if US else "信用残・逆日歩・空売り", [
  ("sf", "空売り比率", 90, "pct2", -1, "空売り残高÷浮動株（FINRA、月2回）"),
  ("sc", "空売り増減", 90, "chg1", -1, "1か月前の残高からの増減"),
  ("sd", "空売り日数", 90, "x1", -1, "空売り残高÷1日の平均出来高（日）"),
  ("inst", "機関保有", 84, "pct", -1, "機関投資家の保有比率"), ("insd", "内部者保有", 90, "pct", -1, "経営陣などの保有比率"),
  ("js", "需給スコア", 90, "n0", -1, "需給分析の点数"), ("jj", "判定", 92, "txt", 1, "需給分析の判定"),
  ("jd", "基準日", 88, "md", -1, "空売り残高の基準日")] if US else [
  ("cr", "信用倍率", 88, "x2", 1, "買残÷売残（倍）"), ("lb", "信用買残", 100, "int", -1, "買残（株）"),
  ("lbc", "買残5日変化", 98, "chg1", 1, "買残の5営業日の変化"), ("ls", "信用売残", 100, "int", -1, "売残（株）"),
  ("gy", "逆日歩", 78, "yen2", -1, "日証金の1株あたり品貸料（円）"),
  ("sf", "大口空売り", 90, "pct2", -1, "報告義務のある大口の空売り残高の割合"),
  ("js", "需給スコア", 90, "n0", -1, "需給分析の点数"), ("jj", "判定", 92, "txt", 1, "需給分析の判定"),
  ("kb", "信用区分", 84, "txt", 1, "貸借・制度信用など"), ("rg", "規制等", 92, "txt", 1, "日々公表・増担保など"),
  ("jd", "申込日", 80, "md", -1, "信用残の申込日")]),
 ("ana", "アナリスト", "証券会社アナリストの予想の集計（Yahoo Finance）", [
  ("dn", "買い・中立・売り", 126, "dn", -1, "投資判断の人数。円の中央は合計（買い＝強い買いを含む、売り＝強い売りを含む）"),
  ("rt", "投資判断", 100, "rate", 1, "1＝強い買い〜5＝強い売り の平均"),
  ("tg", "目標株価", 92, "usd", -1, "目標株価の平均（ドル）"),
  ("up", "目標との差", 90, "chg1", -1, "目標株価の平均÷株価−1。200%超は目標が古いとみて出さない"),
  ("er", "EPS修正30日", 104, "chg1", -1, "今期EPS予想の30日間の変化"),
  ("ge", "来期の利益成長", 110, "chg1", -1, "来期EPS予想の、今期予想からの伸び"),
  ("gs", "来期の売上成長", 110, "chg1", -1, "来期売上高予想の、今期予想からの伸び"),
  ("sp", "サプライズ", 88, "chg1", -1, "直近4四半期のEPS実績が予想を上回った幅の平均"),
  ("bt", "予想超え", 80, "of4", -1, "直近4四半期のうち、EPS実績が予想を上回った回数"),
  ("ug", "格上げ−格下げ", 104, "n0s", -1, "直近90日の格上げの数から格下げの数を引いたもの"),
  ("ud", "予想更新日", 92, "md", -1, "直近の投資判断の変更日")]),
 ("aiw", "AI・話題", "AI予想・ニュース", [
  ("ai:1:p", "機械学習 翌日", 86, "aip", -1, "機械学習が出した翌営業日の上昇確率。下は順位（売買が十分な銘柄の中）"),
  ("ai:5:p", "機械学習 1週間", 86, "aip", -1, "機械学習が出した1週間後の上昇確率。下は順位（売買が十分な銘柄の中）"),
  ("ai:20:p", "機械学習 1か月", 86, "aip", -1, "機械学習が出した1か月後の上昇確率。下は順位（売買が十分な銘柄の中）"),
  ("ai:60:p", "機械学習 3か月", 86, "aip", -1, "機械学習が出した3か月後の上昇確率。下は順位（売買が十分な銘柄の中）"),
  ("ai:1:t", "時系列AI 翌日", 86, "aip", -1, "時系列AI（公開モデル）が出した翌営業日の上昇確率。下は順位（売買が十分な銘柄の中）"),
  ("ai:5:t", "時系列AI 1週間", 86, "aip", -1, "時系列AI（公開モデル）が出した1週間後の上昇確率。下は順位（売買が十分な銘柄の中）"),
  ("ai:20:t", "時系列AI 1か月", 86, "aip", -1, "時系列AI（公開モデル）が出した1か月後の上昇確率。下は順位（売買が十分な銘柄の中）"),
  ("ai:60:t", "時系列AI 3か月", 86, "aip", -1, "時系列AI（公開モデル）が出した3か月後の上昇確率。下は順位（売買が十分な銘柄の中）"),
  ("rf", "参考材料", 84, "n0s", -1, "決算・需給・アナリスト・ニュースの追い風の数−向かい風の数"),
  ("nw", "ニュース論調", 100, "tone", -1, "直近7日の見出しの論調（−1〜+1、5件以上ある銘柄）"),
  ("rd", "Reddit順位", 92, "rk", 1, "Reddit で話題になっている順位"),
  ("ai:20:w", "機械学習の根拠（1か月）", 330, "why", 0, "機械学習の1か月先の予想で効いた材料。＋は上昇、−は下落の方向")]),
]
HID = [("pb", "トレンド＋オシレーター", 130, "n0s", -1, "トレンド系とオシレーター系の点数の合計"), ("an", "アナリスト人数", 104, "man", -1, "予想を出しているアナリストの人数"), ("lo", "安値目標との差", 110, "chg1", -1, "いちばん低い目標株価÷株価−1"), ("rtc", "判断の変化", 90, "tone2", 1, "投資判断の点数の3か月の変化。マイナスは強気に傾いた"),
       ("ep", "今期EPS予想", 100, "usd", -1, "今期のEPS予想の平均")]   # 付箋には出さず、ランキングで使う列
ONLY = {"fper": not US, "fog": not US, "lot": not US, "rd": US, "ug": US, "ud": US}   # 片方の版だけの列
TABS = [(a, b, c.replace("AI予想・ニュース", "AI予想・ニュース・Reddit") if US else c, [x for x in cs if ONLY.get(x[0], True)]) for a, b, c, cs in TABS]


def tail(code):
    """株価CSVの末尾 → (日付, 終値, 前日比%, 出来高)"""
    try:
        with open(BASE / "data" / "prices" / f"{code}.csv", "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 600))
            r = [x.split(",") for x in f.read().decode("utf-8", "ignore").strip().splitlines()[1:]]
    except OSError:
        return None
    r = [x for x in r if len(x) >= 6 and num(x[4])]
    if not r:
        return None
    c = num(r[-1][4])
    return r[-1][0], c, (c / num(r[-2][4]) - 1) * 100 if len(r) > 1 else None, num(r[-1][5])


def shapes():
    """チャート形状検索（make_pattern_page.py）と同じ計算。コード → [形の番号（行×5＋列）, 騰落率, 1か月, 3か月]"""
    import contextlib, io, tempfile
    import make_chart_html as mc
    import make_pattern_page as mp
    with tempfile.TemporaryDirectory() as d:
        old, mc.OUTDIR = mc.OUTDIR, d
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                mp.main()
        finally:
            mc.OUTDIR = old
        s = (Path(d) / "patterns.html").read_text(encoding="utf-8")
    rows, _ = json.JSONDecoder().raw_decode(s[s.index("const R=") + 8:])
    return {str(r[0]): [r[9] * 5 + r[10], r[11], r[6], r[7]] for r in rows}


def usdjpy(d):
    """fx_latest.json の中からドル円を取り出す"""
    st = [d]
    while st:
        x = st.pop()
        for k, v in x.items():
            if isinstance(v, dict):
                st.append(v)
            elif num(v) and 80 < num(v) < 300 and re.search("JPY|円|usdjpy", k, re.I):
                return num(v)
    raise SystemExit(f"ドル円が見つかりません: {str(d)[:300]}")


def sigdef():
    import make_pattern_page as mp
    import make_signal_dashboard as m
    return dict(lv=m.LEVELS, n=m.NAMES, tr=m.TREND_NAMES, os=m.OSC_NAMES, pn=[x for r in mp.NAMES for x in r])


# 「ほかのページ」に出すリンク
NAV = [["indices", "主要指数"], ["heatmap", "ヒートマップ"], ["kessan", "決算カレンダー"]] + ([["adr", "ADR"]] if US else []) + [
    ["ai_yosou", "AI予想"], ["sentiment", "センチメント"], ["jukyu", "需給分析"], ["valuation", "理論株価"]] + ([] if US else [
        ["sector", "セクターローテーション"], ["leadlag", "日米リードラグ"], ["moneyflow", "マネーフロー"], ["usdjpy", "ドル円動向"]])


def main():
    import make_watch
    L, S = table(F / "site_usd" / "fundamentals_latest.csv" if US else F / "fundamentals_latest.csv"), table(F / "analysis" / "スコア一覧.csv")
    T, N, B = table(F / "technical.csv"), table(F / "new_high.csv"), table(F / "beta.csv")
    V, J, Q = table(F / "valuation.csv"), table(F / "jukyu.csv"), table(F / "shares_quote.csv")
    A, K = table(F / "analyst.csv"), table(BASE / "tickers" / ("us_tickers.csv" if US else "tse_tickers.csv"))
    SEC = table(BASE / "tickers" / "sectors.csv")
    G = table(F / "analysis" / "シグナル一覧.csv")
    E = make_watch._earnings()
    ai = {r[0]: r for r in json.loads((BASE / "data/ai_yosou/screen.json").read_text(encoding="utf-8"))["rows"]}
    sen = {}
    for p in (BASE / "data/sentiment/per").glob("*.json"):
        try:
            sen[p.stem] = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            pass
    keys = list(dict.fromkeys(["px", "chg"] + [c[0] for t in TABS for c in t[3]] + [c[0] for c in HID] + ["shu"]))
    keys = [k for k in keys if not k.startswith("ai:")]
    SH = shapes()
    head, air, cols, asof = [], [], {k: [] for k in keys}, {}
    for code in sorted(K):
        px = tail(code)
        if not px:
            continue
        l, s, t, n, b, v, j, q, a, g = (d.get(code, {}) for d in (L, S, T, N, B, V, J, Q, A, G))
        f = lambda d, k, nd=1: rnd(num(d.get(k)), nd)
        asof[px[0]] = asof.get(px[0], 0) + 1
        fx = not US and l.get("通貨") not in ("JPY", "", None)   # 外貨のまま入っている金額は円として出さない
        e8 = lambda k: rnd(num(l.get(k)) / 1e8, 3) if num(l.get(k)) is not None and not fx else None
        vw = make_watch._vwap_intraday(code, px[0]) or make_watch._vwap_daily(code, px[0])   # 監視銘柄ページと同じ計算
        ups = num(a.get("上昇余地(%)"))
        r = ai.get(code)
        air.append(r[2] if r else 0)
        sn = sen.get(code, {})
        d7 = (sn.get("news") or {}).get("d7") or {}
        ed = E.get(code)
        o = dict(px=rnd(px[1], (4 if px[1] < 1 else 2) if US else 1), lot=100, chg=rnd(px[2], 2), vol=rnd(px[3], 0),
                 val=rnd((vw or px[1]) * (px[3] or 0) / 1e8, 4), vw=rnd(vw, 2 if US else 1), mc=(e8("時価総額") if US else f(s, "時価総額(億円)", 2)) or None,
                 r5=f(t, "5日騰落率(%)"), r20=f(t, "20日騰落率(%)"), r250=f(b, "250日騰落率(%)"), pos=f(b, "52週レンジ位置(%)", 0),
                 per=f(l, "PER"), pbr=f(l, "PBR", 2), psr=f(l, "PSR", 2), dy=f(s, "配当利回り(%)", 2) if US or num(s.get("配当利回り(%)")) is not None else f(s, "予想配当利回り(%)", 2),
                 fper=f(s, "予想PER"), fog=f(s, "予想営業増益率(%)"),
                 ed=(ed[0] + ("*" if ed[1] == 2 else "")) if ed else None,
                 ev=f(s, "EV/EBITDA"), tv=f(v, "乖離率(ファンダ)(%)"), roe=f(s, "ROE(%)"), roa=f(s, "ROA(%)"),
                 eqr=f(s, "自己資本比率(%)"), fs=f(s, "Fスコア", 0), ev5=f(s, "総合評価", 0),
                 fy=(l.get("決算期") or "")[:7] or None, rev=e8("売上高"), sg=f(s, "売上高成長率(%)"), op=e8("営業利益"),
                 og=f(s, "営業利益成長率(%)"), opm=f(s, "営業利益率(%)"), ni=e8("当期純利益"), eps=None if fx else f(l, "EPS", 2),
                 cagr=f(s, "売上高CAGR(%)"), fcf=f(s, "FCF利回り(%)"),
                 shp=SH.get(code, [None])[0], shu=SH.get(code, [None] * 2)[1], m1=SH.get(code, [None] * 3)[2], m3=SH.get(code, [None] * 4)[3],
                 fd=f(g, "ファンダスコア", 0), ov=None, pb=None, inm=g.get("IN判定") or None, stp=f(g, "損切り", 4), t1=f(g, "利確1", 4), rr=f(g, "リスクリワード", 1),
                 inz=[f(g, "IN下限", 4), f(g, "IN上限", 4)] if num(g.get("IN下限")) is not None else [f(g, "IN転換ライン", 4)] if num(g.get("IN転換ライン")) is not None else None,
                 evt=g.get("イベント") or None,
                 ts=f(g, "テクニカルスコア", 0), tt=f(g, "トレンド系スコア", 0), to=f(g, "オシレーター系スコア", 0),
                 d25=f(n, "25日線乖離(%)"), d75=f(n, "75日線乖離(%)"), rsi=f(t, "RSI(14)(%)", 0),
                 rci9=f(t, "RCI(9)(%)", 0), rci26=f(t, "RCI(26)(%)", 0), hi=f(n, "52週高値乖離(%)"), vx=f(n, "出来高倍率(5日/50日)", 2),
                 sf=f(q, "空売り比率(浮動株%)", 2) if US else f(j, "大口空売り比率(%)", 2), sc=f(j, "空売り増減(%)"), sd=f(j, "空売り日数"), inst=f(j, "機関保有(%)"),
                 insd=f(j, "内部者保有(%)"), js=f(j, "需給スコア", 0), jj=j.get("需給判定") or None, jd=j.get("空売り基準日" if US else "信用残の申込日") or None,
                 cr=f(j, "信用倍率(倍)", 2), lb=f(j, "信用買残(株)", 0), lbc=f(j, "買残5日変化(%)"), ls=f(j, "信用売残(株)", 0),
                 gy=f(j, "逆日歩(円)", 2), kb=j.get("信用区分") or None, rg=j.get("規制等") or None,
                 an=max(num(a.get("アナリスト人数")) or 0, num(a.get("今期EPS予想人数")) or 0) or None, rt=f(a, "投資判断(1強い買い〜5強い売り)", 2) or None,   # 0 は「判断なし」
                 dn=(lambda x: x if sum(x) else None)([int((num(a.get(k1)) or 0) + (num(a.get(k2)) or 0)) for k1, k2 in (("強い買い", "買い"), ("中立", ""), ("売り", "強い売り"))]),
                 tg=f(a, "目標株価_平均", 2), up=rnd(ups, 1) if ups is not None and ups <= 200 else None, er=f(a, "今期EPS修正_30日(%)"),
                 ge=f(a, "来期EPS成長率(%)"), gs=f(a, "来期売上成長率(%)"), sp=f(a, "サプライズ_4期平均(%)"),
                 bt=int(a["予想超え回数(直近4期)"][0]) if re.match(r"\d/4$", a.get("予想超え回数(直近4期)") or "") else None,
                 ug=(num(a.get("格上げ数_90日")) or 0) - (num(a.get("格下げ数_90日")) or 0) if a.get("直近の判断変更日") else None,
                 ud=a.get("直近の判断変更日") or None, lo=f(a, "上昇余地_安値(%)"), rtc=f(a, "投資判断_3か月の変化", 2), ep=f(a, "今期EPS予想", 3),
                 rf=r[3][0] - r[3][1] if r and len(r) > 3 and r[3] else None,
                 nw=rnd(d7.get("avg"), 2) if (d7.get("n") or 0) >= 5 else None, rd=(sn.get("reddit") or {}).get("rank"))
        for k in keys:
            cols[k].append(o[k])
        k = K[code]
        head.append([code, unicodedata.normalize("NFKC", l.get("銘柄名") or k.get("name") or code), l.get("市場") or k.get("market") or "",
                     l.get("業種") or SEC.get(code, {}).get("sector33") or "―"])
    ix = {h[0]: i for i, h in enumerate(head)}
    lists = [[x["k"], x["t"], [ix[c] for c in x["c"] if c in ix]] for x in
             json.loads((BASE / "data/index_members.json").read_text(encoding="utf-8"))["lists"]]
    if US:
        import make_adr
        kind, _ = make_adr.adr_set()
        lists.append(["adr", "ADR・外国企業", [ix[c] for c in kind if c in ix]])
    # スクリーニングの既成の条件：該当銘柄は毎日の計算結果（dashboard_data.json）をそのまま使う
    dd = json.loads((F / "analysis" / "dashboard_data.json").read_text(encoding="utf-8"))
    rate = json.loads((F / "fx_latest.json").read_text(encoding="utf-8")) if US else {}
    yen = usdjpy(rate) if US else None
    pre = []
    for k, v in dd["screens"].items():
        if k in ("好需給株", "信用買残が重い株", "日経225採用候補", "注意銘柄") and not US:   # 数値の範囲だけでは表せない条件は、毎日の計算結果を使う
            pre.append([k, v["説明"], [ix[str(dd["stocks"][i][0])] for i in v["行"] if str(dd["stocks"][i][0]) in ix]])
    import listing_engine as eng
    dx, ai0 = eng.payload(US, yen)
    print("スクリーニングのデータ:", len(dx["stocks"]), "銘柄", len(dx["fields"]), "項目", f"1ドル={yen}円" if US else "")
    day = max(asof, key=asof.get)
    js = lambda x: json.dumps(x, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    html = (HERE / "listing_template.html").read_text(encoding="utf-8")
    for k, v in (("__N__", f"{len(head):,}"), ("__DAY__", day), ("__GEN__", f"{datetime.datetime.now():%m/%d %H:%M}"),
                 ("__URL__", "./"), ("__MKT__", "米国株" if US else "東証"), ("__CUR__", CUR), ("__US__", "true" if US else "false"),
                 ("__TOP__", "./index.html"), ("__X__", f"./list_x.js?v={datetime.datetime.now():%Y%m%d%H%M}"),
                 ("__PH__", "ティッカー・銘柄名で検索" if US else "コード・銘柄名で検索"), ("/*PRE*/0", js(pre)), ("/*SG*/0", js(sigdef())), ("/*NAV*/0", js(NAV)), ("/*HID*/0", js(HID).replace("ドル", CUR)), ("/*AIR*/0", js(air)), ("/*AIG*/0", js(ai0["g"] if ai0 else [])), ("/*AIB*/0", js(ai0["bt"] if ai0 else {})),
                 ("/*ENG*/", eng.engine(US, yen)), ("/*KW*/", (BASE / "watch_common.js").read_text(encoding="utf-8")), ("/*TABS*/0", js(TABS).replace("ドル", CUR)), ("/*HEAD*/0", js(head)), ("/*COLS*/0", js(cols)), ("/*LISTS*/0", js(lists))):
        html = html.replace(k, v)
    out = Path(sys.argv[sys.argv.index("--out") + 1]) if "--out" in sys.argv else SITE
    left = sorted(set(re.findall(r"__[A-Z]+__|/\*(?:[A-Z]{2,5})\*/", html)))
    assert not left, f"差し込み残り: {left}"
    try:
        prev = json.loads((SITE / "list_summary.json").read_text(encoding="utf-8"))["n"]
    except Exception:
        prev = 3000
    assert len(head) >= prev * 0.8 and len(dx["stocks"]) >= prev * 0.7, f"銘柄が少なすぎます: 表{len(head)}・財務{len(dx['stocks'])}（前回{prev}）"
    for name, text in (("list_x.js", "window.LISTX=" + js(dx) + ";"), ("list.html", html),
                       ("list_summary.json", js({"n": len(head), "day": day}))):
        (out / (name + ".tmp")).write_text(text, encoding="utf-8")
        (out / (name + ".tmp")).replace(out / name)
    print(f"銘柄一覧を作成: {len(head):,}銘柄・{day}終値（一覧 {len(html.encode()) / 1e6:.1f}MB・全項目 {(out / 'list_x.js').stat().st_size / 1e6:.1f}MB、別の日付の株価 {sum(v for k, v in asof.items() if k != day)}）")


# 古い一覧ページ → 銘柄一覧のどこを開くか（JS の式。h は # の後ろ）
OLD = {
    "charts.html": ("チャート一覧", "'tab=tec'"),
    "watch.html": ("監視銘柄", "'list=1'"),
    "fundamentals.html": ("スクリーニング", "h==='analyst'?'rank=an:cnt':h==='ai'?'rank=ai:m20':'open=cond'"),
    "patterns.html": ("チャート形状検索", r"/^[0-4]-[0-4]$/.test(h)?'shape='+h:'open=shape'"),
    "signals.html": ("売買シグナル", "'tab=sig'"),
    "one/index.html": ("株式分析ダッシュボードの一覧", "''"),
}


def redirect():
    """古い一覧ページを転送だけの短いページに替える。<html>・<body>・</head> を書かないのは、公開前の後処理（明暗スイッチなど）に触らせないため"""
    if not (SITE / "list.html").exists():
        raise SystemExit("list.html が無いので転送にしません")
    # 分析ダッシュボード（make_one_screen.py）は signals.html の中身を読む。次の回に売買シグナルの計算が失敗しても読めるよう残しておく
    sig = SITE / "signals.html"
    if sig.exists() and "const D=" in (t := sig.read_text(encoding="utf-8")):
        (BASE / "data" / "signals_prev.html").write_text(t, encoding="utf-8")
    for f, (name, js) in OLD.items():
        if not (SITE / f).parent.exists():
            continue
        to = ("../" if "/" in f else "./") + "list.html"
        (SITE / f).write_text(f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>銘柄一覧へ</title>
<script>(function(){{var h=location.hash.slice(1),t={js};location.replace('{to}'+(t?'#'+t:''));}})();</script>
<p>「{name}」は銘柄一覧にまとめました。<a href="{to}">銘柄一覧を開く</a></p>
""", encoding="utf-8")
    for f in ("watch_data.js", "fundamentals_simple.html", "fundamentals_nofin.html", "fundamentals_simple_nofin.html"):   # 使わなくなったファイル
        (SITE / f).unlink(missing_ok=True)
    print(f"古い一覧ページ {len(OLD)}枚を銘柄一覧への転送にしました")


if __name__ == "__main__":
    if "--redirect" in sys.argv:
        redirect()
    elif "--restore" in sys.argv:
        print("run_daily.sh（米国版は run_site.sh）の make_listing.py の2行を消し、make_home.py を .pre_list に戻すと、次の更新で元のページに戻ります")
    else:
        main()
