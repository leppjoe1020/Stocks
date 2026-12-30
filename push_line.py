"""晚間戰情室：收盤資料更新後廣播一次，並附上警示。
需要環境變數：LINE_CHANNEL_ACCESS_TOKEN、PAGE_URL。

  python push_line.py                 今天的收盤資料還沒推過才推
  python push_line.py --none 原因      今晚沒有更新時，明白說沒有（21:30 以後才說，之前留給備援）
  加 --dry-run 只印出訊息，不推播、不改紀錄

不推的情況：不是當天收盤資料、同一天推過了、現在是半夜或白天（避免遲到的排程吵醒家人）。
"""
import datetime as dt
import json
import os
import sys

import gate
from line_common import TW, broadcast, evenings_left, fmt_pct, load_cfg, load_state, morning_allowed, older, save_state, usage

MA_NAME = {"ma20": "月線", "ma60": "季線"}


def decide(data, state, now):
    """回傳（要不要推, 說明）。"""
    if data.get("status") != "close" or data.get("asOf") != f"{now:%Y-%m-%d}":
        return False, f"不是今天的收盤資料（{data.get('asOf')}，{data.get('statusText', data.get('status'))}）"
    if state.get("evening") == data["asOf"]:
        return False, "今天已經推過"
    if not dt.time(14, 30) <= now.time() <= dt.time(23, 0):
        return False, f"現在 {now:%H:%M}，不在推播時段"
    return True, ""


def tag(cfg, code):
    n = cfg["names"].get(code)
    return f"{n}（{code}）" if n else code


def alerts(data, prev, cfg):
    """🔴 變糟而且幅度大、🟡 變糟或要留意、🟢 好轉。"""
    E, red, yellow, green = cfg["evening"], [], [], []
    m = data["market"]
    chg, bias = m.get("chg"), m["bias"]
    if chg is not None and abs(chg) >= E["index_move_pct"]:
        (green if chg > 0 else red if chg <= -E["index_move_red_pct"] else yellow).append(f"加權單日 {fmt_pct(chg)}")
    pb = ((prev or {}).get("market") or {}).get("bias")
    for lv in E["index_bias_levels"] if pb is not None else []:
        way = f"（{pb:+.1f}% → {bias:+.1f}%）"
        if pb > lv >= bias:
            (green if lv > 0 else red if lv <= -15 else yellow).append(f"季線乖離跌到 {lv:+d}% 以下{way}" if lv < 0 else f"季線乖離回到 {lv:+d}% 以內{way}")
        elif pb < lv <= bias:
            (yellow if lv > 0 else green).append(f"季線乖離超過 {lv:+d}%，偏熱{way}" if lv > 0 else f"季線乖離收斂到 {lv:+d}% 以內{way}")
    bad = {x["where"].split(".")[1] for x in gate.check_data(data, prev).blocks("stocks.")} if prev else set()
    for code, s in data.get("stocks", {}).items():
        name, c = tag(cfg, code), s.get("chg")
        if code in bad or s.get("stale"):
            yellow.append(f"{name} 資料待確認，今天不列漲跌")
            continue
        if c is not None and abs(c) > 11:
            yellow.append(f"{name} 價格基準改變（分割或減資），漲跌幅不適用")
            continue
        if c is not None:
            if c <= E["stock_drop_red_pct"]:
                red.append(f"{name} 重挫 {fmt_pct(c)}")
            elif c <= E["stock_drop_pct"]:
                yellow.append(f"{name} 大跌 {fmt_pct(c)}")
            elif c >= E["stock_jump_pct"]:
                green.append(f"{name} 大漲 {fmt_pct(c)}")
        if s.get("ret5") is not None and s["ret5"] <= E["stock_ret5_drop_pct"]:
            yellow.append(f"{name} 五日 {fmt_pct(s['ret5'])}")
        if s.get("volr") is not None and s["volr"] >= E["stock_volume_ratio"]:
            yellow.append(f"{name} 爆量，是 20 日均量的 {s['volr']:.1f} 倍")
        p = ((prev or {}).get("stocks") or {}).get(code)
        for ma in E["watch_ma_cross"] if p and s.get("price") and p.get("price") else []:
            if s.get(ma) and p.get(ma):
                if p["price"] >= p[ma] and s["price"] < s[ma]:
                    (red if ma == "ma60" else yellow).append(f"{name} 跌破{MA_NAME.get(ma, ma)}")
                elif p["price"] < p[ma] and s["price"] >= s[ma]:
                    green.append(f"{name} 站回{MA_NAME.get(ma, ma)}")
    return [f"🔴 {t}" for t in red] + [f"🟡 {t}" for t in yellow] + [f"🟢 {t}" for t in green]


