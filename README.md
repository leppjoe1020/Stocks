# Stocks
## LINE 推播與警示

| 推播 | 時間（台灣） | 觸發 | 程式 |
|---|---|---|---|
| 晚間戰情室＋持股警示 | 交易日 20:00 後 | GitHub Actions `daily-update` 排程 | `push_line.py` |
| World晨報＋國際盤警示 | 每天約 05:50 | Claude 排程推送 `morning.json` → Actions `morning-push` | `push_morning.py` |

- 警示門檻都在 `alerts.json`，改數字即可。
- 試跑不推播：`python push_line.py --dry-run`、`python push_morning.py --dry-run`。
- 額度：晨報發送前先替本月剩下的每一次晚報留足，不夠就停發晨報，並在晚報說明。`quota.morning_weekend` 改 `false`，週末就不推晨報。
- 燈號：🔴 變糟且幅度大、🟡 要留意、🟢 好轉。同一天只推一次（`push_state.json`），14:30–23:00 以外不推晚報。
- 發布前關卡 `gate.py`：對不上的數字、舊聞、推算當事實、疑似持股資訊會被拿掉。`python gate.py evening`、`python gate.py morning` 可先試跑。歷史重播：`python audit/replay.py`。
- 測試：`python test/test_ops.py`。

### morning.json 格式
```json
{
  "date": "YYYY-MM-DD",
  "url": "https://claude.ai/artifact/9pKvFhJpWjTqw6XqMpy6ke",
  "big3": [{"tag": "政治", "title": ""}, {"tag": "商業", "title": ""}, {"tag": "焦點", "title": ""}],
  "markets": {
    "twse": {"close": 0, "chgPct": 0, "date": "M/D"},
    "spx": {"close": 0, "chgPct": 0, "date": "M/D"},
    "ndx": {"close": 0, "chgPct": 0, "date": "M/D"},
    "dji": {"close": 0, "chgPct": 0, "date": "M/D"},
    "sox": {"close": 0, "chgPct": 0, "date": "M/D"},
    "tsm": {"close": 0, "chgPct": 0, "date": "M/D"},
    "brent": {"close": 0, "chgPct": 0, "date": "M/D"},
    "twd": {"close": 0, "date": "M/D"}
  },
  "alerts": [{"level": "red 或 yellow", "text": "事件警示一句話"}],
  "today": ["今天的重要行程，最多 4 則"]
}
```
查不到的市場欄位整個省略，不要填 0。

## 評分（2026-12 改版）
- `score_model.py`＋`score_table.json`：標的狀態（0–10，全上市股票裡的排名）與部位風險。`update_data.py` 每天算好寫進 `data.json`。
- 檢驗規則 `research/PROTOCOL.md`、程式 `research/code/`、結果 `research/results/`、抓資料程式 `research/fetch/`。
- 對照表用最近一年的分布，建議每年初重算一次（`research/code/extras.py`）。
- 合併後推送 `run-now.txt` 讓 `data.json` 帶入新欄位（不會推 LINE）；在那之前網頁會顯示「資料不足」。

## v3（2026-12）
- `core.js`：所有計算（組合風險、壓力測試、台積電含量、規則提醒、試算、分割換算），純函式。測試：`node test/core.test.js`。
- `data.json` 多了 `market.r` 與各檔 `r`（近 60 日報酬，依大盤交易日對齊）；`bench.json` 是 0050 近三年收盤。
- `events.json`：分割等事件。006208 的正式比例與日期公告後，改 `ratio`、`from` 並把 `est` 改成 false。
- `lookthrough.json`：ETF 裡台積電的權重，每季更新一次。
- 現金、上限、檢視價、目標價、買進理由都存在私有 `holdings.json`，公開 repo 不會有。
- `dividends.py`／`dividends.json`／`dividends-hist.json`：公開的股利資料（除息日、發放日、金額、填息天數），全市場都收，看不出誰持有什麼。由 `dividends.yml` 接在 universe 之後更新，不碰 LINE、不用金鑰；每晚第一次成功後就不重抓，內容沒變不會多一個 commit。欄位與來源寫在 `dividends.py` 開頭；歷史重建 `research/div/build_history.py`。
- `div.js`：股利計算（下一筆、逐月、已入帳、殖利率拆解），純函式。改股數或刪持股時，已除息的那幾筆會把當時股數記在私有 `holdings.json` 的 `dv`；退回舊版網頁也會原樣保留這個欄位。
- 晚報的除息前提醒預設關閉：`alerts.json` 的 `dividend_reminder.enabled`。
- 股利的測試：`node test/div.test.js`、`python test/test_div.py`、`python test/page_div.py`（要 playwright 與 Chrome；人名與股數都是編的）。
- `universe.py`／`universe.json`：全部上市、上櫃股票與 ETF（搜尋、試算用），由 `universe.yml` 在 daily-update 之後更新；失敗不影響戰情室與 LINE。
