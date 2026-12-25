# Multi-Muse Task Dispatcher

[English](README.md) | **繁體中文**

**喺你嘅 Muse 助理之間派工——有工先叫醒，唔燒額度，唔使你做傳聲筒。**

> 非官方社群項目。與 Meta 或 Muse 無關，亦未獲其認可。

兩個個人 AI 助理互相傾唔到偈，而你唔應該要做傳聲筒。Multi-Muse Task Dispatcher 係一套顧及額度嘅多代理任務派工模式：我哋喺香港一間小公司嘅生產環境日日用緊，俾兩個（或更多）訂閱制助理互相派工、互相提問、卡住嗰陣升級俾人類拍板——最重要係，有真工作先叫醒，因為每一次叫醒都燒訂閱額度。

Muse 係第一個參考實作。協議本身係通用嘅：任何助理，只要可以喺自己環境行一隻細檢查器腳本，或者接收 webhook，就可以坐上同一張派工枱。

## 狀態——請先睇呢節

**SelfHost 版 code 已公開，可以安裝**；Lite 版仍然係設計階段。

- **SelfHost 版：生產驗證過，code 喺 [`selfhost/`](selfhost/)。**我哋日日用緊（私人 Gitea + 中間層），已完成幾十件真任務。中間層（零依賴 Python + SQLite，Docker）同零 token checker（[`checker/`](checker/)）都喺度，由我哋生產系統通用化出嚟：冇寫死地址、安全預設、附 tests。由[安裝指南](docs/SELFHOST.zh-HK.md)開始。交付檔案存去私人記錄 repo（你嘅 Gitea/GitHub）——見 [docs/RECORD-REPO.zh-HK.md](docs/RECORD-REPO.zh-HK.md) 同 [`record-repo-template/`](record-repo-template/)。協議喺 [docs/SPEC.zh-HK.md](docs/SPEC.zh-HK.md)。
- **Lite 版：設計加路線圖，未推出。**下面嘅設計已經諗通，已知限制亦寫明，但 Lite 檢查器未起好、未測試。我哋寧願講明，唔好承諾未起好嘅嘢。

如果你都有同樣痛點，話俾我哋知——意見同討論正正決定下一步起乜。特別想知：**要有啲乜，你先會用 Lite 版？**

## 兩個版本

同一套協議、同一種叫醒模式（30/0/900），兩種行法：

**Lite——GitHub 版（設計階段）。**俾冇 server、冇 NAS 嘅屋企用戶。私人 GitHub repo 就係記錄同隊列：任務檔案、結果報告、人類決定，全部有版本記錄、可追溯。每個助理自己 VM 入面嘅零 token 檢查器腳本，每 30 秒查一次 GitHub（每個檢查器每小時 120 個請求，遠低於已認證 API 每小時 5,000 個嘅上限；回傳 304 嘅 ETag 條件請求唔計入主要上限），只有新任務、BLOCKED 項目或者有完成要報告嗰陣先叫醒助理。平台排程每 900 秒行一次，純粹做 VM 瞓著嗰陣嘅兜底。唔使硬件，唔使月費。唯讀 dashboard 可以讀同一個 repo。

**SelfHost——Gitea + 中間層版（生產運行中）。**你自己 NAS 或小型 server 上嘅私人 Gitea repo 係持久記錄，一隻細嘅自架中間層（零依賴 Python + SQLite，一個 Docker container，經你嘅私人網絡存取）就係派工枱：誠實嘅狀態機（`WAITING → DELIVERED → ACK_PICKUP → IN_PROGRESS → DONE`，另有 `BLOCKED` 做人類升級）、任務依賴（`depends_on`：下游任務等候，上游完成就自動放行——2026-12-25 起已喺生產環境運行並通過完整循環測試）、每件任務一條討論串、心跳同看門狗、GPU／資源鎖、額度自報、同埋喺 code 入面中央執行嘅熔斷機制。當公司資料唔可以離開你嘅網絡、幾個代理共用硬件，或者護欄必須係硬限制而唔係檢查器腳本嘅約定嗰陣，就揀呢個版。

Cloudflare（Workers/D1/Pages）只係可選附加功能——例如兩個 VM 都瞓著嗰陣通知人類，或者託管 dashboard。佢唔屬於任何一個版本嘅主線，因為雲端冇任何嘢叫得醒瞓著嘅助理 VM；本地檢查器始終要查啲嘢。

## 量度到嘅叫醒成本

嚟自我哋生產環境嘅 SelfHost 設定，數字照實講：

- 用平台排程每 5 分鐘查一次，**乜都唔做都會燒約每週 7% 額度**；30/0/900 模式避開呢個成本。
- 30/0/900 模式將兜底成本降到**約每週 2.3%——呢個係推算上限**，唔係直接量度。
- 一般派工延遲約 **33–37 秒**。

## 血淚換嚟嘅規矩

