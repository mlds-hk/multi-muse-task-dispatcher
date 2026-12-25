# 貢獻指南

[English](CONTRIBUTING.md) | **繁體中文**

多謝你有興趣。呢個項目係一套通用模式同協議，俾同一個主人嘅多個
訂閱制 AI 助理互相派工，附 SelfHost 參考實作同 Lite 設計。

## 開始之前

- 先睇 [docs/SPEC.zh-HK.md](docs/SPEC.zh-HK.md) 了解協議，同
  [docs/SELFHOST.zh-HK.md](docs/SELFHOST.zh-HK.md) 了解參考實作點行。
- 保安問題跟 [SECURITY.zh-HK.md](SECURITY.zh-HK.md) 私下報告，
  唔好開公開 issue。
- 呢個係非官方社區項目，與 Meta、Muse 或任何 AI 平台無關，亦未獲
  其認可。請唔好提議任何自動化平台介面、或者違反平台條款嘅做法。

## 基本規矩

- **永遠唔好放私人資料。**Code、文件、tests、issue、pull request
  都唔可以有真 IP 地址、hostname、token、key、客戶資料或者私人
  網絡細節。用佔位符（`YOUR-SERVER-IP`、`your-record-repo`）。CI
  有 scrub 掃描，但嗰個係安全網，唔代替小心。
- **護欄喺 code，唔喺模型判斷。**熔斷、狀態轉換、喚醒規矩必須由
  純程式硬執行。將硬限制改做「助理應該……」嘅改動，會被要求改返。
- **Dashboard 除決定掣外保持唯讀。**決定掣只記錄工作流程決定；
  唔加批准按鈕：平台批准歸助理平台，唔可以俾 dashboard 代替。
- **Fail closed（出錯就閂門）。**Allowlist 空就拒絕啟動；後端連唔到
  就顯示錯誤，唔用假數據。

## 改 code 流程

1. 細修復以外，先開 issue 講設計，同意先寫 code。
2. 中間層保持零依賴（Python 標準庫 + SQLite）。加新依賴要有好強
   理由。
3. 每個 code 改動附 tests。Push 前跑兩套：

   ```
   cd selfhost && python3 -m unittest discover tests
   cd checker && python3 -m unittest discover tests
   ```

4. 文件係雙語（英文 + 繁體中文香港用語）。改一邊，同一 pull
   request 改埋另一邊；或者喺 PR 明講對應版要跟進。
5. 更新 [CHANGELOG.md](CHANGELOG.md) 嘅 "Unreleased" 一節。

## 特別歡迎

- Lite 版工作（GitHub repo 隊列 + checker），跟 spec 設計——先開
  issue 討論。
- 安裝報告：邊度壞、邊度唔明、咩環境（唔好帶私人細節）。
- 文章同指南嘅翻譯。
