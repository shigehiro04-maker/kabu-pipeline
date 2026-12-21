"""解説文を計算結果から自動で組み立てる（2026-12-21 追加。通信なし・AI は使わない）。
sector_rotation.py が毎回呼び、ページ先頭の「解説」に入れる。手書きの補足は memo.html に書くと先頭に出る（任意）。
"""
import numpy as np
import pandas as pd


def n(v, d=1, u="%"):
    return ("+" if v > 0 else "−" if v < 0 else "±") + f"{abs(v):.{d}f}{u}"


def names(t, q=None, k=4):
    x = list(t["name"] if q is None else t.loc[t["局面"] == q, "name"])
    return "、".join(x[:k]) + (f"など{len(x)}業種" if len(x) > k else "") if x else "なし"


def moved(t, to):
    return list(t.loc[(t["局面"] == to) & (t["局面_4週前"] != to) & t["局面_4週前"].astype(bool), "name"])


def _market(t, lab, wide=None):
    li = []
    top = t.loc[t["局面"] == "Leading"]
    if len(top):
        r = top.sort_values("1ヶ月_対市場", ascending=False).iloc[0]
        li.append(f"<b>先導（強い・加速）</b>：{names(t, 'Leading', 6)}。このうち1ヶ月の対市場が最も大きいのは{r['name']}（{n(r['1ヶ月_対市場'])}）です。")
    else:
        li.append("<b>先導（強い・加速）</b>の業種はありません。主導する業種がはっきりしない状態です。")
    a, b = moved(t, "Leading"), moved(t, "Weakening")
    c, d = moved(t, "Improving"), moved(t, "Lagging")
    ch = [f"{lbl}：{'、'.join(x[:6])}{'など' if len(x) > 6 else ''}" for lbl, x in
          (("先導へ", a), ("減速へ", b), ("改善へ", c), ("劣後へ", d)) if x]
    li.append("<b>4週前からの変化</b>：" + ("　／　".join(ch) if ch else "局面が変わった業種はありません") + "。")
    s = t.sort_values("1ヶ月_対市場")
    lo, hi = s.iloc[0], s.iloc[-1]
    li.append(f"<b>1ヶ月の対市場</b>：最も強いのは{hi['name']}（{n(hi['1ヶ月_対市場'])}）、最も弱いのは{lo['name']}（{n(lo['1ヶ月_対市場'])}）。")
    w = t.sort_values("1週_対市場")
    li.append(f"<b>この1週間の対市場</b>：上位は{w.iloc[-1]['name']}（{n(w.iloc[-1]['1週_対市場'])}）・{w.iloc[-2]['name']}（{n(w.iloc[-2]['1週_対市場'])}）、"
              f"下位は{w.iloc[0]['name']}（{n(w.iloc[0]['1週_対市場'])}）・{w.iloc[1]['name']}（{n(w.iloc[1]['1週_対市場'])}）。")
    reb = t[(t["1ヶ月_対市場"] > 5) & (t["3ヶ月_対市場"] < -5)]
    if len(reb):
        li.append("<b>急反発の途中</b>：" + "、".join(f"{r['name']}（1ヶ月{n(r['1ヶ月_対市場'])}・3ヶ月{n(r['3ヶ月_対市場'])}）" for _, r in reb.iterrows())
                  + "。3ヶ月ではまだ市場に負けており、戻りの途中か流れの転換かはこの数字だけでは判別できません。")
    if wide is not None:
        li.append(wide)
    return "<ul>" + "".join(f"<li>{x}</li>" for x in li) + "</ul>"


