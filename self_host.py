#!/usr/bin/env python3
"""外部の配布元から読んでいたグラフの部品と文字（Inter）を、サイト内の vendor/ から読むように直す公開前の後処理（2026-12-25 作成）。東証版・米国版で同じファイル。
deploy_github.sh から毎回実行。何度実行しても同じ結果。
 ・このフォルダの vendor/ を data/charts/vendor/ に写し、HTML・CSS の読み込み先を書き換える（配布元が改ざんされても影響を受けず、閲覧者の IP アドレスも伝わらない）
 ・部品が vendor/ に無いときは、その読み込みは元のまま残す（ページは壊れない）
 ・部品の出どころ（npm）と SHA-256 は vendor/README.md
"""
import os, re, shutil, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SITE = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "data" / "charts"
SRC = HERE / "vendor"
CSS = "inter.css"
RE_PRE = re.compile(r'<link\b[^>]*rel=["\']preconnect["\'][^>]*https://fonts\.(?:googleapis|gstatic)\.com[^>]*>\n?')
RE_FONT = re.compile(r'https://fonts\.googleapis\.com/css2\?family=Inter:[^"\'\\)\s>]*')
JS = {"https://cdn.plot.ly/plotly-2.35.2.min.js": "plotly-2.35.2.min.js",
      "https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.min.js": "chart-4.4.1.umd.min.js"}
RE_LEFT = re.compile(r'(?:<script\b[^>]*\bsrc=|<link\b[^>]*\bhref=|@import\s+url\()\\?["\']?https?://[^"\'\\)\s>]+')


def main():
    if not (SRC / CSS).exists():
        sys.exit("vendor/ がありません")
    (SITE / "vendor").mkdir(exist_ok=True)
    have = set()
    for p in SRC.iterdir():
        if p.is_file() and not p.name.startswith("."):
            q = SITE / "vendor" / p.name
            if not q.exists() or q.read_bytes() != p.read_bytes():
                shutil.copyfile(p, q)
            have.add(p.name)
    n, left = 0, {}
    for d, ds, fs in os.walk(SITE):
        ds[:] = [x for x in ds if x not in (".git", "vendor", "intra")]
        up = os.path.relpath(SITE / "vendor", d).replace(os.sep, "/")
        up = up if up.startswith(".") else "./" + up
        for f in fs:
            if not f.endswith((".html", ".css")):
                continue
            p = Path(d) / f
            b = p.read_bytes()
            if b"https://fonts.g" not in b and b"https://cdn" not in b:
                continue
            t = b.decode("utf-8")
            u = RE_FONT.sub(f"{up}/{CSS}", RE_PRE.sub("", t))
            for a, x in JS.items():
                if x in have:
                    u = u.replace(a, f"{up}/{x}")
            if u != t:
                q = p.with_name(p.name + ".tmp"); q.write_bytes(u.encode("utf-8")); q.replace(p)
                n += 1
            for m in RE_LEFT.findall(u):
                left.setdefault(m[-90:], f)
    print(f"外部の部品をサイト内へ: {n} ファイルを更新")
    for m, f in left.items():
        print(f"  ※ 外部からの読み込みが残っています: {f} … {m}")


if __name__ == "__main__":
    main()