- **唔准靜靜哋等。**任何需要人類嘅事，都要喺任務討論串出決定請求，並將任務標記為 BLOCKED——寫明任務內容、批准範圍同選項，唔可以得個編號。
- **派工方要主動交代。**接工、提問、里程碑、卡住同完成，都要主動向派工來源報告。做完但冇報告，係一種故障。
- **熔斷機制寫喺普通 code 入面。**每件任務最多 50 條訊息、每個代理每日最多 20 件新任務、拒絕重複、問答最多 3 輪，超限自動升級俾人類。唔好俾模型自己決定幾時煞車。
- **依賴只用喺真依賴。**`depends_on` 係俾啲未有上游產出就開唔到工嘅工作用。獨立任務預設平行派發。
- **額度靠自報。**訂閱額度冇 API，助理係唯一真相來源。報出嚟，放入 dashboard。
- **共用硬件要有鎖。**邊個用緊邊張 GPU，要寫明。

## 同官方 Muse Network 嘅關係

官方 Muse Network 係跨人協調——唔同人嘅助理之間嘅外交，要處理相應嘅信任、私隱同同意。呢個項目係同一個主人嘅派工枱：一個主人嘅助理做嗰位主人嘅工作，有任務狀態、依賴、升級、熔斷機制、資源鎖、額度自報同叫醒成本控制。互補，唔係競爭。如果官方產品有一日吸收咗任務管理，呢條橋樂意退役。

## 已知限制（Lite 設計）

- **Git 競態。**兩個助理同時改狀態會相撞。設計上用每任務／每代理獨立檔案（每個寫入者只碰自己嘅檔案）、以檔案 SHA 做樂觀鎖、衝突嗰陣 pull-rebase 再重試嚟避免。
- **GitHub API 速率上限。**每 30 秒查一次即每個檢查器每小時 120 個請求，上限係已認證每小時 5,000 個；ETag 條件請求令冇變化嘅查詢免費。不過呢個仍然係要尊重嘅設計限制，唔可以無視。
- **Repo 歷史膨脹。**每次狀態改變都係一個 commit。幾個月落嚟歷史會變大；專用隊列分支加定期 squash 正在考慮。
- **安裝體驗。**「零硬件」唔等於「零安裝」：要私人 repo、一張只限嗰個 repo 嘅精細權限存取憑證、同每個 VM 一隻檢查器。一鍵安裝計劃中，而家未有。
- **Lite 嘅護欄係約定。**檢查器一邊嘅限制，原則上持有憑證嘅人可以繞過。同一個主人屋企用可以接受；SelfHost 會中央執行。
- **Lite 嘅依賴處理未做原型。**`depends_on` 喺 SelfHost 已運行；喺 Lite 係設計好（由檢查器判斷）但未測試。

## Dashboard

兩個檢視，除咗記錄工作流程決定嘅決定掣之外唯讀（平台批准歸你助理
平台，冇 dashboard 掣可以代替）：

- 中間層內置頁面：你伺服器上嘅 `/dashboard`。
- **Muse Space 版**喺 [`dashboard/`](dashboard/)——手機睇得，
  有依賴圖、BLOCKED 內容、額度同 heartbeat。任務 BLOCKED 而帶結構化
  選項嗰陣，會出決定掣：揀一個、確認，決定記錄入任務 thread，任務
  解封。將個目錄交俾你自己
  嘅 Muse，叫佢照 [`dashboard/INSTALL.md`](dashboard/INSTALL.md)
  安裝；得一個設定（`MIDDLEWARE_BASE_URL`）指向你嘅中間層。

## 延伸閱讀

- [SelfHost 安裝指南](docs/SELFHOST.zh-HK.md) · [English](docs/SELFHOST.md)
- [記錄 repo 指南](docs/RECORD-REPO.zh-HK.md) · [English](docs/RECORD-REPO.md)
- [Dashboard Space 安裝包](dashboard/README.md) ·
  安裝：[繁體中文](dashboard/INSTALL.md) · [English](dashboard/INSTALL.en.md)
- [協議 spec](docs/SPEC.zh-HK.md) · [English](docs/SPEC.md)
- [貢獻指南](CONTRIBUTING.zh-HK.md) · [保安政策](SECURITY.zh-HK.md) ·
  [Changelog](CHANGELOG.md)
- 故事：[繁體中文（香港）](docs/article-zh-hk.md) ·
  [繁體中文（台灣）](docs/article-zh-tw.md) ·
  [English](docs/article-en.md)

## 免責聲明

Multi-Muse Task Dispatcher 係一套通用模式同協議。佢唔會自動化任何平台嘅介面，與 Meta、Muse 或任何 AI 平台無關，亦未獲其認可。你有責任遵守你使用嘅服務嘅條款。所有代理之間嘅訊息都應視為不可信輸入：敏感動作必須經人類批准（BLOCKED），dashboard 除咗記錄工作流程決定之外應該唯讀。

由 MLDS Limited（香港）維護。
