"""標的狀態（0–10）與部位風險。規則與證據見 research/PROTOCOL.md。

標的狀態＝殖利率、月營收年增率、營收加速度、投信近 5 日買超比四項，各自換成「在最近一年上市股票池的百分位」後等權平均，
再換算成 0–10（7 分＝勝過約七成股票）。它只代表「同一時間股票之間的相對排序」，不是漲跌預測，也不看買進成本。
部位風險＝近 60 日波動，查歷史上波動相近的股票，60 個交易日內最深跌多少。
"""
import bisect
import json
import math
import os

REF = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "score_table.json"), encoding="utf-8"))


def pct(x, grid):
    """x 在 99 個百分位門檻中的位置（0.005–0.995）；沒資料回 0.5（中性）。"""
    if x is None or not math.isfinite(x):
        return 0.5
    return (bisect.bisect_left(grid, x) + bisect.bisect_right(grid, x)) / 200 + 0.005


def state(feat):
    """feat: {'dy':殖利率%, 'rev_yoy':年增率(小數), 'rev_acc':…, 'it5':…}。殖利率與營收至少要各有一項，否則不評分。"""
    if feat.get("dy") is None or feat.get("rev_yoy") is None:
        return None, {}
    parts = {f["f"]: pct(feat.get(f["f"]), REF["tables"][f["f"]]) for f in REF["features"]}
    comp = sum(parts[f["f"]] if f["sign"] > 0 else 1 - parts[f["f"]] for f in REF["features"]) / len(REF["features"])
    return math.floor(pct(round(comp, 6), REF["tables"]["_comp"]) * 100 + .5) / 10, {k: round(v * 100) for k, v in parts.items() if feat.get(k) is not None}


def vol60(closes):
    """近 60 日年化波動（小數）。"""
    c = closes[-61:]
    if len(c) < 41:
        return None
    r = [math.log(b / a) for a, b in zip(c, c[1:])]
    m = sum(r) / len(r)
    return math.sqrt(sum((x - m) ** 2 for x in r) / (len(r) - 1) * 245)


def risk(v, is_etf=False):
    """回傳 燈號、歷史上 60 日內最深跌幅的中位數與最差一成、跌逾兩成的機率。"""
    if v is None:
        return None
    b = next(x for x in REF["risk"]["bins"] if v < x["hi"])
    lv = "低" if v < REF["risk"]["low"] else "中" if v < REF["risk"]["high"] else "高"
    return {"lv": lv, "vol": round(v * 100), "med": round(b["med"] * 100, 1), "w10": round(b["w10"] * 100, 1), "p20": round(b["p20"] * 100)}


def revenue_features(hist):
    """hist: {'YYYYMM': [當月營收, 去年同月]}，用最近 12 個月。"""
    ks = sorted(hist)[-12:]
    ok = [k for k in ks if hist[k][0] and hist[k][1]]
    if not ks or ks[-1] not in ok:
        return {}
    out = {"rev_yoy": hist[ks[-1]][0] / hist[ks[-1]][1] - 1}
    if len(ok) == 12:
        g = lambda q: sum(hist[k][0] for k in q) / sum(hist[k][1] for k in q) - 1
        out["rev_acc"] = g(ks[-3:]) - g(ks)
    return out
