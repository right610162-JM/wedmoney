# AI 職場多益自主學習系統

每日 30-60 分鐘的多益自主學習 PWA。內容由背景腳本批次產生，App 本身完全離線運作、不呼叫任何 API。

## 系統概觀

- **模組一**：字根字首與單字情境記憶（週一、二）
- **模組二**：AI 窄式閱讀與聽力文本（週五）
- **模組三**：多益聽讀擬真解題與文法強化（週三、四、六）
- **模組五**：間隔複習排程（每天優先於新內容，1/3/7/14/30 天週期）
- 模組四（口說）第一版不建置

App 每天會自動列出「今日到期複習」，接著才是當天的主線任務（依星期輪替）。

## 一、首次設定（在有網路的電腦上執行一次）

```bash
cd toeic-system/scripts
pip install anthropic
export ANTHROPIC_API_KEY=sk-ant-...        # 你自己的 API key
python3 generate_daily_content.py           # 批次產生未來 30 天內容
```

- 預設使用 `claude-sonnet-5`（見腳本內註解說明的取捨）。想要更高品質可加上
  `--model claude-opus-5` 或設定環境變數 `ANTHROPIC_MODEL=claude-opus-5`。
- 想不呼叫 API 先試用 App，可加上 `--mock`（產生佔位內容，僅供測試介面）。
- 執行完成後會在 `content/` 產生 30 個 `YYYY-MM-DD.json`，並在
  `toeic-system/restock-reminder.ics` 更新一個行事曆提醒檔。

之後庫存快用完時（App 會顯示提醒橫幅），只要在有網路的環境重新執行同一指令即可
（預設會跳過已經產生過的日期，只補新的天數；加 `--overwrite` 可強制重新產生）。

## 二、部署 App（讓 iPhone 可以「加入主畫面」）

`index.html` 需要透過 **HTTPS 或 localhost** 開啟 —— Service Worker 與離線快取
在 `file://` 直接開啟時會被瀏覽器擋掉（App 會顯示提示訊息）。

最簡單的方式：把整個 `toeic-system/` 資料夾用 **GitHub Pages** 部署
（repo → Settings → Pages → 選擇分支與 `/toeic-system` 目錄），
之後就有一個固定的 HTTPS 網址可以在電腦與 iPhone 上使用。

電腦本機測試也可以用：

```bash
cd toeic-system
python3 -m http.server 8080
# 瀏覽器開 http://localhost:8080/index.html
```

## 三、iPhone 加入主畫面

1. 用 Safari 開啟部署後的 HTTPS 網址
2. 點分享按鈕 → 「加入主畫面」
3. 之後從主畫面圖示開啟即為全螢幕 PWA，無網路也能使用已產生的內容

## 四、行事曆提醒

每次執行批次腳本都會更新 `restock-reminder.ics`（提醒日 = 執行日 + 內容天數 - 7 天緩衝）。
**只需要匯入 iPhone 行事曆一次** —— 之後每次重新批次產生都會自動更新這個檔案的提醒日期，
下次用 AirDrop 或雲端硬碟同步覆蓋 iPhone 上的 `.ics`（或直接重新匯入一次）即可看到新日期。

## 五、庫存提醒出現時該怎麼補貨

App 頁面上方會出現「內容庫存只剩 N 天」的黃色橫幅（預設低於 7 天觸發）。看到後：

1. 回到有網路的電腦
2. 執行第一步的批次產生指令（不需加任何參數，會自動接續產生）
3. 若有部署到 GitHub Pages，記得 `git add content/ restock-reminder.ics data/settings.json && git commit && git push`
   讓新內容上線

## 六、跨裝置同步（電腦 ↔ iPhone）

電腦與 iPhone 的學習進度（單字庫、錯題本、難度回饋）各自存在瀏覽器的 `localStorage`，**不會自動同步**。

- 在來源裝置點「匯出目前進度」，會依序下載 `vocab-bank.json` / `mistake-bank.json` / `settings.json`
- 到目標裝置的「匯入」欄位，一次選取這三個檔案即可覆蓋該裝置的進度

匯入會**整批覆蓋**目標裝置目前的資料，建議固定用其中一台裝置當作主要進度來源，
定期匯出後匯入另一台，避免兩邊各自累積互相覆蓋掉。

若想套用 App 裡回答的「難度合適嗎」回饋到下次批次產生，記得在重新執行批次腳本前，
把匯出的 `settings.json` 複製覆蓋到 `toeic-system/data/settings.json`。

## 檔案結構

```
toeic-system/
├── index.html              # PWA 主頁面
├── manifest.json / service-worker.js
├── icons/
├── data/                    # 單字庫、錯題本、設定（seed，App 實際狀態存在瀏覽器 localStorage）
├── scripts/generate_daily_content.py
├── content/YYYY-MM-DD.json  # 批次產生的每日內容
└── restock-reminder.ics     # 補貨提醒（腳本自動產生/更新）
```
