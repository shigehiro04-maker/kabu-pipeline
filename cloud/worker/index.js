// 株分析の日次更新を、決まった時刻に GitHub Actions で始めさせる Cloudflare Worker。
// GitHub の定時実行（schedule）は混むと何時間も遅れるため、Cloudflare の定時実行（Cron Triggers）から
// workflow_dispatch（auto=true）で起動する。鍵 GH_TOKEN は kabu-pipeline の Actions 読み書きだけの権限。
//   設定: wrangler.toml（10分おき）と下の SLOTS（時刻は UTC）
//   鍵の登録: npx wrangler secret put GH_TOKEN
// 2026-12-10: 起動の約50分後にもう一度起き、その回が GitHub 側で取り消されていたら（Mac のサーバーが
//   空かず「runner を確保できない」で取り消されることがある）起動し直す「見回り」を追加。
// 2026-12-11: 見回りで起動し直すときは Intel の Mac（macos-15-intel）を使う。
// 2026-12-23: 見回りで起動し直すサーバーを Linux（ubuntu-latest）に。見回りを起動の20分後にし（Mac の割り当て失敗は15分で決まる）、
//   これまでの50分後も二重の備えとして残す（動いている回があれば何もしない）。
// 2026-12-17: 主要指数の「いまの値」（live.yml）を15分おきに起動する。東証の取引時間か、米国の取引時間・時間外
//   （先物が動いている間）だけ。wrangler.toml の定時実行を5分おきにした（毎時0・15・30・45分に当たるように）。
const REPO = "shigehiro04-maker/kabu-pipeline";

// Cloudflare 無料プランの定時実行は1アカウント5個までなので、10分おきの1個だけにして、
// 下の時刻表（UTC の「時:分」、月〜金）に当たったときだけ動く。
//   kind: "start"（起動）| "check"（見回り：その回が取り消されていたら起動し直す）、us: 米国の夏/冬時間
const SLOTS = {
  "06:40": { wf: "daily.yml", kind: "start" },              // 東証 15:40
  "07:00": { wf: "daily.yml", kind: "check" },              // 東証 16:00 見回り
  "07:30": { wf: "daily.yml", kind: "check" },              // 東証 16:30 見回り（2回目）
  "11:40": { wf: "daily.yml", kind: "start" },              // 東証 20:40
  "12:00": { wf: "daily.yml", kind: "check" },              // 東証 21:00 見回り
  "12:30": { wf: "daily.yml", kind: "check" },              // 東証 21:30 見回り（2回目）
  // 米国：引け（ニューヨーク 16:00）の30分後。夏時間は UTC 20:30（日本時間 5:30）、冬時間は UTC 21:30（6:30）。
  // UTC の月〜金 = 日本時間の火〜土
  "20:30": { wf: "us_daily.yml", kind: "start", us: "summer" },
  "20:50": { wf: "us_daily.yml", kind: "check", us: "summer" }, // 夏 5:50 見回り
  "21:20": { wf: "us_daily.yml", kind: "check", us: "summer" }, // 夏 6:20 見回り（2回目）
  "21:30": { wf: "us_daily.yml", kind: "start", us: "winter" },
  "21:50": { wf: "us_daily.yml", kind: "check", us: "winter" }, // 冬 6:50 見回り
  "22:20": { wf: "us_daily.yml", kind: "check", us: "winter" }, // 冬 7:20 見回り（2回目）
};

// 「いまの値」を更新する市場（live.yml の markets）。どちらも動いていなければ空
//   東証：日本時間の月〜金 9:00〜15:45（fetch_live.py は 15:40 まで。祝日は fetch_live.py 側で送らない）
//   米国：米東部時間 日曜18:00〜金曜17:00（毎日17:00〜18:00は休み）。取引時間中も時間外も fetch_live.py が判断する
function liveMarkets(d) {
  const parts = (tz) => {
    const p = Object.fromEntries(new Intl.DateTimeFormat("en-US", {
      timeZone: tz, weekday: "short", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
    }).formatToParts(d).map(x => [x.type, x.value]));
    return { wd: p.weekday, min: Number(p.hour) * 60 + Number(p.minute), h: Number(p.hour) };
  };
  const m = [];
  const jp = parts("Asia/Tokyo");
  if (!["Sat", "Sun"].includes(jp.wd) && jp.min >= 9 * 60 && jp.min <= 15 * 60 + 45) m.push("jp");
  const ny = parts("America/New_York");
  const usOff = ny.wd === "Sat" || (ny.wd === "Sun" && ny.h < 18) || (ny.wd === "Fri" && ny.h >= 17) || ny.h === 17;
  if (!usOff) m.push("us");
  return m;
}

