"""ドル円ページの更新時刻が来ているか（live.yml が15分ごとに呼ぶ。2026-12-21）
直近3時間以内に過ぎた更新時刻があれば、その時刻（UTC）を出力する。無ければ何も出さない。
live.yml 側で「その時刻より後に usdjpy.yml を動かしていなければ起動」と判断するので、起動が遅れても取りこぼさない。"""
import datetime as dt, sys
from zoneinfo import ZoneInfo
JST, NY, UTC = ZoneInfo("Asia/Tokyo"), ZoneInfo("America/New_York"), dt.timezone.utc
SLOTS = [(JST, 8, 15), (JST, 12, 0),       # 朝（前日の米金利が出そろった後）・昼
         (NY, 9, 15), (NY, 10, 30)]        # 米CPI・雇用統計（米東部 8:30）の後。日本時間 冬 23:15・0:30／夏 22:15・23:30


def due(now):
    best = None
    for tz, h, m in SLOTS:
        for back in (0, 1):
            t = (now.astimezone(tz) - dt.timedelta(days=back)).replace(hour=h, minute=m, second=0, microsecond=0)
            if t.weekday() < 5 and dt.timedelta(0) <= now - t < dt.timedelta(hours=3) and (best is None or t > best):
                best = t
    return best


if __name__ == "__main__":
    now = dt.datetime.fromisoformat(sys.argv[1]).astimezone(UTC) if len(sys.argv) > 1 else dt.datetime.now(UTC)
    t = due(now)
    if t:
        print(t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"))
