"""晚間戰情室：資料更新後廣播給所有加入官方帳號的好友，並附上警示。
需要環境變數：LINE_CHANNEL_ACCESS_TOKEN、PAGE_URL。
只在 data.json 是「今日收盤資料」時推播；休市或資料異常時略過，省額度。
加 --dry-run 只印出訊息不推播。
"""
import json, os, subprocess, sys
from line_common import load_cfg, broadcast, fmt_pct

DRY = "--dry-run" in sys.argv
cfg = load_cfg()
E, NAMES = cfg["evening"], cfg["names"]

data = json.load(open("data.json", encoding="utf-8"))
if data.get("status") != "close":
    print(f"資料狀態為「{data.get('statusText', data.get('status'))}」（資料日 {data.get('asOf')}），略過推播")
    sys.exit(0)

# 前一次的 data.json（用來判斷「跌破／站回」均線、乖離跨越門檻）
prev = None
try:
    raw = subprocess.run(["git", "show", "HEAD~1:data.json"], capture_output=True, text=True, check=True).stdout
    prev = json.loads(raw)
    if prev.get("asOf") == data.get("asOf"):
        prev = None
except Exception:
    prev = None

m = data["market"]
bias = m.get("bias")
if bias is None:
    bias = (m["idx"] / m["ma60"] - 1) * 100
state = "空頭" if m["idx"] < m["ma60"] and m["dir"] == "down" else "多頭" if m["idx"] > m["ma60"] and m["dir"] == "up" else "盤整"

red, yellow = [], []
# 大盤
chg = m.get("chg")
if chg is not None and abs(chg) >= E["index_move_pct"]:
    (red if abs(chg) >= E["index_move_red_pct"] else yellow).append(f"加權單日 {fmt_pct(chg)}")
if prev and prev.get("market", {}).get("bias") is not None:
    pb = prev["market"]["bias"]
    for lv in E["index_bias_levels"]:
        if (pb > lv >= bias) or (pb < lv <= bias):
            (red if lv <= -15 else yellow).append(f"季線乖離跨過 {lv:+d}%（{pb:+.1f}% → {bias:+.1f}%）")

# 個股（觀察名單＋持股，不寫誰持有）
for code, s in data.get("stocks", {}).items():
    name = f"{NAMES.get(code, '')}{code}"
    c = s.get("chg")
    if c is not None and abs(c) > 11:  # 超過漲跌停：分割、減資或除權，不當成暴漲暴跌
        yellow.append(f"{name} 價格基準改變（分割／減資），漲跌幅不適用")
        continue
    if c is not None:
        if c <= E["stock_drop_red_pct"]:
            red.append(f"{name} 重挫 {fmt_pct(c)}")
        elif c <= E["stock_drop_pct"]:
            yellow.append(f"{name} 大跌 {fmt_pct(c)}")
        elif c >= E["stock_jump_pct"]:
            yellow.append(f"{name} 大漲 {fmt_pct(c)}")
    r5 = s.get("ret5")
    if r5 is not None and r5 <= E["stock_ret5_drop_pct"]:
        yellow.append(f"{name} 五日 {fmt_pct(r5)}")
    v = s.get("volr")
    if v is not None and v >= E["stock_volume_ratio"]:
        yellow.append(f"{name} 爆量（量比 {v:.1f}）")
    p = prev.get("stocks", {}).get(code) if prev else None
    if p and s.get("price") and p.get("price"):
        for ma in E["watch_ma_cross"]:
            if s.get(ma) and p.get(ma):
                label = {"ma20": "月線", "ma60": "季線"}.get(ma, ma)
                if p["price"] >= p[ma] and s["price"] < s[ma]:
                    (red if ma == "ma60" else yellow).append(f"{name} 跌破{label}")
                elif p["price"] < p[ma] and s["price"] >= s[ma]:
                    yellow.append(f"{name} 站回{label}")

lines = [f"🔴 {t}" for t in red] + [f"🟡 {t}" for t in yellow]
more = len(lines) - E["max_lines"]
lines = lines[:E["max_lines"]]

text = (f"掌聲股利戰情室｜{data['asOf']} 收盤\n"
        f"大盤：{state}\n加權 {m['idx']:,.2f}（{fmt_pct(chg)}）\n"
        f"MA60 {m['ma60']:,.2f}，乖離 {bias:+.2f}%，MA60{'下彎' if m['dir'] == 'down' else '上彎'}\n")
if lines:
    text += "\n警示\n" + "\n".join(lines) + (f"\n…另有 {more} 則，詳見網頁" if more > 0 else "") + "\n"
else:
    text += "\n警示：今日無觸發\n"
if data.get("summary", {}).get("stale"):
    text += f"（{data['summary']['stale']} 檔非最新收盤，詳見網頁）\n"
text += f"\n持股健檢、觀察名單與今日新聞：{os.environ.get('PAGE_URL', '')}"

print(text)
if not DRY:
    broadcast(text)
