# 如何擴充這個 MCP

這個 Server 故意寫得很小：一個檔案 `src/garmin_personal_mcp/server.py`，沒有用 MCP SDK，協定是自己實作的 JSON-RPC。想加新工具，照下面四步做，十分鐘就能完成。也可以把這份文件丟給你的 AI 助理，請它照著幫你加。

## 架構先看懂

- `client()`：讀環境變數 `GARMIN_PERSONAL_API_KEY`，跟 Garmin 換 bearer token，回傳官方 Python client。金鑰只在這裡出現，不要把金鑰寫進任何其他地方。
- `retry(fn, *args)`：所有 API 呼叫都包這一層。它處理 429 限流（照 Garmin 回的 `retryInSeconds` 等待）和 504 暫時錯誤；400 和 `IllegalArgumentException` 是永久錯誤，直接拋出不重試。
- `chunks(start, end, days)`：健康資料端點有單次查詢區間上限，實測可用值：每日摘要／VO2 Max／體重 180 天，其餘大多 28 天。超過會回 400 或 timeout，所以一定要分段抓。
- 每個工具是一個 `tool_xxx(args)` 函式，回傳可以 JSON 序列化的 dict，最後在 `TOOLS` 表格註冊一行。

## 加一個新工具：以「體重趨勢」為例

第一步，寫函式。日期區間用 `parse_range(args, 預設天數)` 解析，API 呼叫包 `retry`，分段用 `chunks`，每段之間 `time.sleep(0.8)` 避免燒限流額度：

```python
def tool_weight(args):
    start, end = parse_range(args, 365)
    rows = []
    for cs, ce in chunks(start, end, 180):
        data = retry(client().get_weight_measurements, cs.isoformat(), ce.isoformat()) or {}
        for r in data.get("dailyWeightSummaries", []):
            lw = r.get("latestWeight") or {}
            if lw.get("weight"):
                rows.append({"date": r.get("summaryDate"),
                             "kg": round(lw["weight"] / 1000, 1)})
        time.sleep(0.8)
    return {"measurements": sorted(rows, key=lambda r: r["date"])}
```

第二步，在 `TOOLS` 表格加一行，寫清楚工具名稱、中文說明、參數型別。說明是寫給 AI 看的，寫得越具體，AI 越知道什麼時候該呼叫：

```python
"garmin_weight": (tool_weight, "體重趨勢（逐次量測，公斤）",
                  {"start": "string", "end": "string", "days": "integer"}),
```

第三步，重新安裝並測試：

```bash
pip install .
printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' | garmin-personal-mcp
```

確認新工具出現在清單裡，再接上你的 AI 工具實際問一次。

第四步，想分享就開 Pull Request，附上你實測的結果（問了什麼、回了什麼），不要附上自己的金鑰或個人資料截圖。

## 官方 client 有哪些方法可用

`garmin-connect-personal-api-python` 的 client 還有很多這個 Server 沒包的方法，例如血氧 `get_daily_spo2`、體能年齡 `get_fitness_age`、飲水 `get_daily_hydration`、食物紀錄 `get_daily_food_logs`、心率區間 `get_heart_rate_zones`。照上面的模式包起來就是新工具。

## 三個不要踩的坑

1. **不要平行呼叫 API**：限流是 100 次請求，平行跑會互相燒額度。序列執行、間隔 0.8 秒是實測安全值。
2. **不要把金鑰或 token 寫進檔案、log 或 commit**：金鑰只從環境變數讀，token 只放記憶體。
3. **分段成績類計算要防 GPS 假數據**：如果你的工具要算最快分段，個別活動的 GPS 跳點會算出不可能的成績。作者實測的做法是：分段配速不得比同項目整場最佳配速快超過約 6%，超過就視為誤差剔除。

## 你的運動不是跑步或鐵人三項？

沒關係。`garmin_personal_bests` 是跑步取向的，但 `garmin_sport_records` 對每一種運動都算紀錄：次數、總時數、總距離、最長距離、最長時長，騎車、游泳、羽球、登山、划船都可以，Garmin 有記錄的運動種類都支援。

想再往下做你自己運動的專屬成績，模式一樣：先用 `all_activities()` 拿全部活動，依 `activityType.typeKey` 篩出你的運動，再定義你的「最佳」是什麼。幾個例子：

- 騎車：最長距離、最大爬升（`elevationGain` 欄位）、100 公里最快整場
- 游泳：單次最長距離、1500 公尺最快整場、每週總距離
- 羽球／球類：單次最長時長、每月場次與總時數、最高心率
- 登山健行：最長距離、最大爬升、最高海拔（詳情裡的 `maxElevation`）

活動摘要裡還有很多欄位可用：`averageHR`、`maxHR`、`calories`、`steps`、`activityTrainingLoad`、`hrTimeInZone_1` 到 `_5`。先印一筆你自己運動的摘要出來看有哪些欄位，再決定要算什麼，這是最快的擴充方式。
