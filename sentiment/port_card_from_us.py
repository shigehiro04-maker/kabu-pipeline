"""米国版 one_screen_template.html のセンチメントのカード（CSS・HTML・JS）を東証版にそのまま写す（何度実行しても同じ結果）"""
from pathlib import Path
us = Path.home() / "米国株分析" / "one_screen_template.html"
jp = Path.home() / "株分析" / "one_screen_template.html"
u = us.read_text(encoding="utf-8"); j = jp.read_text(encoding="utf-8")

def cut(t, a, b, inclusive_b=False):
    i = t.index(a); k = t.index(b, i)
    return t[i:k + (len(b) if inclusive_b else 0)]

css = cut(u, "/* センチメント（2026-12-21） */", "@media (max-width:1100px){.sngrid{grid-template-columns:minmax(0,1fr)}}", True)
sec = cut(u, '<section class="card" id="sncard" hidden>', '<section class="card" id="cocard" hidden>')
js = cut(u, "/* ---------- センチメント（", "/* ---------- アナリスト予想")

if "id=\"sncard\"" not in j:
    j = j.replace("#an-det{margin-top:8px}", "#an-det{margin-top:8px}\n" + css, 1)
    j = j.replace('<section class="card" id="cocard" hidden>', sec + '<section class="card" id="cocard" hidden>', 1)
    j = j.replace("/* ---------- アナリスト予想", js + "/* ---------- アナリスト予想", 1)
else:   # すでにあるときは JS だけ入れ替える
    old = cut(j, "/* ---------- センチメント（", "/* ---------- アナリスト予想")
    j = j.replace(old, js, 1)
jp.write_text(j, encoding="utf-8")
print("写しました", j.count('id="sncard"'), j.count("センチメント（sentiment/make_sentiment.py"))
