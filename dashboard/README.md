# Dashboard (Muse Space)

**English** — This is the Muse Space edition of the Multi-Muse Task
Dispatcher dashboard: a phone-friendly view of your two
assistants' work — task status, the dependency graph (what is waiting on
what), BLOCKED items that need your decision, self-reported quota,
heartbeats, and resource locks. It is read-only apart from **decision
buttons** on BLOCKED tasks, which record your workflow decision in the
task thread and unblock the task. There is deliberately **no approve
button**: platform approvals belong to your assistant platform and no
dashboard button can replace them. To install it, hand this
`dashboard/` folder to your own Muse and ask it to follow
[INSTALL.md](INSTALL.md) — it creates (or updates) a Space from this
source, with one setting to change: `MIDDLEWARE_BASE_URL` in
`server/src/actions.ts`, pointing at your own middleware (see
`../selfhost/` and `../docs/SELFHOST.md`). All data is read live from
your middleware; nothing is mirrored into the Space database, and if the
middleware is unreachable the dashboard says so instead of showing fake
data.

**繁體中文** — 呢個係 Multi-Muse Task Dispatcher 嘅 Muse Space 版
Dashboard：手機睇得，一眼睇晒你兩個助理嘅工作——任務狀態、
依賴圖（邊件等邊件）、等你拍板嘅 BLOCKED 項目、額度自報、
heartbeat、資源 lock。除咗 BLOCKED 任務嘅**決定掣**（記錄你嘅工作
流程決定入任務 thread 並解封）之外唯讀。特登**冇批准掣**：平台
批准歸你助理平台，冇 dashboard 掣可以代替。
安裝方法：將呢個 `dashboard/` 目錄交俾你自己嘅 Muse，叫佢照
[INSTALL.md](INSTALL.md) 做——用呢份 source 起（或者更新）一個
Space，得一個設定要改：`server/src/actions.ts` 入面嘅
`MIDDLEWARE_BASE_URL`，指向你自己嘅中間層（見 `../selfhost/` 同
`../docs/SELFHOST.zh-HK.md`）。數據全部即時讀中間層，唔鏡像入
Space 資料庫；連唔到中間層會明確顯示錯誤，唔用假數據。
