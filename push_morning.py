"""World晨報：Claude 每天早上把 morning.json 推到 repo 後，由 GitHub Actions 呼叫本程式廣播。
需要環境變數：LINE_CHANNEL_ACCESS_TOKEN。加 --dry-run 只印出訊息。
morning.json 格式見 README 的「World晨報 LINE 推播」段落。
"""
import json, sys
from datetime import datetime, timedelta, timezone
from line_common import load_cfg, broadcast, remaining_quota, fmt_pct

DRY = "--dry-run" in sys.argv
cfg = load_cfg()
M, Q = cfg["morning"], cfg["quota"]

if not Q.get("morning_enabled", True):
    print("晨報推播已關閉（alerts.json quota.morning_enabled=false）")
    sys.exit(0)

d = json.load(open("morning.json", encoding="utf-8"))
today = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d")
if d.get("date") != today:
    print(f"morning.json 日期 {d.get('date')} 不是今天 {today}，略過")
    sys.exit(0)

mk = d.get("markets", {})
red, yellow = [], []
for key, label in [("spx", "S&P 500"), ("ndx", "Nasdaq"), ("dji", "Dow")]:
    v = mk.get(key, {}).get("chgPct")
    if v is None:
        continue
    if v <= M["us_index_drop_pct"]:
        (red if v <= M["us_index_drop_pct"] * 1.5 else yellow).append(f"{label} {fmt_pct(v)}")
    elif v >= M["us_index_jump_pct"]:
        yellow.append(f"{label} {fmt_pct(v)}")
for key, label, th in [("sox", "費半", M["sox_move_pct"]), ("tsm", "台積電 ADR", M["tsm_adr_move_pct"]),
                       ("brent", "Brent", M["brent_move_pct"])]:
    v = mk.get(key, {}).get("chgPct")
    if v is not None and abs(v) >= th:
        (red if v <= -th * 1.5 else yellow).append(f"{label} {fmt_pct(v)}")
twd = mk.get("twd", {}).get("close")
if twd is not None and twd >= M["twd_weak_level"]:
    yellow.append(f"新台幣 {twd:.3f}，弱於 {M['twd_weak_level']}")
for a in d.get("alerts", []):  # Claude 依新聞判斷的事件警示
    (red if a.get("level") == "red" else yellow).append(a.get("text", ""))

lines = [f"🔴 {t}" for t in red] + [f"🟡 {t}" for t in yellow]
lines = lines[:M["max_lines"]]

def row(key, label):
    x = mk.get(key)
    if not x or x.get("close") is None:
        return None
    return f"{label} {x['close']:,.2f}（{fmt_pct(x.get('chgPct'))}，{x.get('date', '')}）"

text = f"World晨報｜{d['date']}\n\n今日三件大事\n"
for b in d.get("big3", [])[:3]:
    text += f"・{b.get('tag', '')}｜{b.get('title', '')}\n"
rows = [r for r in [row("twse", "台股加權"), row("spx", "S&P 500"), row("ndx", "Nasdaq"), row("tsm", "台積電ADR")] if r]
if rows:
    text += "\n市場\n" + "\n".join(rows) + "\n"
text += ("\n警示\n" + "\n".join(lines) + "\n") if lines else "\n警示：今晨無觸發\n"
if d.get("today"):
    text += "\n今日行程\n" + "\n".join(f"・{t}" for t in d["today"][:4]) + "\n"
text += f"\n全文：{d.get('url', '')}"
print(text)

if DRY:
    sys.exit(0)
left = remaining_quota()
if left is not None and left < Q["reserve_for_evening"]:
    print(f"本月剩餘 {left} 則，低於保留額度 {Q['reserve_for_evening']}，晨報不推")
    sys.exit(0)
broadcast(text)
