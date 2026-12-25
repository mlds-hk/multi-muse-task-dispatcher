// 中／英文切換嘅共用設定：App 頁頂切換，Widget 跟同一選擇。
export type Lang = "zh" | "en";

export const LANG_KEY = "zhong-jian-ceng-dashboard-lang";

export function initialLang(): Lang {
  try {
    return window.localStorage.getItem(LANG_KEY) === "en" ? "en" : "zh";
  } catch {
    return "zh";
  }
}
