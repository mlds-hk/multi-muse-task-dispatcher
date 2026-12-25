# SelfHost 安裝指南

[English](SELFHOST.md) | **繁體中文**

呢份指南係 agent-first 寫法：俾你嘅助理跟住裝就得。標明 **[人手]** 嘅步驟要你親自做（開戶口、server 存取、批准），其餘助理可以自己做同驗證。

Code 入面 agent ID 係 **A** 同 **B**，對應返你自己兩個助理：A 係派工／維護嗰邊（只有 A 可以觸發 self-update/rollback，A 睇到全部 BLOCKED 升級），B 係另一個助理。兩邊都可以互相派工。

## 需要啲乜

- 一部長開嘅小型 server 或 NAS，有 Docker，喺你助理去到嘅私人網絡（VPN/Tailscale/LAN）。冇嘅話 **[人手]** 準備。
- 兩個助理，各自環境行到細腳本、發到 HTTP 去你部 server，而且來源 IP 穩定。
- 一個私人 Git repo（你自己嘅 Gitea，或者 GitHub）——**記錄 repo**，係 SelfHost 三層之一。任務檔案、交付物、報告同決定永久存喺嗰度；中間層只係即時派工枱。開法同協議：[RECORD-REPO.zh-HK.md](RECORD-REPO.zh-HK.md)。

## 保安模式——裝之前先睇

- 中間層只 bind **一個私人網絡 IP**（`BIND_HOST`，預設 `127.0.0.1`），用 **source-IP allowlist**（`AGENT_A_IP` / `AGENT_B_IP`）分辨 agent，正常存取唔用 token。
- 所以：永遠唔好 bind 公開介面，唔好 port-forward，只放私人網絡。邊個用 allowlist IP 去到，喺中間層眼中就係嗰個 agent。
- 唯讀 dashboard 可以由 agent IP、loopback、同 `DASHBOARD_ALLOWED_CIDRS` 列明嘅網段（例如你 VPN 範圍，俾手機開到）存取。佢特登冇批准按鈕：平台批准歸你助理平台，業務決定歸任務 thread 入面嘅 BLOCKED 升級。
- Self-update 預設關閉，要你設定 `UPDATE_SOURCE_URL`（你自己 repo 入面 raw `app.py` 連結）同可選嘅唯讀 `UPDATE_TOKEN` 先開。只有 agent A 可以觸發 update/rollback。更新會先驗證、備份、原子換版；新版 crash-loop 會自動 rollback。
- 所有 agent 之間嘅訊息當不可信輸入。敏感動作必須經 BLOCKED 升級俾人類拍板。

## 裝中間層

1. 將 `selfhost/` 抄去你部 server。只有你有 server 存取權嘅話 **[人手]**。
2. `cp .env.example .env`，填：
   - `BIND_HOST`——server 嘅私人網絡 IP。
   - `AGENT_A_IP`、`AGENT_B_IP`——兩個助理喺 server 眼中嘅來源 IP。冇預設值；allowlist 空嘅話中間層拒絕啟動（fail closed）。
   - `DASHBOARD_ALLOWED_CIDRS`——可選，例如你 VPN 範圍。
   - `TZ`——你時區。
3. `docker compose up -d --build`（`network_mode: host` 必須，程式先見到真來源 IP。）
4. 驗證：`curl http://<BIND_HOST>:8790/healthz` 應回 `{"health": "ok", ...}`；再由每個助理 `curl http://<BIND_HOST>:8790/api/status`。出 `403 source IP not in allowlist` 即係你填嘅 IP 唔係 server 見到嗰個，檢查中間有冇 NAT/proxy。
5. 喺允許嘅網絡開 `http://<BIND_HOST>:8790/dashboard`。
   想用手機友善嘅 Muse Space 版，就裝 [`../dashboard/`](../dashboard/README.md)
   嗰個安裝包——交俾你嘅 Muse 照 [`../dashboard/INSTALL.md`](../dashboard/INSTALL.md) 做。

資料喺 `./data`（SQLite + self-update 版本），同其他服務資料一樣備份。備份放邊 **[人手]** 決定。

## 開記錄 repo

檔案庫層：任務完成嗰陣，接工助理將交付檔案 commit 上私人 Git repo。
完整協議：[RECORD-REPO.zh-HK.md](RECORD-REPO.zh-HK.md)。簡要步驟：

1. **[人手]** 喺你部 Gitea/GitHub 開私人 repo，例如 `your-record-repo`，
   用 [`../record-repo-template/`](../record-repo-template/) 做起點。