def ex_tomorrow(data, cfg):
    """下一個交易日除息的標的。預設關閉（alerts.json 的 dividend_reminder.enabled）。
    只看 alerts.json 裡那份公開的固定名單，不看任何人的持股；讀不到資料就不寫，不影響晚報。"""
    try:
        if not (cfg.get("dividend_reminder") or {}).get("enabled"):
            return ""
        with open("dividends.json", encoding="utf-8") as f:
            v = json.load(f)
        d = dt.date.fromisoformat(data["asOf"]) + dt.timedelta(1)
        n = lambda x: int(f"{x:%Y%m%d}")  # noqa: E731
        while (d.weekday() >= 5 and n(d) not in v["cal"]["extra"]) or n(d) in v["cal"]["closed"]:
            d += dt.timedelta(1)
        day = lambda x: dt.date(x // 10000, x // 100 % 100, x % 100)  # noqa: E731
        out = []
        for code in cfg["names"]:
            listed = v["rows"].get(code, [])
            # 公司已宣布日期、交易所預告表還沒列出（或那幾晚沒抓到）的也算；交易所有列的，以交易所為準
            said = [[p[4], p[1], p[2]] for p in (v.get("plan") or {}).get(code, [])
                    if len(p) > 4 and all(abs((day(r[0]) - day(p[4])).days) > 10 for r in listed)]
            for r in listed + said:
                if r[0] == n(d) and (r[1] or r[1] is None or r[2]):
                    what = "、".join(([f"每股 {r[1]:.4f}".rstrip("0").rstrip(".") + " 元"] if r[1] else ["金額待公告"] if r[1] is None else [])
                                    + ([f"每千股配 {r[2] * 1000:g} 股"] if r[2] else []))
                    out.append(f"・{tag(cfg, code)} {what}")
        return f"\n{d.month}/{d.day} 除息（今天收盤時已持有的就領得到）\n" + "\n".join(out) + "\n" if out else ""
    except Exception as e:  # noqa: BLE001
        print("除息提醒略過：", repr(e)[:120])
        return ""


def message(data, prev, cfg, url="", note=""):
    m = data["market"]
    state = "空頭" if m["idx"] < m["ma60"] and m["dir"] == "down" else "多頭" if m["idx"] > m["ma60"] and m["dir"] == "up" else "盤整"
    lines, top = alerts(data, prev, cfg), cfg["evening"]["max_lines"]
    more = len(lines) - top
    text = (f"掌聲股利戰情室｜{data['asOf']} 收盤\n大盤：{state}\n加權 {m['idx']:,.2f}（{fmt_pct(m.get('chg'))}）\n"
            f"MA60 {m['ma60']:,.2f}，乖離 {m['bias']:+.2f}%，MA60{'下彎' if m['dir'] == 'down' else '上彎'}\n")
    text += "\n警示\n" + "\n".join(lines[:top]) + (f"\n…另有 {more} 則，詳見網頁" if more > 0 else "") + "\n" if lines else "\n警示：今日無觸發\n"
    text += ex_tomorrow(data, cfg)
    if note:
        text += f"\n{note}\n"
    return text + f"\n持股健檢、觀察名單與今日新聞：{url}"


def main():
    dry, now = "--dry-run" in sys.argv, dt.datetime.now(TW)
    state, url = load_state(now.date()), os.environ.get("PAGE_URL", "")
    if "--none" in sys.argv:
        day = f"{now:%Y-%m-%d}"
        if state.get("evening") == day or not dt.time(21, 30) <= now.time() <= dt.time(23, 0):
            return print("今天已經推過，或還有備援、時間不對，先不說明")   # 21:30 前失敗，後面還有備援會再跑
        why = sys.argv[sys.argv.index("--none") + 1]
        text = f"掌聲股利戰情室｜{day}\n今晚沒有更新：{why}\n網頁仍是上一個交易日的收盤資料。\n{url}"
    else:
        data = json.load(open("data.json", encoding="utf-8"))
        ok, why = decide(data, state, now)
        if not ok and not dry:
            return print("不推播：", why)
        prev = older("data.json", lambda d: d.get("asOf") == data["asOf"] or d.get("asOf", "") > data["asOf"])
        note = ""
        if not dry:
            u = usage()
            fine, info = morning_allowed(u, state, now.date())
            print("額度：", info)
            if not fine and evenings_left(now.date()) > 1:
                note = "本月 LINE 額度只夠晚報，晨報先停推，下個月 1 日恢復；晨報網頁照常更新。"
        day, text = data["asOf"], message(data, prev, load_cfg(), url, note)
    print(text)
    if not dry:
        broadcast(text)
        save_state(state, "evening", day)


if __name__ == "__main__":
    main()
