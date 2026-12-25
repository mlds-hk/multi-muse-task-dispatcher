# Dashboard 安裝指南 — 俾你嘅 Muse 執行

**繁體中文** | [English](INSTALL.en.md)

呢份係 Multi-Muse Task Dispatcher 嘅 **Muse Space 版 Dashboard**
完整 source：除決定掣外唯讀、無批准掣、手機睇得、任務依賴圖、
BLOCKED 內容同決定掣、
quota 自報、heartbeat、GPU lock。數據全部即時讀你自己嘅中間層
（repo 入面 `selfhost/` 嗰個），唔鏡像入 Space 資料庫。

**安裝方式：將呢個 `dashboard/` 目錄交俾你自己嘅 Muse，叫佢照下面
步驟起一個新 Space（或者更新你現有嘅 Dashboard Space）。唔好重寫、
唔好由零設計版面——直接用呢份 source，功能同版面照跟。**

標示：**[人手]** = 要 owner 本人做或者確認；其餘步驟 Muse 自己做。

## 包入面有乜

- `client/src/` 全部（App、Widget、api、dependencyGraph、lang、
  spaceTarget、theme.css、widget-kit/）
- `server/src/` 全部（actions.ts、schema.ts）
- `space.json`、`package.json`、`bunfig.toml`、`tsconfig.base.json`、
  `client/index.html`、`client/build.mjs`、`client/tsconfig.json`、
  `server/tsconfig.json`
- `README.md`、`INSTALL.md`（即係呢份）

冇包：`app.db`、`node_modules`、`dist`、icon、任何 token/secret。
呢個 Dashboard 冇自己嘅資料表（`server/src/schema.ts` 係空嘅）。

## 安裝前準備

1. **[人手]** 你已經起好中間層（見 repo `docs/SELFHOST.zh-HK.md`），
   知道佢喺私有網絡（例如 Tailscale）入面嘅地址同 port（預設 8790）。
2. **[人手]** 確認中間層嘅 source-IP allowlist 包含你 Muse VM 嘅
   私有網絡 IP——Dashboard 嘅 server action 係由嗰度 fetch 過去，
   中間層靠來源 IP 分辨助理 A/B，唔用 token。唔喺 allowlist 就會
   連唔到或者食 403。
3. **[人手]** 確認網絡可達：喺你 Muse 嘅環境試
   `curl http://<你中間層地址>:8790/api/status` 有回應先繼續。

## 安裝步驟（Muse 執行）

1. 經 artifact builder 起新 Space（或者 edit 你現有嘅 Dashboard
   Space；唔好喺 builder 以外手改 build 產物），指示 builder：
   **將 `dashboard/` 嘅檔案原封不動套入 Space，保持目錄結構，
   功能同版面照跟，唔好重新設計、唔好加減功能。**
2. `client/src/` 同 `server/src/` 全部套用；上面列嘅設定檔一併套用。
3. 身份欄位用你自己嘅，唔好照抄範例值：
   - `space.json` 嘅 `slug` 用你個 Space 嘅 slug；`name`、
     `targets`（mobile/desktop/widget）、`widgets`
     （default，refreshMinutes 15）照包入面嘅；
     `platformVersion` 如果你嗰邊已經高過包入面嘅，保留較高嗰個，
     唔好降級。
   - `package.json` 嘅 `name` 用你自己嗰個；dependencies 係
     template 標準套裝（React、TanStack Query、Drizzle、Recharts、
     Zod、Tailwind），**唔使加任何新 package**。
4. **[人手確認地址]** 改 `server/src/actions.ts` 頂部嘅設定常數：
   `MIDDLEWARE_BASE_URL` 由 `"http://YOUR-SERVER-IP:8790"` 改成
   你自己中間層嘅真地址。呢個係成個包唯一要改嘅地址。
5. 如果係更新現有 Space：唔好掂 `app.db`、`drizzle/` 同 icon——
   冇 schema 變更，唔使 migration。
6. Build + audit，行下面驗證清單，全部過先算完成。

## 後端連接要點

- 前端唔可以直接 fetch 私有 IP（mixed content + CORS + 私有網絡
  限制），所以 `server/src/actions.ts` 嘅 server action 經 egress
  tunnel proxy（`hatch-egress-proxy:3130`）代 fetch，呢個寫法已經
  喺包入面，照用。
- 只讀 endpoints：`/api/status`、`/api/pending`、
  `/api/tasks?owner=A|B&status=...`、`/api/tasks/<id>`。
  Action 三個：`getDashboard`、`getTask` 只讀；`submitDecision` 係
  唯一寫入，記錄 owner 對 BLOCKED 任務嘅工作流程決定（POST
  `/api/tasks/<id>/decision`）。
- 任務形狀（code 已防禦式解析，舊欄位缺失都唔會爆）：
  - 狀態 `WAITING`：等依賴完成先放行，counts 包埋。
  - 每件任務有 `depends_on: string[]` 同
    `waiting_on: {id, title, status}[]`；依賴圖按依賴深度分層
    （上游喺上、箭嘴向下、同一行可平行），冇依賴關係嗰陣成個
    section 隱藏。
- 連唔到中間層就明確顯示錯誤，唔用假數據、唔扮即時——呢個行為
  唔好改。
- **永遠唔好加批准按鈕。**平台批准歸你助理平台，冇 dashboard 掣
  可以代替。決定掣只記錄工作流程決定：`decision_options` 非空先出
  掣、㩒完要確認面板、成功 refresh 顯示已記錄、失敗顯示原因；界線
  細字唔好刪。

## 驗證清單（完成前逐項確認）

- [ ] 手機闊度同桌面闊度都唔溢出、冇橫向捲動、內容冇俾裁走
- [ ] WAITING 任務正確歸入「等候中」分組，統計包埋 WAITING
- [ ] WAITING 卡片寫明「等緊：上游標題」
- [ ] 有依賴關係時依賴圖 section 出現；冇嗰陣 section 隱藏
- [ ] 中／英切換正常（頁頂切換，Widget 跟同一選擇）
- [ ] 除決定掣外唯讀：冇批准掣；BLOCKED 帶 `decision_options` 先出
      決定掣，確認後記錄決定、解封、顯示已記錄；失敗顯示原因
- [ ] Widget 正常（一句答有冇 job 做緊，BLOCKED 優先警示）
- [ ] 30 秒自動更新 + 手動重新整理正常；連唔到時顯示錯誤而唔係假數據
- [ ] `MIDDLEWARE_BASE_URL` 已改成你自己中間層地址，唔係範例值
