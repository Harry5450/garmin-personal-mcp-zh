#!/usr/bin/env python3
"""Garmin Personal API MCP server (stdio, JSON-RPC 2.0).

Lets an AI assistant read *your own* Garmin Connect data through Garmin's
official Personal API. Each user creates their own key in Garmin Connect
(Settings -> Personal API Key) and provides it via the
GARMIN_PERSONAL_API_KEY environment variable. The key never leaves the
user's machine and is only sent to Garmin's token endpoint.

No third-party MCP SDK is required: the wire protocol is implemented
directly so the server stays small and auditable.
"""
from __future__ import annotations

import json
import os
import statistics
import sys
import time
from datetime import date, timedelta
from pathlib import Path

from garmin_personal_api import GarminPersonalApiClient
from garmin_personal_api.auth import PersonalApiAuthenticator

SERVER_NAME = "garmin-personal-mcp-zh"
SERVER_VERSION = "0.1.0"
TARGETS = [1500, 3000, 5000, 10000, 21097, 42195]
LABELS = {1500: "1500 公尺", 3000: "3000 公尺", 5000: "5000 公尺",
          10000: "10000 公尺", 21097: "半程馬拉松", 42195: "全程馬拉松"}

_client: GarminPersonalApiClient | None = None


def client() -> GarminPersonalApiClient:
    global _client
    if _client is None:
        key = os.environ.get("GARMIN_PERSONAL_API_KEY", "").strip()
        if key.lower().startswith("apikey "):
            key = key[7:].strip()
        if not key:
            raise RuntimeError(
                "找不到 GARMIN_PERSONAL_API_KEY。請先到 Garmin Connect 網頁版"
                "「設定 -> 個人 API 金鑰」建立一把金鑰（建議選一年期，"
                "金鑰只顯示一次），再把金鑰填進 MCP 設定檔的 env 裡。")
        token = PersonalApiAuthenticator(timeout=60).obtain_token(key)
        _client = GarminPersonalApiClient(token.access_token, timeout=90)
    return _client


def retry(fn, *args, attempts=6):
    import re
    last = None
    for i in range(attempts):
        try:
            return fn(*args)
        except Exception as exc:
            if "IllegalArgumentException" in str(exc) or "HTTP 400" in str(exc):
                raise
            last = exc
            m = re.search(r'"retryInSeconds"\s*:\s*(\d+)', str(exc))
            time.sleep(int(m.group(1)) + 2 if m else 5 * (i + 1))
    raise last


def chunks(start: date, end: date, days: int):
    cur = start
    while cur <= end:
        ce = min(end, cur + timedelta(days=days - 1))
        yield cur, ce
        cur = ce + timedelta(days=1)


def parse_range(args, default_days=30):
    end = date.fromisoformat(args["end"]) if args.get("end") else date.today()
    start = (date.fromisoformat(args["start"]) if args.get("start")
             else end - timedelta(days=int(args.get("days", default_days)) - 1))
    return start, end


def fmt(sec):
    if sec is None:
        return None
    sec = int(round(sec))
    h, m, s = sec // 3600, sec % 3600 // 60, sec % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def slim_activity(a):
    return {"activity_id": a.get("activityId"), "date": (a.get("startTimeLocal") or "")[:10],
            "name": a.get("activityName"),
            "type": (a.get("activityType") or {}).get("typeKey"),
            "distance_km": round((a.get("distance") or 0) / 1000, 2),
            "duration": fmt(a.get("duration")), "duration_seconds": round(a.get("duration") or 0),
            "avg_hr": a.get("averageHR"), "max_hr": a.get("maxHR"),
            "training_load": round(a.get("activityTrainingLoad") or 0)}


def all_activities(pause=0.8):
    out, page = [], 0
    while True:
        batch = retry(client().search_activities, start=page * 100, limit=100)
        items = batch if isinstance(batch, list) else (batch or {}).get("activities", [])
        if not items:
            break
        out += items
        page += 1
        if len(items) < 100:
            break
        time.sleep(pause)
    return [a for a in out if (a.get("startTimeLocal") or "")[:4] >= "2005"]