def _phase(r, lab):
    sc = sorted(r["scores"].items(), key=lambda x: -x[1])
    m, lv = r["metrics"], r["levels"]
    c = r["conviction"]
    word = "はっきりした判定です" if c >= 0.30 else "やや優勢という程度です" if c >= 0.10 else "ほぼ拮抗しており、局面の境目にいます"
    h = r["history"]["局面"]
    prev = h.iloc[-2] if len(h) > 1 else None
    chg = f"先月末の{prev}から変わりました。" if prev and prev != r["phase"] else ""
    on = [s["条件"] for s in r["signals"] if s["点灯"]]
    t = (f"<b>{lab}</b>：{r['phase']}（{r['season']}、スコア{n(sc[0][1], 2, '')}）。{chg}2位は{sc[1][0]}（{n(sc[1][1], 2, '')}）で、{word}。"
         f"6ヶ月で株価{n(m['株価 6ヶ月変化(%)'])}、業績{n(m['EPS 6ヶ月変化(%)'])}、PER{n(m['PER 6ヶ月変化(%)'])}、長期金利{n(m['長期金利 6ヶ月変化(%pt)'], 2, '%pt')}。"
         f"次の{r['next']}へのサインは{len(r['signals'])}つのうち{len(on)}つ点灯" + (f"（{'、'.join(on)}）" if on else "") + "。")
    ey = 100 / lv["PER"]; gap = ey - lv["長期金利"]
    e = f"{lab}は益回り{ey:.1f}%に対し長期金利{lv['長期金利']:.2f}%で、株が{abs(gap):.1f}%pt{'上回っています' if gap >= 0 else '下回っています'}"
    return t, e


