#!/usr/bin/env python3
"""処理ごとの所要時間を測りながらコマンドを動かす（2026-12-23）。元のスクリプトには手を入れず、動いている Python の処理を2秒おきに見る。
使い方: python3 cloud/steptime.py 結果.tsv bash run_daily.sh
結果: 開始からの分・所要秒・処理名（長い順の一覧は標準出力とまとめに出す）。終了コードは元のコマンドのまま。"""
import os, re, subprocess, sys, time

out, cmd = sys.argv[1], sys.argv[2:]
t0, seen = time.time(), {}


def name(c):
    m = re.search(r"([^\s/]+\.py)((?:\s+\S+)*)", c)
    if not m or "steptime.py" in c or "multiprocessing" in c:
        return None
    a = " ".join(x for x in m[2].split() if len(x) < 30 and "/" not in x)[:60]
    d = re.search(r"([^\s/]+)/" + re.escape(m[1]), c)
    return ((d[1] + "/") if d and d[1] not in ("kabu-pipeline", "株分析", "米国株分析", "bin") else "") + m[1] + (" " + a if a else "")


p = subprocess.Popen(cmd)
while p.poll() is None:
    try:
        ps = subprocess.run(["ps", "-axo", "pid=,ppid=,command="], capture_output=True, text=True, errors="replace").stdout
    except OSError:
        ps = ""
    now, live = time.time(), {}
    for ln in ps.splitlines():
        f = ln.split(None, 2)
        if len(f) == 3 and re.search(r"python", f[2], re.I) and name(f[2]):
            live[f[0]] = (f[1], name(f[2]))
    for pid, (pp, n) in live.items():
        if pp in live and live[pp][1] == n:   # 分担のための子の処理は数えない
            continue
        k = (pid, n)
        seen.setdefault(k, [now, now])[1] = now
    time.sleep(2)
rows = sorted(((a - t0, b - a + 2, n) for (_, n), (a, b) in seen.items()))
with open(out, "w", encoding="utf-8") as fh:
    fh.writelines(f"{a / 60:.1f}\t{s:.0f}\t{n}\n" for a, s, n in rows)
txt = [f"処理時間（全体 {(time.time() - t0) / 60:.1f}分、Python の処理の合計 {sum(r[1] for r in rows) / 60:.1f}分）", "開始(分)\t所要(分)\t処理"]
txt += [f"{a / 60:.1f}\t{s / 60:.1f}\t{n}" for a, s, n in sorted(rows, key=lambda r: -r[1])[:45]]
print("\n".join(txt), flush=True)
if os.environ.get("GITHUB_STEP_SUMMARY"):
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
        fh.write("\n```\n" + "\n".join(txt) + "\n```\n")
sys.exit(p.returncode)
