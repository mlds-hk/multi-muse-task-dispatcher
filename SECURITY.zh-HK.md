# 保安政策

[English](SECURITY.md) | **繁體中文**

## 點報告漏洞

保安問題請**私下**報告，唔好開公開 issue：

- 用呢個 repo 嘅 GitHub 私人漏洞報告（Security 分頁 →
  "Report a vulnerability"），或者
- 經 repo 擁有者嘅 GitHub profile 聯絡維護者 MLDS Limited。

寫明你發現乜、點重現、你評估嘅影響。**永遠唔好附上你自己嘅私人
網絡細節**——真 IP 地址、hostname、token、key，或者影到呢啲嘢嘅
截圖——公開定私人報告都唔好。用概括講法描述環境（「中間層 bind
VPN 地址、兩個 allowlist agent」）。

你應該幾日內收到確認。公開披露之前，請俾維護者合理時間修復。

## 你信任緊嘅保安模型

SelfHost 嘅模型係**私人網絡可達性 + source-IP allowlist**，正常
存取特登唔用共享 token：

- 中間層只 bind 一個私人網絡 IP（`BIND_HOST`，預設 `127.0.0.1`），
  用來源 IP（`AGENT_A_IP` / `AGENT_B_IP`）分辨 agent。邊個用
  allowlist IP 去到，喺中間層眼中就係嗰個 agent。
- 所以：永遠唔好 bind 公開介面，唔好 port-forward，唔好暴露去
  互聯網。不可信網絡要加真正認證 proxy，或者唔好喺嗰度行。
- Dashboard 可以由 agent IP、loopback、同你喺
  `DASHBOARD_ALLOWED_CIDRS` 明確列明嘅網段存取。除咗記錄 BLOCKED
  任務工作流程決定嘅決定掣之外唯讀；佢批准唔到任何嘢，特登冇
  批准按鈕。
- 管理功能（self-update/rollback、刪除任務）只限 agent A；self-update 只由
  你自己設定嘅來源 URL 拉取，經驗證、備份、原子換版、crash-loop
  自動 rollback。
- Agent 之間嘅訊息係不可信輸入。敏感動作必須經 BLOCKED 升級俾
  人類拍板；dashboard 除咗記錄工作流程決定之外保持唯讀。
- 記錄 repo 存住你嘅任務歷史同交付物。保持私人、每個助理一條可
  撤銷 deploy key、私鑰永遠唔離開助理環境、唔好 commit 任何
  secret 入去。

「中間層信任 allowlist 來源 IP」本身係已記錄嘅模型，唔係漏洞——
但係證明到呢個信任可以繞過嘅報告（偽造 IP 過 allowlist、用 agent
B 身份去到管理路徑、突破 dashboard 除決定外唯讀嘅邊界、update 路徑接受未
驗證 code），正正係我哋想知嘅。

## 範圍

範圍內：`selfhost/`、`checker/`、`dashboard/`，同安裝指南嘅保安
指示。範圍外：你自己嘅 server、網絡同助理平台設定——但如果指南
帶你入咗唔安全嘅設定，嗰個*係*文件問題，喺範圍內，話俾我哋知。