def build(results, phases, macro_p, regime, prev_regime, scen, info, px, chg, meets, asof):
    us, jp = results["us"]["table"], results["jp17"]["table"]
    mp = macro_p
    lvl = lambda k: float(mp.loc[k, "現在値"])
    m3 = lambda k: float(mp.loc[k, "3ヶ月変化"])
    reg = regime["regime"].split("（")[0]
    h = [f"<h2>解説 <small>{asof}時点</small></h2><h3>結論（3行）</h3><ol>"]
    same = prev_regime["regime"].split("（")[0] == reg
    pol = ""
    for b in dict.fromkeys(x[0] for x in chg):            # 銀行ごとに1文（直近3ヶ月の回数と今の水準）
        c = [x for x in chg if x[0] == b]
        up, dn = sum(v > p for _, _, p, v in c), sum(v < p for _, _, p, v in c)
        act = "・".join(([f"{up}回利上げ"] if up else []) + ([f"{dn}回利下げ"] if dn else []))
        pol += f"{b}は3ヶ月で{act}し、{c[-1][3]:.2f}%{'（上限）' if b == 'FRB' else ''}です。"
    hike = any(v > p for _, _, p, v in chg)
    twist = "市況は減速を示す一方、金融は引き締めです。" if hike and not regime["growth"] else ""
    h.append(f"<li><b>局面の自動判定は「{reg}」。</b>1ヶ月前" + ("と同じです。" if same else f"の「{prev_regime['regime'].split('（')[0]}」から変わりました。")
             + f"3ヶ月で銅{n(m3('HG=F'))}、原油{n(m3('CL=F'))}、米10年金利{n(m3('^TNX'), 2, '%pt')}。{pol}{twist}</li>")
    h.append(f"<li><b>米国の先導は{names(us, 'Leading')}。</b>改善中（弱いが回復）は{names(us, 'Improving')}、劣後は{names(us, 'Lagging')}。総合スコアの上位は{names(us.iloc[:3])}です。</li>")
    h.append(f"<li><b>日本（17業種）の先導は{names(jp, 'Leading')}。</b>改善中は{names(jp, 'Improving')}、劣後は{names(jp, 'Lagging')}。総合スコアの上位は{names(jp.iloc[:3])}です。</li></ol>")
    # 四季
    if phases:
        h.append("<h3>相場の四季：" + "、".join(f"{l}は「{phases[k]['phase']}（{phases[k]['season']}）」" for k, l in (("us", "米国"), ("jp", "日本")) if k in phases) + "</h3><ul>")
        eys = []
        for k, l in (("us", "米国"), ("jp", "日本")):
            if k in phases:
                a, e = _phase(phases[k], l); h.append(f"<li>{a}</li>"); eys.append(e)
        h.append(f"<li><b>金利に対する余裕</b>（益回り＝1÷PER）：{'。'.join(eys)}。</li>")
        h.append("<li><b>業績データの時点</b>：" + "、".join(f"{l}は{phases[k]['eps_last']}（{phases[k]['eps_note']}）" for k, l in (("us", "米国"), ("jp", "日本")) if k in phases) + "。それより後は横ばいとして計算しています。</li></ul>")
    # 市場別
    wide = None
    if "RSP" in px:
        r3 = lambda c: (px[c].dropna().iloc[-1] / px[c].dropna().iloc[-64] - 1) * 100
        a, b = r3("RSP"), r3("SPY")
        wide = (f"<b>市場の幅</b>：3ヶ月で均等加重{n(a)}、時価総額加重{n(b)}。"
                + ("大型株に偏った上昇（または下落の軽さ）です。" if b - a > 2 else "大型株より、市場全体のほうが強い形です。" if a - b > 2 else "偏りは小さめです。"))
    h.append("<h3>現状：米国</h3>" + _market(us, "米国", wide))
    note = None
    if "jp33" in results:
        t33 = results["jp33"]["table"]
        note = f"<b>33業種（自作指数）</b>：先導は{names(t33, 'Leading', 6)}。総合スコアの上位は{names(t33.iloc[:3])}。売買代金で加重しているため、値動きは公式指数より大きく出ます。"
    h.append("<h3>現状：日本（17業種）</h3>" + _market(jp, "日本", note))
    # 見通し
    sk = [f"S{i+1}" for i in range(len(scen))]
    sn = list(scen)
    rows = ""
    for q, l, c, why in (("Leading", "先導：強い・加速", "pos", "相対的な強さが続き、勢いも増している"),
                         ("Improving", "改善：弱い・回復中", "", "まだ市場より弱いが、勢いは戻っている。RS-Ratio が100を超えると先導入り"),
                         ("Weakening", "減速：強い・失速", "", "まだ市場より強いが、勢いが落ちている。RS-Ratio が100を割ると劣後入り"),
                         ("Lagging", "劣後：弱い・悪化", "neg", "市場より弱く、勢いも戻っていない")):
        L = " style='text-align:left'"
        rows += f"<tr><td{L}><b class='{c}'>{l}</b></td><td{L}>{names(us, q, 11)}</td><td{L}>{names(jp, q, 17)}</td><td{L}>{why}</td></tr>"
    L = " style='text-align:left'"
    h.append("<h3>1〜3ヶ月の見通し（RRGの回転＋シナリオ）</h3><div class='scroll'><table class='tbl' style='white-space:normal'><thead><tr>"
             f"<th{L}>モデル上の位置</th><th{L}>米国</th><th{L}>日本</th><th{L}>意味</th></tr></thead><tbody>{rows}</tbody></table></div>")
    h.append("<p><b>シナリオごとに有利・不利になりやすい業種</b>（3ヶ月の対市場の試算）</p><ul>")
    for i, (nm, s) in enumerate(scen.items()):
        k = sk[i]
        def hl(t):
            x = t.sort_values(k)
            return (f"{x.iloc[-1]['name']}{n(x.iloc[-1][k])}・{x.iloc[-2]['name']}{n(x.iloc[-2][k])}　⇔　"
                    f"{x.iloc[0]['name']}{n(x.iloc[0][k])}・{x.iloc[1]['name']}{n(x.iloc[1][k])}")
        h.append(f"<li><b>{nm}（{s['prob']:.0%}）</b><br>米国：{hl(us)}<br>日本：{hl(jp)}</li>")
    ev = pd.concat([us["シナリオ期待値"], jp["シナリオ期待値"]])
    h.append(f"</ul><p>確率で加重した期待値は、日米の業種全体で{n(ev.min())}〜{n(ev.max())}です。"
             + ("差は小さく、モデルは特定の業種に大きく傾く根拠を示していません。" if ev.abs().max() < 2.5 else "業種間の差が比較的大きく出ています。") + "</p>")
    if info.get("mode") == "auto":
        w = info["why"]
        me = info["meta"]
        h.append(f"<p><b>シナリオの前提の決まり方</b>：変化の大きさは直近1年の値動きの幅から決めています。確率は過去の頻度です。{me['from'][:4]}年以降の{me['weeks']:,}週について、"
                 "その後3ヶ月の動きがどのシナリオに一番近かったかを数えています。95%の幅は "
                 + "、".join(f"{k} {a:.0%}〜{b:.0%}".replace("%〜", "〜") for k, (a, b) in info["band"].items()) + " です。</p>")
        h.append("<p><b>いま出ている市場のサイン（参考。確率には使っていません）</b>："
                 + "　／　".join(f"{k} 寄り … {'、'.join(v) if v else 'なし'}" for k, v in w.items()) + "。</p>")
    # チェックリスト
    def hl3(k):
        s = px[k].dropna().iloc[-63:]; return float(s.min()), float(s.max())
    rl = "".join(f"<tr><td{L}>{a}</td><td{L}>{b}</td><td{L}>{c}</td></tr>" for a, b, c in [
        (f"米10年金利（現在{lvl('^TNX'):.2f}%）", "3ヶ月の高値{1:.2f}%を上抜け → 不動産・公益・医薬品など金利に弱い業種に逆風".format(*hl3("^TNX")),
         "3ヶ月の安値{0:.2f}%を下抜け → 同じ業種に追い風".format(*hl3("^TNX"))),
        (f"WTI原油（現在{lvl('CL=F'):.0f}ドル）", "{1:.0f}ドル超 → エネルギーに追い風、インフレ再燃".format(*hl3("CL=F")), "{0:.0f}ドル割れ → エネルギーに逆風".format(*hl3("CL=F"))),
        (f"ドル円（現在{lvl('JPY=X'):.1f}円）", "{1:.1f}円超の円安 → 為替βがプラスの業種に追い風".format(*hl3("JPY=X")), "{0:.1f}円割れの円高 → 同じ業種に逆風".format(*hl3("JPY=X"))),
        (f"VIX（現在{lvl('^VIX'):.1f}）", "25超 → リスクオフ（S4 寄りのサイン）", "20未満で安定 → 落ち着いた相場"),
        (f"S&amp;P500（現在{px['^GSPC'].dropna().iloc[-1]:,.0f}）", "3ヶ月の高値{1:,.0f}を上抜け → 上昇トレンド再開".format(*hl3("^GSPC")), "3ヶ月の安値{0:,.0f}を下抜け → 下落トレンド継続".format(*hl3("^GSPC")))])
    h.append("<h3>判断チェックリスト</h3><div class='scroll'><table class='tbl' style='white-space:normal'><thead><tr>"
             f"<th{L}>見る指標</th><th{L}>上に動いたとき</th><th{L}>下に動いたとき</th></tr></thead><tbody>{rl}</tbody></table></div>")
    # 日程
    li = [f"<b>{b}</b>：{pd.Timestamp(d).year}/{pd.Timestamp(d).month}/{pd.Timestamp(d).day}に{p:.2f}%→{v:.2f}%（{'利上げ' if v > p else '利下げ'}）" + ("。日付は適用日、金利は誘導目標の上限" if b == "FRB" else "") for b, d, p, v in chg]
    md = lambda d: f"{pd.Timestamp(d).month}/{pd.Timestamp(d).day}"
    li += [f"<b>次の{k}</b>：" + ("、".join(md(d) for d in v) + "（結果発表日）" if v else "日程が未登録です（policy.py に翌年分を足してください）") for k, v in meets.items()]
    mo = pd.Timestamp(asof).month
    li.append("<b>決算の時期</b>：米国は1・4・7・10月の中旬から、日本は1・4・7・10月の下旬から翌月中旬まで" + ("。まもなく集中時期に入ります。" if mo in (12, 3, 6, 9) else "。"))
    h.append("<h3>金融政策と今後の予定</h3><ul>" + "".join(f"<li>{x}</li>" for x in li) + "</ul>")
    lowr = int((pd.concat([us["R2"], jp["R2"]]) < 0.2).sum()); tot = len(us) + len(jp)
    h.append("<h3>このモデルの限界</h3><ul>"
             f"<li>β（マクロへの感応度）は過去3年の平均で、因果関係ではありません。日米{tot}業種のうち{lowr}業種は R² が0.2未満で、シナリオの数字の当てはまりが弱い業種です。</li>"
             "<li>シナリオの確率は過去の平均的な頻度で、いまの市場環境は反映していません（反映させる方法も検証しましたが、頻度より当たりませんでした）。3ヶ月の期間が重なるため独立したデータは少なく、シナリオの分け方でも変わります。</li>"
             "<li>RRGは「いまの勢い」を示すもので、予測ではありません。</li>"
             "<li>この解説は計算結果から自動で組み立てた文章で、特定の業種や銘柄の売買をすすめるものではありません。値動きの理由（ニュース）は含みません。</li></ul>")
    return "".join(h)