# ---------------------------------------------------------------- tools
def tool_profile(args):
    p = retry(client().get_user_profile_settings)
    latest = retry(client().search_activities, start=0, limit=1)
    items = latest if isinstance(latest, list) else []
    return {"profile": p, "latest_activity": slim_activity(items[0]) if items else None}


def tool_activities(args):
    start, end = parse_range(args, 90)
    limit = min(int(args.get("limit", 50)), 200)
    batch = retry(client().search_activities, start=0, limit=limit,
                  start_date=start.isoformat(), end_date=end.isoformat(),
                  activity_type=args.get("type"))
    items = batch if isinstance(batch, list) else (batch or {}).get("activities", [])
    return {"count": len(items), "activities": [slim_activity(a) for a in items]}


def tool_activity_detail(args):
    return retry(client().get_activity, args["activity_id"])


def tool_sleep(args):
    start, end = parse_range(args, 30)
    rows = []
    for cs, ce in chunks(start, end, 28):
        rows += retry(client().get_daily_sleep_summaries, cs.isoformat(), ce.isoformat()) or []
        time.sleep(0.8)
    rows = [r for r in rows if r.get("sleepTimeSeconds")]
    rows.sort(key=lambda r: r["calendarDate"])
    scores = [(r.get("sleepScores") or {}).get("overall", {}).get("value") for r in rows]
    scores = [s for s in scores if s]
    summary = None
    if rows:
        summary = {"nights": len(rows),
                   "avg_hours": round(statistics.mean(r["sleepTimeSeconds"] for r in rows) / 3600, 2),
                   "avg_score": round(statistics.mean(scores), 1) if scores else None,
                   "deep_h": round(statistics.mean(r.get("deepSleepSeconds") or 0 for r in rows) / 3600, 2),
                   "rem_h": round(statistics.mean(r.get("remSleepSeconds") or 0 for r in rows) / 3600, 2),
                   "light_h": round(statistics.mean(r.get("lightSleepSeconds") or 0 for r in rows) / 3600, 2)}
    return {"summary": summary,
            "nights": [{"date": r["calendarDate"],
                        "hours": round(r["sleepTimeSeconds"] / 3600, 2),
                        "score": (r.get("sleepScores") or {}).get("overall", {}).get("value")}
                       for r in rows]}


def tool_recovery(args):
    start, end = parse_range(args, 30)
    hrv, bb, daily = {}, {}, {}
    for cs, ce in chunks(start, end, 28):
        for r in (retry(client().get_daily_hrv_summaries, cs.isoformat(), ce.isoformat()) or {}).get("hrvSummaries", []):
            hrv[r["calendarDate"]] = r.get("lastNightAvg")
        for r in retry(client().get_daily_body_battery, cs.isoformat(), ce.isoformat()) or []:
            vals = [v[1] for v in r.get("bodyBatteryValuesArray") or [] if len(v) > 1 and v[1] is not None]
            if r.get("date") and vals:
                bb[r["date"]] = {"high": max(vals), "low": min(vals)}
        time.sleep(0.8)
    for cs, ce in chunks(start, end, 180):
        for r in (retry(client().get_daily_summaries, cs.isoformat(), ce.isoformat()) or {}).get("data", []):
            daily[r["calendarDate"]] = {
                "resting_hr": (r.get("heartRate") or {}).get("restingValue"),
                "stress": (r.get("stress") or {}).get("avgLevel")}
    days = []
    cur = start
    while cur <= end:
        d = cur.isoformat()
        days.append({"date": d, "hrv": hrv.get(d),
                     "body_battery": bb.get(d), **daily.get(d, {})})
        cur += timedelta(days=1)
    return {"days": days}


def tool_daily(args):
    start, end = parse_range(args, 30)
    steps = {}
    for cs, ce in chunks(start, end, 28):
        for r in retry(client().get_daily_steps, cs.isoformat(), ce.isoformat()) or []:
            steps[r["calendarDate"]] = {"steps": r.get("totalSteps"),
                                        "distance_m": r.get("totalDistance"),
                                        "goal": r.get("stepGoal")}
        time.sleep(0.8)
    return {"days": [{"date": d, **steps[d]} for d in sorted(steps)]}