// いまニューヨークが夏時間（EDT）なら true
function nyIsDST(d = new Date()) {
  const name = new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", timeZoneName: "short" })
    .formatToParts(d).find(p => p.type === "timeZoneName")?.value || "";
  return name === "EDT";
}

function gh(env, path, init = {}) {
  return fetch(`https://api.github.com/repos/${REPO}${path}`, {
    ...init,
    headers: {
      "Authorization": `Bearer ${env.GH_TOKEN}`,
      "Accept": "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "kabu-dispatch-worker",
      "Content-Type": "application/json",
    },
  });
}

async function dispatch(env, wf, runner) {
  const r = await gh(env, `/actions/workflows/${wf}/dispatches`, {
    method: "POST",
    body: JSON.stringify({ ref: "main", inputs: runner ? { auto: "true", runner } : { auto: "true" } }),
  });
  if (r.status !== 204) {
    throw new Error(`GitHub への起動依頼に失敗: ${r.status} ${await r.text()}`);
  }
  console.log(`起動しました: ${wf}${runner ? "（" + runner + "）" : ""} ${new Date().toISOString()}`);
}

// 直近 minutes 分に作られた実行のうち、成功・実行中・待機中のものがあるか
async function hasLiveRun(env, wf, minutes) {
  const since = new Date(Date.now() - minutes * 60000).toISOString().slice(0, 19) + "Z";
  const r = await gh(env, `/actions/workflows/${wf}/runs?per_page=20&created=%3E%3D${since}`);
  if (!r.ok) throw new Error(`実行の一覧を取れません: ${r.status}`);
  const runs = (await r.json()).workflow_runs || [];
  const live = runs.filter(x => x.status !== "completed" || x.conclusion === "success");
  console.log(`${wf}: 直近${minutes}分の実行 ${runs.length} 件（成功・実行中 ${live.length} 件）`);
  return live.length > 0;
}

export default {
  async scheduled(event, env, ctx) {
    const t = new Date(event.scheduledTime);
    // 「いまの値」：毎時0・15・30・45分に、動いている市場だけ起動（失敗しても日次更新の処理は続ける）
    if (t.getUTCMinutes() % 15 === 0) {
      const m = liveMarkets(t);
      if (m.length) {
        try {
          const r = await gh(env, `/actions/workflows/live.yml/dispatches`, {
            method: "POST", body: JSON.stringify({ ref: "main", inputs: { markets: m.join(",") } }),
          });
          console.log(r.status === 204 ? `いまの値を起動: ${m.join(",")}` : `いまの値の起動に失敗: ${r.status} ${await r.text()}`);
        } catch (e) { console.log(`いまの値の起動に失敗: ${e.message}`); }
      }
    }
    const dow = t.getUTCDay();                       // 0=日 … 6=土
    if (dow === 0 || dow === 6) return;
    const key = `${String(t.getUTCHours()).padStart(2, "0")}:${String(t.getUTCMinutes()).padStart(2, "0")}`;
    const slot = SLOTS[key];
    if (!slot) return;                               // 時刻表に無い時刻は何もしない
    if (slot.us) {
      const dst = nyIsDST(new Date(event.scheduledTime));
      if ((slot.us === "summer") !== dst) {
        console.log(`米国：${dst ? "夏" : "冬"}時間のため、この時刻（UTC ${key}）は見送り`);
        return;
      }
    }
    if (slot.kind === "check") {
      // 起動から約20分・50分。その回が成功・実行中・待機中なら何もしない。取り消し・失敗・未起動なら起動し直す
      if (await hasLiveRun(env, slot.wf, 75)) return;
      console.log(`${slot.wf}: 起動した回が見当たらない／取り消されたため、起動し直します`);
    }
    // 見回りで起動し直すときは、混みやすい Mac（macos-15）ではなく Linux を使う（2026-12-23。それまでは macos-15-intel）
    const runner = slot.kind === "check" ? "ubuntu-latest" : undefined;
    // 一時的な失敗に備えて3回まで試す
    for (let i = 1; i <= 3; i++) {
      try { await dispatch(env, slot.wf, runner); return; }
      catch (e) { console.log(`${i}回目: ${e.message}`); if (i === 3) throw e; await new Promise(r => setTimeout(r, 20000)); }
    }
  },
};