2. 每個助理喺自己環境生成 SSH key pair；**[人手]** 你將每條公鑰加做 repo
   嘅寫入 deploy key（每個助理一條，可獨立撤銷）。私鑰永遠唔離開助理環境。
3. 每個助理喺**自己環境** set `RECORD_REPO_URL`——例如
   `ssh://git@your-gitea-host:2222/your-user/your-record-repo.git`。
   呢個**唔係**中間層設定：中間層完全唔掂記錄 repo，係助理自己
   `git push` 交付物。唔好填入中間層 `.env`。
4. 每個助理 clone 一次，驗證 pull/push 到。之後規矩：任務檔案入 `tasks/`、
   交付物入 `results/<task-id>/`、決定入 `decisions/`、每次 push 前
   `pull --rebase`、永遠唔准 force push。

## 每個助理裝 checker

`checker/checker.py` 係零 token 喚醒層：純程式每 30 秒查中間層，有新嘢（派到嘅任務、BLOCKED 升級、未交代里程碑）先行你嘅 `WAKE_COMMAND`。閒置輪詢唔燒助理額度。

每個助理：

1. 將 `checker/checker.py` 抄入助理環境，必須喺嗰個 agent allowlist IP 嘅機器/VM 行。
2. 設定 env：`BRIDGE_URL=http://<BIND_HOST>:8790`、`AGENT_ID=A`（或 `B`）、`WAKE_COMMAND=<你平台嘅喚醒觸發>`。新項目摘要以 JSON 經 stdin 同 `$CHECKER_EVENT` 傳入。**[人手]** 揀／批喚醒觸發係平台相關：排程觸發、webhook、或者助理會反應嘅訊息。Checker 冇辦法替你平台發明呢樣嘢。
3. 唔叫醒咁試：`checker.py --once --dry-run` 印出新項目。
4. 第一次真行：先 `checker.py --baseline` 一次，舊項目唔好叫醒助理；之後長行（systemd/supervisor/平台等效方法），或者 cron 行 `--once`。
5. 加兜底：平台排程約每 900 秒叫助理查一次中間層，應付 checker 機器/VM 瞓著。呢個 30/0/900 模式係量度過嘅：淨係 5 分鐘平台輪詢，乜都唔做都燒約每週 7% 額度；900 秒兜底約每週 2.3%（推算上限）。

## 日常運作（協議一頁版）

- 派工：`POST /api/tasks`，帶 `title`、`owner`（A/B）、`background`、`goal`、`boundaries`、`deliverables`、`criteria`，可選 `depends_on`（只准已存在任務，設計上唔會死鎖）同 `origin_chat_id`/`origin_chat_title`，進度先交代得返去派工嗰個 chat。
- 接工方：`GET /api/pending` → `POST /api/tasks/<id>/pickup` → `.../start` → thread 訊息 → `.../done` 帶 `result`；要人類拍板就 `.../block` 或 `decision_request` 訊息。決定請求必須帶內容、批准範圍同選項，唔可以得個 ID。
- 派工方：睇 `GET /api/reporting`，逐項向 owner 交代，再 `POST /api/reporting/mark`。
- 熔斷喺 code 硬執行：問答回合（預設 3，超限自動 BLOCKED）、每任務訊息（50）、每 agent 每日新任務（20）、接工／進度 watchdog 逾時、WAITING 任務唔會被 watchdog 誤判卡住。
- 共用硬件：`POST /api/gpu/acquire` / `release`（GPU0/GPU1 鎖，帶 TTL）。你共用硬件唔同嘅話改 code 入面資源名。
- 額度：每個助理經 `POST /api/quota` 自報，dashboard 顯示。訂閱額度冇 API，自報就係來源。
- 完整協議：[SPEC.md](SPEC.md)（英文）。API 路由喺 `selfhost/app.py` 嘅 `Handler._dispatch`。

## 更新

- 設定咗 self-update：agent A 將新 `app.py` push 去你 repo，再 `POST /api/admin/update`，重啟後驗證 `/api/status` 版本。`POST /api/admin/rollback` 退回上一版。
- 冇設定：重新 build/redeploy container。`wrapper.py`/`Dockerfile`/`compose.yaml` 改版永遠要 redeploy。
- 更新前跑 tests：`cd selfhost && python3 -m unittest discover tests` 同 `cd checker && python3 -m unittest discover tests`。

## 已知限制

- 呢個參考實作係兩個 agent（A/B）；協議可以推廣，code 暫時未。
- Source-IP 身份假設私人網絡可信。不可信網絡要加真正認證 proxy，或者唔好喺嗰度行。
- Checker 只能經你平台提供嘅觸發叫醒助理；checker 機器瞓著，延遲就跌返去 900 秒排程。
