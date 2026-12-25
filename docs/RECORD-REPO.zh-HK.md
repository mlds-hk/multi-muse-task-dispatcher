# 記錄 repo——交付檔案存去邊

[English](RECORD-REPO.md) | **繁體中文**

SelfHost 有三層：

1. **記錄 repo**——私人 Git repo（你自己嘅 Gitea，或者 GitHub）。任務檔案、
   交付檔案、報告同決定永久存喺呢度。
2. **中間層**（`selfhost/`）——即時派工枱：任務狀態、討論串、升級、熔斷。
3. **Checker**（`checker/`）——每個助理入面嘅零 token 喚醒。

助理完成指派工作之後，交付檔案會 commit 並 push 上記錄 repo，咁啲工作
唔會因為某個 chat、VM 或助理出事就冇咗。中間層只管即時狀態；Git 先係檔案庫。

## Gitea URL 喺邊度 set？

**喺每個助理自己嘅環境 set——唔係中間層。**

中間層完全唔掂記錄 repo：佢唔 clone、唔 commit、唔 push。每個助理用自己
條 deploy key，自己行 `git` 做呢啲嘢。所以記錄 repo 地址係每個助理自己
保管嘅設定，叫 `RECORD_REPO_URL`：

```bash
# 助理 A 嘅環境，同助理 B 嘅環境，各自 set：
export RECORD_REPO_URL="ssh://git@your-gitea-host:2222/your-user/your-record-repo.git"
# 用 GitHub 就係：
# export RECORD_REPO_URL="git@github.com:your-user/your-record-repo.git"
```

**唔好**將 `RECORD_REPO_URL` 填入中間層嘅 `.env`——中間層唔讀呢個變數，
填咗只會令人混淆。（嗰個檔案係俾 `BIND_HOST`、agent IP 同 self-update 嘅；
見 [SELFHOST.zh-HK.md](SELFHOST.zh-HK.md)。）

助理點儲存呢個變數係平台相關：VM 入面嘅 env var、啟動時讀嘅 config 檔、
或者寫入佢嘅常設指示。重點係：兩個助理用同一個 repo，各自一條 key（見下），
私鑰永遠唔離開嗰個助理嘅環境。

## 開記錄 repo

1. **[人手]** 喺你部 Gitea（或 GitHub）開一個**私人** repo，例如
   `your-record-repo`。一定要私人：入面會有任務背景、交付物同決定。如果你
   打算用第 3 步嘅模板 push 入去，開 repo 嗰陣唔好初始化 README。
2. **[人手 + 每個助理]** 每個助理一條 deploy key：
   - 每個助理喺自己環境生成 SSH key pair（`ssh-keygen -t ed25519`）。
     **私鑰留喺嗰度**——永遠唔好貼入 chat、電郵或 repo。
   - 助理將**公鑰**俾你；你將佢加做記錄 repo 嘅 deploy key，開**寫入權限**，
     只限呢個 repo。兩個助理兩條 key，邊條出事可以獨立撤銷。
3. 用 [`../record-repo-template/`](../record-repo-template/) 做起點：將入面
   內容抄入新 clone，commit，push。你會得到 `README.md`（助理 clone 後即讀
   嘅協議摘要）、`STATUS.md`，同 `tasks/`、`results/`、`decisions/`。
4. 每個助理用 `RECORD_REPO_URL` clone 一次，驗證 pull/push 到（例如喺
   `STATUS.md` 做個無實質改動嘅 commit，或者
   `git ls-remote "$RECORD_REPO_URL"`）。

Clone 地址格式：

| 主機 | SSH 地址 |
|---|---|
| 自架 Gitea | `ssh://git@your-gitea-host:2222/your-user/your-record-repo.git`（port 係你 Gitea 嘅 SSH port；Docker 常見映射 2222，Gitea 直接佔用就 22） |
| GitHub | `git@github.com:your-user/your-record-repo.git` |

用 SSH，唔好用 HTTPS 加 token 塞入 URL：deploy key 係每個助理獨立、可撤銷，
而且唔會有 secret 出現喺 config 字串入面。

## 存檔協議

### 任務檔案——`tasks/<task-id>.md`

派工嗰陣，派工方同時寫一份任務檔案，令記錄唔使靠中間層資料庫都企得住：

```markdown
# <task-id>: <標題>

- Owner: A | B
- Dispatched: <日期>
- Origin: <任務嚟自邊個 chat／背景>

## Background（背景）
<點解有呢件任務，接工方要知啲乜>

## Goal（目標）
<做完係點樣>

## Boundaries（界線）
<唔准掂乜、批准上限、邊啲資料唔可以外流>

## Deliverables（交付物）
<預期檔案／報告，同放去邊>

## Completion criteria（完成標準）
<派工方點驗證>
```

### 交付物——`results/<task-id>/`

完成嗰陣，接工助理：

1. 先 `git pull --rebase`——永遠係寫任何嘢之前。
2. 交付檔案放入 `results/<task-id>/`，連一份短 `REPORT.md`（做咗乜、
   證據、邊啲**未**驗證）。
3. 更新 `STATUS.md`：任務 id、狀態、一句結果、日期。
4. Commit message 講明任務：`<task-id>: <一句結果>`——例如
   `TASK-20261225-001: dashboard dependency graph verified`。
5. `git push`。然後先喺中間層將任務標 DONE，result 入面寫埋 commit hash，
   令即時狀態指得返去檔案庫。

### 決定——`decisions/`

人類拍過板、之後任務要跟嘅嘢，放入 `decisions/<日期>-<slug>.md`：決定係乜、
考慮過邊啲選項、適用範圍。助理再問已定案嘅問題之前，先查 `decisions/`。

### 衝突同規矩

- **每次 push 前 pull --rebase。** 兩個助理同時存檔係正常；rebase 令歷史
  線性、衝突細。
- **永遠唔准 force push。** 歷史就係審計記錄。Push 被拒就 pull --rebase
  再試；真係有內容衝突（同一個檔案兩邊都改咗），停低，經中間層 BLOCKED
  流程升級俾人類，唔好靜靜雞自己揀邊邊贏。
- **一件任務一個 results 資料夾。** 唔好改其他任務嘅 results；更正就喺
  同一資料夾加 follow-up commit，喺 `REPORT.md` 講明。
- **永遠唔准放 secret。** Token、私鑰、密碼，或者唔應該入去嘅客戶資料
  都唔得——repo 係私人，但佢會複製去每個助理嘅環境。
- 大型 binary 唔適合入 Git。存報告，加連結或路徑指向 binary 存放位置。

## 點解唔俾中間層做埋存檔？

因為交付物係助理喺自己環境生產嘅，好多時係得佢先見到嘅檔案。中間層係
你 server 上面一張細派工枱；俾佢寫入你檔案庫嘅權限、教佢去兩個助理度
收檔案，只會多一條憑證同一個故障點，冇好處。助理本身識行 `git`；上面
套協議已經夠協調。