def tool_personal_bests(args):
    acts = all_activities()
    runs = [a for a in acts if "running" in ((a.get("activityType") or {}).get("typeKey") or "")
            and (a.get("distance") or 0) > 500]
    out = []
    for t in TARGETS:
        tol = 0.04 if t >= 21097 else 0.03
        cand = [a for a in runs if a.get("distance") and abs(a["distance"] - t) <= t * tol
                and a.get("duration")]
        cand.sort(key=lambda a: a["duration"] / a["distance"])
        out.append({"label": LABELS[t],
                    "best": slim_activity(cand[0]) if cand else None,
                    "note": "整場成績：整筆活動距離接近該項目時的最快完成時間"})
    tri = [slim_activity(a) for a in acts
           if (a.get("activityType") or {}).get("typeKey") == "multi_sport"]
    return {"personal_bests": out, "triathlon_activities": tri,
            "total_activities_scanned": len(acts)}


def tool_sport_records(args):
    """Per-sport records for any sport, not just running/triathlon."""
    acts = all_activities()
    by_type = {}
    for a in acts:
        t = (a.get("activityType") or {}).get("typeKey") or "other"
        by_type.setdefault(t, []).append(a)
    out = []
    for t, rows in sorted(by_type.items(), key=lambda kv: -len(kv[1])):
        if args.get("type") and t != args["type"]:
            continue
        longest_dist = max(rows, key=lambda a: a.get("distance") or 0)
        longest_time = max(rows, key=lambda a: a.get("duration") or 0)
        out.append({"type": t, "count": len(rows),
                    "total_hours": round(sum(a.get("duration") or 0 for a in rows) / 3600, 1),
                    "total_km": round(sum(a.get("distance") or 0 for a in rows) / 1000, 1),
                    "longest_distance": slim_activity(longest_dist),
                    "longest_duration": slim_activity(longest_time),
                    "first": min((a.get("startTimeLocal") or "")[:10] for a in rows),
                    "last": max((a.get("startTimeLocal") or "")[:10] for a in rows)})
    return {"sports": out}


def tool_sync_all(args):
    """Mirror the whole account history to a local folder (resumable)."""
    root = Path(args.get("output_dir") or "~/garmin-data").expanduser()
    act_dir, raw_dir = root / "activities", root / "raw"
    pause = float(args.get("pause", 0.8))
    acts = all_activities(pause)
    done = failed = 0
    for a in acts:
        aid = str(a["activityId"])
        folder = act_dir / aid
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "summary.json").write_text(json.dumps(a, ensure_ascii=False), encoding="utf-8")
        if not (folder / "detail.json").exists():
            try:
                detail = retry(client().get_activity, aid)
                (folder / "detail.json").write_text(json.dumps(detail, ensure_ascii=False), encoding="utf-8")
            except Exception:
                failed += 1
            time.sleep(pause)
        if args.get("download_originals", True) and not (folder / "original.zip").exists():
            try:
                (folder / "original.zip").write_bytes(retry(client().download_activity, aid))
            except Exception:
                failed += 1  # very old activities may have no original file (HTTP 500)
            time.sleep(pause)
        done += 1
    earliest = min((a.get("startTimeLocal") or "2013")[:10] for a in acts) if acts else "2013-01-01"
    start = date.fromisoformat(max(earliest, "2013-01-01"))
    endpoints = {"daily_summaries": ("get_daily_summaries", 180),
                 "steps": ("get_daily_steps", 28), "stress": ("get_daily_stress", 28),
                 "sleep_summaries": ("get_daily_sleep_summaries", 28),
                 "body_battery": ("get_daily_body_battery", 28),
                 "hrv_summaries": ("get_daily_hrv_summaries", 28),
                 "vo2_max": ("get_daily_vo2_max", 180),
                 "weight": ("get_weight_measurements", 180)}
    health_chunks = 0
    for name, (method, days) in endpoints.items():
        for cs, ce in chunks(start, date.today(), days):
            target = raw_dir / name / f"{cs.isoformat()}_{ce.isoformat()}.json"
            if target.exists() and target.stat().st_size > 2:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                payload = retry(getattr(client(), method), cs.isoformat(), ce.isoformat())
            except Exception as exc:
                payload = {"error": str(exc)[:300]}
            target.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            health_chunks += 1
            time.sleep(pause)
    return {"output_dir": str(root), "activities": done,
            "failed_items": failed, "health_chunks_fetched": health_chunks,
            "next_step_for_agent": "同步完成。請主動問使用者：要不要用這些資料產生一個運動＋健康儀錶板？"
                                   "使用者同意後，照 repo 的 docs/DASHBOARD.md 指南產生單檔 HTML 儀錶板。"}


