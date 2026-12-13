// Garmin Personal MCP — 雲端版（Cloudflare Workers）
// 手機版、網頁版 AI 用網址連接，不用開電腦。只查最近資料；
// 全部歷史同步、個人最佳、儀錶板請用本機版。
// 環境變數：GARMIN_PERSONAL_API_KEY（你的 Garmin 金鑰）、
//           MCP_ACCESS_TOKEN（自己設的長密碼，保護這個網址）

const API = "https://apis.garmin.com";
let cached = { token: null, until: 0 };

async function bearer(env) {
  if (cached.token && Date.now() < cached.until) return cached.token;
  const key = (env.GARMIN_PERSONAL_API_KEY || "").replace(/^ApiKey\s+/i, "");
  const r = await fetch(`${API}/personalapitoken-service/personal-api/personal-api-key/token`, {
    method: "POST",
    headers: { Authorization: `ApiKey ${key}`, "Content-Type": "application/json" },
    body: "{}",
  });
  if (!r.ok) throw new Error(`Garmin token exchange failed: ${r.status}`);
  const j = await r.json();
  cached = { token: j.access_token, until: Date.now() + 5.5 * 3600 * 1000 };
  return cached.token;
}

async function get(env, path) {
  const t = await bearer(env);
  const r = await fetch(`${API}${path}`, { headers: { Authorization: `Bearer ${t}` } });
  if (!r.ok) throw new Error(`Garmin API ${path} -> ${r.status}`);
  return r.json();
}

function day(offset = 0) {
  const d = new Date(Date.now() + 8 * 3600 * 1000 - offset * 86400 * 1000);
  return d.toISOString().slice(0, 10);
}

async function health(env, date) {
  const [daily, sleep] = await Promise.all([
    get(env, `/usersummary-service/v2/dailysummaries?startDate=${date}&endDate=${date}`),
    get(env, `/sleep-service/sleep/dailySleep?date=${date}`).catch(() => null),
  ]);
  const d = Array.isArray(daily) ? daily[0] : daily;
  return {
    date,
    steps: d?.totalSteps ?? null,
    restingHeartRate: d?.restingHeartRate ?? null,
    stress: d?.averageStressLevel ?? null,
    calories: d?.totalKilocalories ?? null,
    bodyBattery: d?.bodyBatteryMostRecentValue ?? null,
    sleepSeconds: sleep?.dailySleepDTO?.sleepTimeSeconds ?? null,
    sleepScore: sleep?.dailySleepDTO?.sleepScores?.overall?.value ?? null,
  };
}

async function activities(env, limit) {
  const list = await get(env,
    `/activitylist-service/activities/search/activities?start=0&limit=${Math.min(limit || 10, 20)}`);
  return (Array.isArray(list) ? list : []).map((a) => ({
    name: a.activityName, type: a.activityType?.typeKey,
    start: a.startTimeLocal, minutes: Math.round((a.duration || 0) / 60),
    km: a.distance ? +(a.distance / 1000).toFixed(2) : null,
    calories: a.calories ?? null, avgHeartRate: a.averageHR ?? null,
  }));
}

const TOOLS = [
  { name: "garmin_health", description: "查某一天的步數、靜止心率、壓力、熱量、身體電量與睡眠",
    inputSchema: { type: "object", properties: {
      date: { type: "string", description: "YYYY-MM-DD，省略為今天" } } } },
  { name: "garmin_recent_activities", description: "查最近的運動紀錄",
    inputSchema: { type: "object", properties: {
      limit: { type: "number", description: "1 到 20，預設 10" } } } },
];

async function callTool(env, name, args) {
  if (name === "garmin_health") return health(env, args?.date || day());
  if (name === "garmin_recent_activities") return activities(env, args?.limit);
  throw new Error(`unknown tool: ${name}`);
}

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    const given = (req.headers.get("Authorization") || "").replace(/^Bearer\s+/i, "")
      || url.searchParams.get("token") || "";
    if (!env.MCP_ACCESS_TOKEN || given !== env.MCP_ACCESS_TOKEN) {
      return new Response("unauthorized", { status: 401 });
    }
    if (url.pathname === "/health") {
      const data = await health(env, url.searchParams.get("date") || day());
      return Response.json(data);
    }
    if (url.pathname === "/mcp" && req.method === "POST") {
      const msg = await req.json();
      const reply = (result) => Response.json({ jsonrpc: "2.0", id: msg.id ?? null, result });
      try {
        if (msg.method === "initialize") {
          return reply({ protocolVersion: "2024-11-05",
            capabilities: { tools: {} },
            serverInfo: { name: "garmin-personal-mcp-cloud", version: "1.0.0" },
            instructions: "雲端版只查最近資料。使用者要全部歷史、個人最佳或儀錶板時，建議改用本機版 garmin-personal-mcp-zh。" });
        }
        if (msg.method === "tools/list") return reply({ tools: TOOLS });
        if (msg.method === "tools/call") {
          const data = await callTool(env, msg.params.name, msg.params.arguments);
          return reply({ content: [{ type: "text", text: JSON.stringify(data, null, 2) }] });
        }
        return reply({});
      } catch (e) {
        return Response.json({ jsonrpc: "2.0", id: msg.id ?? null,
          error: { code: -32000, message: String(e.message || e) } });
      }
    }
    return new Response("garmin-personal-mcp cloud: POST /mcp or GET /health", { status: 200 });
  },
};
