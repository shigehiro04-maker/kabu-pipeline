"""トップページのカードのアイコン（自作の図形。48×48、外部の素材は使わない）。
地は濃い色、図は白、強調は赤＝上昇／緑＝下落だけ。w=白の線 f=白の面 m=薄い白 r/g=赤・緑の線 R/G=赤・緑の面"""
ICONS = {
    # 表の行。1行だけ選ばれている
    "list": '<rect class="m" x="11" y="11" width="26" height="6" rx="2"/><rect class="R" x="11" y="21" width="26" height="6" rx="2"/><rect class="m" x="11" y="31" width="26" height="6" rx="2"/><path class="f" d="M11 13a2 2 0 0 1 2-2h4v6h-4a2 2 0 0 1-2-2zM11 23a2 2 0 0 1 2-2h4v6h-4a2 2 0 0 1-2-2zM11 33a2 2 0 0 1 2-2h4v6h-4a2 2 0 0 1-2-2z"/>',
    # 星と通知の点
    "watch": '<path class="f" d="M23 10.5l4.1 8.4 9.2 1.3-6.7 6.5 1.6 9.2L23 31.5l-8.2 4.4 1.6-9.2-6.7-6.5 9.2-1.3z"/><circle class="R k" cx="35" cy="14" r="5"/>',
    # 指数の線と現在値
    "indices": '<path class="m" d="M10 32l7-8 6 4 12-14v23H12a2 2 0 0 1-2-2z"/><path class="w" d="M10 32l7-8 6 4 11-13"/><circle class="R" cx="35" cy="14" r="4"/>',
    # 大きさの違う四角の敷き詰め
    "heatmap": '<rect class="R" x="10" y="10" width="16" height="17" rx="2.5"/><rect class="G" x="28" y="10" width="10" height="10" rx="2.5"/><rect class="f" x="28" y="22" width="10" height="16" rx="2.5"/><rect class="m" x="10" y="29" width="7" height="9" rx="2.5"/><rect class="G o" x="19" y="29" width="7" height="9" rx="2.5"/>',
    # 恐怖から強欲までの計器
    "sentiment": '<path class="g t" d="M11.1 28.5A13.5 13.5 0 0 1 16.6 19"/><path class="w t" d="M20 17.2a13.5 13.5 0 0 1 8 0"/><path class="r t" d="M31.4 19a13.5 13.5 0 0 1 5.500 9.500"/><path class="w" d="M24 31l6-7.500"/><circle class="f" cx="24" cy="31" r="3.500"/>',
    # 中心から左右に押し合う売りと買い
    "jukyu": '<rect class="G" x="14" y="12" width="8.500" height="5.500" rx="2"/><rect class="G" x="10" y="21.200" width="12.500" height="5.500" rx="2"/><rect class="G" x="17" y="30.500" width="5.500" height="5.500" rx="2"/><rect class="R" x="25.500" y="12" width="12" height="5.500" rx="2"/><rect class="R" x="25.500" y="21.200" width="7" height="5.500" rx="2"/><rect class="R" x="25.500" y="30.500" width="10" height="5.500" rx="2"/><path class="w n" d="M24 9.500v29"/>',
    # 地球と、海の向こうの市場
    "adr": '<circle class="w n" cx="22.500" cy="25.500" r="12"/><path class="w n" d="M10.500 25.500h24M22.500 13.500c-7 7-7 17 0 24M22.500 13.500c7 7 7 17 0 24"/><circle class="R k" cx="33.500" cy="15" r="5"/>',
    # 回る業種の輪。いまの主役だけ外へ出る
    "sector": '<path class="R" d="M26.500 8.500A15 15 0 0 1 40 22h-7.200a7.800 7.800 0 0 0-6.300-6.300z"/><path class="f" d="M36.900 26A13 13 0 0 1 26 36.900v-6.100a7 7 0 0 0 4.800-4.800z"/><path class="m" d="M22 36.900A13 13 0 0 1 11.100 26h6.100a7 7 0 0 0 4.800 4.800z"/><path class="f o" d="M11.100 22A13 13 0 0 1 22 11.100v6.100a7 7 0 0 0-4.800 4.800z"/>',
    # 先に動く波と、遅れて続く波
    "leadlag": '<path class="w" d="M9.500 19c3.500-7.500 7-7.500 10.500 0s7 7.500 10.500 0"/><path class="r" d="M17.500 31c3.500-7.500 7-7.500 10.500 0s7 7.500 10.500 0"/>',
    # 半導体（利用者の指定）
    "ai_yosou": '<path class="w" style="stroke-width:2.600" d="M18 9v5M18 34v5M9 18h5M34 18h5M24 9v5M24 34v5M9 24h5M34 24h5M30 9v5M30 34v5M9 30h5M34 30h5"/><rect class="f" x="13" y="13" width="22" height="22" rx="4"/><rect class="R" x="18.500" y="18.500" width="11" height="11" rx="2.500"/>',
    # 値札
    "valuation": '<path class="f" d="M24.800 10.500H35a2.500 2.500 0 0 1 2.500 2.500v10.200a3 3 0 0 1-.9 2.100L25 36.900a3 3 0 0 1-4.200 0l-9.700-9.700a3 3 0 0 1 0-4.200l11.600-11.600a3 3 0 0 1 2.100-.9z"/><circle class="R" cx="31.500" cy="16.500" r="3"/><path class="b" d="M18 25l5 5M21.800 21.200l5 5"/>',
    # 暦と、発表のある日
    "kessan": '<path class="f" d="M13 12.500h22a3 3 0 0 1 3 3V19H10v-3.500a3 3 0 0 1 3-3z"/><path class="m" d="M10 21h28v14a3 3 0 0 1-3 3H13a3 3 0 0 1-3-3z"/><path class="w" d="M17 9.500v5M31 9.500v5"/><circle class="f" cx="17" cy="26" r="2"/><circle class="f" cx="24" cy="26" r="2"/><circle class="f" cx="17" cy="33" r="2"/><circle class="R" cx="31" cy="29.500" r="4.200"/>',
    # 円とドルの2枚の硬貨
    "usdjpy": '<circle class="w n" cx="18" cy="19" r="9.500"/><path class="w n" d="M14.500 14l3.500 4.500 3.500-4.500M18 18.500V24M15 19.500h6M15 22h6"/><circle class="R k" cx="31" cy="30" r="9.500"/><path class="w n" d="M34 27.200c-.6-1.200-1.700-1.700-3-1.700-1.800 0-3 .8-3 2.200 0 3 6.200 1.500 6.200 4.600 0 1.400-1.300 2.300-3.200 2.300-1.500 0-2.700-.6-3.300-1.800M31 23.800v12.400"/>',
    # 太さを変えて流れるお金
    "moneyflow": '<path class="m" d="M10 11c12 0 14 5 28 5v8c-14 0-16-5-28-5z"/><path class="R" d="M10 21c12 0 14 6 28 6v4c-14 0-16-5-28-5z"/><path class="f" d="M10 28c12 0 14 6 28 6v4c-14 0-16-3-28-3z"/>',
}
CSS = '''/* アイコン（home_icons.py） */
.ic{display:block;flex:0 0 auto;width:52px;height:52px;border-radius:14px;background:#15171c;--ir:#ff5a61;--ig:#35c79d}
.ic .w,.ic .r,.ic .g,.ic .b{fill:none;stroke:#fff;stroke-width:3;stroke-linecap:round;stroke-linejoin:round}.ic .r{stroke:var(--ir)}.ic .g{stroke:var(--ig)}.ic .b{stroke:#15171c;stroke-width:2.500}
.ic .n{stroke-width:2}.ic .t{stroke-width:5;stroke-linecap:butt}.ic .d{stroke-dasharray:.1 5}
.ic .f{fill:#fff}.ic .m{fill:#fff;fill-opacity:.3}.ic .R{fill:var(--ir)}.ic .G{fill:var(--ig)}.ic .o{fill-opacity:.55}.ic .k{stroke:#15171c;stroke-width:2.500}
:root[data-theme="dark"] .ic{background:#20242c}:root[data-theme="dark"] .ic .b,:root[data-theme="dark"] .ic .k{stroke:#20242c}
@media(prefers-color-scheme:dark){:root:where(:not([data-theme="light"])) .ic{background:#20242c}:root:where(:not([data-theme="light"])) .ic .b,:root:where(:not([data-theme="light"])) .ic .k{stroke:#20242c}}
.card>.ic{margin-bottom:8px}.ls a{align-items:center}.ls .ic{width:44px;height:44px;border-radius:12px}
@media(max-width:760px){.lm{display:none}.card>.ic{width:44px;height:44px;border-radius:12px;margin-bottom:4px}.ls a{flex-direction:row;flex-wrap:wrap;gap:0 10px;display:grid;grid-template-columns:40px minmax(0,1fr)}.ls .ic{width:40px;height:40px;grid-row:1/3;border-radius:11px}}
'''


def icon(k):
    return f'<svg class="ic" viewBox="0 0 48 48" aria-hidden="true">{ICONS[k]}</svg>'
