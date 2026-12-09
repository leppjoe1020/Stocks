# Stocks
## LINE 推播與警示

| 推播 | 時間（台灣） | 觸發 | 程式 |
|---|---|---|---|
| 晚間戰情室＋持股警示 | 交易日 20:00 後 | GitHub Actions `daily-update` 排程 | `push_line.py` |
| World晨報＋國際盤警示 | 每天約 05:50 | Claude 排程推送 `morning.json` → Actions `morning-push` | `push_morning.py` |

- 警示門檻都在 `alerts.json`，改數字即可。
- 試跑不推播：`python push_line.py --dry-run`、`python push_morning.py --dry-run`。
- 晨報推播前會查本月剩餘額度，低於 `quota.reserve_for_evening` 就不推，額度留給晚間。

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
