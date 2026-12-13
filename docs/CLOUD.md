# 雲端版（手機、網頁 AI 也能連）

本機版要電腦開著。雲端版把查詢功能架在免費的 Cloudflare Workers，
變成一個網址，手機版和網頁版 AI 都能連。

取捨先講清楚：
- 雲端版只查最近資料（某一天健康摘要、最近 20 筆運動）。
  全部歷史同步、個人最佳、運動紀錄、儀錶板只有本機版有。
- 金鑰存在 Cloudflare 的環境變數裡，不在本機。多一層信任，請自己評估。
- 網址用你自己設的 MCP_ACCESS_TOKEN 保護，不要外流。

## 部署步驟
1. 註冊免費 Cloudflare 帳號。
2. 在 cloud/ 資料夾執行 `npx wrangler deploy`（或用 Cloudflare 後台上傳 worker.js）。
3. 設定兩個環境密碼（Secrets）：
   - GARMIN_PERSONAL_API_KEY：你的 Garmin Personal API 金鑰
   - MCP_ACCESS_TOKEN：自己設一組長密碼
4. 部署完成拿到網址，例如 https://garmin-personal-mcp-cloud.<你的帳號>.workers.dev
5. 在 AI 的遠端 MCP 連接器填入 `<網址>/mcp`，並帶上
   Authorization: Bearer <MCP_ACCESS_TOKEN>。
6. 也可以直接用瀏覽器或捷徑查：`<網址>/health?token=<MCP_ACCESS_TOKEN>`