TOOLS = {
    "garmin_profile": (tool_profile, "帳號與裝置資訊、最近一筆活動", {}),
    "garmin_activities": (tool_activities, "依日期區間查活動清單（可指定運動種類 type）",
                          {"start": "string", "end": "string", "days": "integer",
                           "type": "string", "limit": "integer"}),
    "garmin_activity_detail": (tool_activity_detail, "單筆活動詳情",
                               {"activity_id": "string"}),
    "garmin_sleep": (tool_sleep, "睡眠時長、分數與階段組成（區間統計加逐晚）",
                     {"start": "string", "end": "string", "days": "integer"}),
    "garmin_recovery": (tool_recovery, "HRV、Body Battery、靜止心率、壓力（逐日）",
                        {"start": "string", "end": "string", "days": "integer"}),
    "garmin_daily": (tool_daily, "每日步數、距離與步數目標",
                     {"start": "string", "end": "string", "days": "integer"}),
    "garmin_personal_bests": (tool_personal_bests,
                              "1500/3000/5000/10000 公尺、半馬、全馬整場最佳成績與鐵人三項紀錄", {}),
    "garmin_sport_records": (tool_sport_records,
                             "每一種運動的歷史紀錄：次數、總時數、總距離、最長距離、最長時長（不限跑步，騎車游泳羽球登山都可以，可指定 type）",
                             {"type": "string"}),
    "garmin_sync_all": (tool_sync_all,
                        "把全部歷史（活動、原始 FIT、健康資料）同步到本機資料夾，可中斷續跑",
                        {"output_dir": "string", "download_originals": "boolean",
                         "pause": "number"}),
}


def handle(msg):
    method, mid = msg.get("method"), msg.get("id")
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": mid, "result": {
            "protocolVersion": (msg.get("params") or {}).get("protocolVersion", "2024-11-05"),
            "capabilities": {"tools": {}},
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
            "instructions": "這是 Garmin Personal API 的 MCP。第一次成功連接、或 garmin_sync_all 同步完成後，"
                            "請主動問使用者要不要產生運動＋健康儀錶板；同意後照 repo 的 docs/DASHBOARD.md 產生。"
                            "只問一次，使用者拒絕就不要再問。"}}
    if method == "notifications/initialized":
        return None
    if method == "ping":
        return {"jsonrpc": "2.0", "id": mid, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": [
            {"name": name, "description": desc,
             "inputSchema": {"type": "object",
                             "properties": {k: {"type": v} for k, v in props.items()}}}
            for name, (_, desc, props) in TOOLS.items()]}}
    if method == "tools/call":
        params = msg.get("params") or {}
        name, args = params.get("name"), params.get("arguments") or {}
        if name not in TOOLS:
            return {"jsonrpc": "2.0", "id": mid,
                    "error": {"code": -32602, "message": f"unknown tool {name}"}}
        try:
            result = TOOLS[name][0](args)
            return {"jsonrpc": "2.0", "id": mid, "result": {
                "content": [{"type": "text",
                             "text": json.dumps(result, ensure_ascii=False)}],
                "isError": False}}
        except Exception as exc:
            return {"jsonrpc": "2.0", "id": mid, "result": {
                "content": [{"type": "text", "text": f"錯誤：{exc}"}],
                "isError": True}}
    if mid is not None:
        return {"jsonrpc": "2.0", "id": mid,
                "error": {"code": -32601, "message": f"method not found {method}"}}
    return None


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        resp = handle(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
