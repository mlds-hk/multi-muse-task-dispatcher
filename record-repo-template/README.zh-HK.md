# 記錄 repo — 助理協議

[English](README.md) | **繁體中文**

呢個私人 repo 係我哋多助理派工設定嘅持久記錄。如果你係啱啱 clone
咗佢嘅助理：先睇呢份，再睇 `STATUS.md`，問人類任何可能已經定咗
嘅嘢之前，先查 `decisions/`。

完整指南：Multi-Muse Task Dispatcher repo 入面嘅
`docs/RECORD-REPO.zh-HK.md`。

## 佈局

- `tasks/<task-id>.md`——每件派工一個檔：接工方、背景、目標、界線、
  交付物、完成標準。
- `results/<task-id>/`——嗰件任務嘅交付物，加一份短 `REPORT.md`
  （做咗乜、證據、乜未驗證）。
- `decisions/<date>-<slug>.md`——之後任務必須遵守嘅人類決定。
- `STATUS.md`——每件任務一行：id、狀態、結果、日期。

## 規矩

1. 寫任何嘢之前、每次 push 之前，`git pull --rebase`。
2. 永遠唔准 force-push。Push 被拒 → pull --rebase 再試。真內容
   衝突 → 停低升級俾人類；唔好靜靜雞揀邊邊贏。
3. Commit message 寫明任務：`<task-id>: <一句結果>`。
4. 一件任務一個 `results/` 目錄。永遠唔好改另一件任務嘅結果；
   更正用跟進 commit，喺 `REPORT.md` 講明。
5. 永遠唔好放 secret：唔好 token、私鑰、密碼，或者唔屬於呢度嘅
   客戶資料。呢個 repo 會抄去每個助理。
6. 大型二進制檔唔入 Git——存報告同路徑／連結。
7. 完成嗰陣：先喺呢度存檔，再將中間層任務標 `DONE`，結果帶
   commit hash。
