# Garmin Personal MCP（繁體中文）

讓你的 AI 助理直接讀你自己的 Garmin Connect 資料：活動、睡眠、HRV、Body Battery、步數、個人最佳成績，還能把全部歷史同步到本機。

用的是 Garmin 2026 年 10 月開放的官方 **Personal API**，個人就能申請，不用企業資格。這個 MCP Server 只是把官方 API 包成 AI 工具能呼叫的格式；**金鑰是你自己的、資料只存在你自己的電腦、API 是唯讀的**，不會修改 Garmin 上的任何資料。

## 第一步：建立你自己的金鑰

1. 用電腦瀏覽器登入 [Garmin Connect 網頁版](https://connect.garmin.com)
2. 進「設定 -> 個人 API 金鑰」（Personal API Key）
3. 接受條款，有效期選**一年**（也可以選 30／90／180 天）
4. 按建立，**馬上複製存好**，金鑰只顯示一次，關掉就看不到了

金鑰只能本人使用，不要分享給別人，也不要 commit 進 git。

## 第二步：安裝

需要 Python 3.10 以上。

最簡單的方式：把這個 repo 的 GitHub 連結丟給你的 AI 助理（Claude Code、Codex、Cursor 等），請它照 README 安裝並設定，它會自己完成。只有建立金鑰那一步要你本人操作，因為那需要登入你自己的 Garmin 帳號。

手動安裝：

```bash
pip install git+https://github.com/Harry5450/garmin-personal-mcp-zh.git
```

或從原始碼安裝：

```bash
git clone https://github.com/Harry5450/garmin-personal-mcp-zh.git
cd garmin-personal-mcp-zh
pip install .
```

## 第三步：接上你的 AI 工具

把下面這段加進 MCP 設定檔，金鑰換成你自己的。

Claude Desktop（`claude_desktop_config.json`）、Cursor（`.cursor/mcp.json`）通用格式：

```json
{
  "mcpServers": {
    "garmin": {
      "command": "garmin-personal-mcp",
      "env": {
        "GARMIN_PERSONAL_API_KEY": "貼上你的金鑰"
      }
    }
  }
}
```

Claude Code：

```bash
claude mcp add garmin -e GARMIN_PERSONAL_API_KEY=貼上你的金鑰 -- garmin-personal-mcp
```

設定好之後重啟 AI 工具，就可以直接問：

- 「我這個月睡眠跟上個月比怎麼樣？」
- 「我半馬和全馬的歷史最佳成績是多少？」
- 「最近 30 天我的運動種類比例和時間？」
- 「把我 Garmin 全部歷史資料同步到本機」

## 工具清單

| 工具 | 用途 |
|---|---|
| `garmin_profile` | 帳號與裝置資訊、最近一筆活動 |
| `garmin_activities` | 依日期區間查活動清單，可指定運動種類 |
| `garmin_activity_detail` | 單筆活動詳情 |
| `garmin_sleep` | 睡眠時長、分數、深睡／REM／淺睡組成 |
| `garmin_recovery` | HRV、Body Battery、靜止心率、壓力 |
| `garmin_daily` | 每日步數、距離與目標 |
| `garmin_personal_bests` | 1500／3000／5000／10000 公尺、半馬、全馬最佳成績與鐵人三項紀錄 |
| `garmin_sport_records` | 每一種運動的歷史紀錄：次數、總時數、最長距離與時長（騎車、游泳、羽球、登山都可以） |
| `garmin_sync_all` | 全部歷史同步到本機（活動、原始 FIT、健康資料），可中斷續跑 |

## 能抓到多久以前？

Personal API 沒有年份上限，活動可以一路抓到帳號裡的第一筆，原始 FIT 檔也能下載。作者實測帳號從 2009 年起共 1371 筆活動全部抓回，睡眠 1766 晚。能不能抓到十年前，取決於你的帳號從什麼時候開始記錄。

## 常見問題

**金鑰填了卻回 400 Authentication missing？**
Garmin 要求 Authorization header 是 `ApiKey <金鑰>` 格式。這個 Server 會自動處理，你只要填金鑰本身；如果你填的時候連 `ApiKey ` 一起貼，Server 也會自動去掉前綴。

**回 429 Too Many Requests？**
Personal API 有請求次數上限（實測 100 次）。Server 內建等待重試；同步全部歷史時請不要同時跑兩個同步程式，會互相燒額度。

**舊活動原始檔下載失敗（HTTP 500）？**
2013 年前後的活動有些沒有原始檔，Garmin 會回 500 `IllegalArgumentException`。摘要和詳情都還在，只是缺原始 FIT，Server 會跳過並繼續。

**金鑰到期了怎麼辦？**
回到 Garmin Connect 重新建立一把，換掉設定檔裡的金鑰即可。建議選一年期，一年換一次。

**資料會上傳到哪裡嗎？**
不會。Server 只跟 Garmin 的 API 溝通，同步下來的資料存在你指定的本機資料夾（預設 `~/garmin-data`）。

## 儀錶板

裝好之後，你的 AI 助理會主動問你要不要產生運動＋健康儀錶板（最佳成績、近況運動量、睡眠與恢復趨勢）。同意後它會照 [儀錶板指南](docs/DASHBOARD.md) 用你自己的資料產生，缺資料的區塊會顯示「尚無資料」，不會補假數字。

## 想自己加功能？

看 [擴充指南](docs/EXTENDING.md)：架構說明、加新工具的四個步驟、官方 client 還有哪些方法可用、不要踩的坑。也可以把那份文件丟給你的 AI 助理，請它照著幫你加。

## 授權

MIT。Garmin、Garmin Connect 為 Garmin Ltd. 的商標；本專案與 Garmin 無隸屬關係，使用 Personal API 須遵守 Garmin 的條款。

## 雲端版（手機、網頁 AI 也能連）
不想開電腦、想用手機版或網頁版 AI 查最近資料，可以部署 `cloud/` 的
Cloudflare Workers 版，步驟與取捨見 [docs/CLOUD.md](docs/CLOUD.md)。
全部歷史、個人最佳與儀錶板仍是本機版才有。
