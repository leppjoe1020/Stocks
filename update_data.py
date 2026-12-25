"""掌聲股利戰情室：每日更新 data.json。

資料來源（主來源失敗會自動換備援，全部失敗就沿用上一筆有效資料並標記）：
- 加權指數：證交所 FMTQIK（官方，主）＋ Yahoo ^TWII（備援／交叉比對）
- 個股／ETF 日線：Yahoo（主，含均線所需歷史）＋ 證交所 STOCK_DAY（上市官方，交叉比對與備援歷史）
  ＋ 櫃買中心每日收盤（上櫃官方，交叉比對與備援現價）
- EPS／本益比：Yahoo（拿不到就沿用上一筆）
- 標的狀態用的殖利率、投信買賣超：證交所；月營收：公開資訊觀測站（每月只抓一次，快取在 data.json 的 rev）

所有警告與錯誤都寫進 data.json 的 log 欄位，網頁上看得到。
用法：pip install yfinance pandas && python update_data.py
"""
import base64
import datetime as dt
import json
import math
import os
import re
import sys
import time
import urllib.request
from zoneinfo import ZoneInfo

import score_model

TW = ZoneInfo("Asia/Taipei")
NOW = dt.datetime.now(TW)
TODAY = NOW.date()
CLOSE_TIME = dt.time(14, 30)  # 收盤資料（含盤後定價）大致底定的時間

# 觀察名單（網頁的「每日觀察名單」）
WATCH = ["2330", "6770", "2303", "2344", "1711", "6155", "1503", "1802", "3037"]
# 讀不到私有持股檔時的備用持股代碼
BACKUP_HOLDINGS = ["0050", "006208", "0056", "009816", "00403A", "00981A"]

MAX_DAY_MOVE = 10.5   # 台股漲跌幅上限 10%，超過視為資料異常
MAX_SOURCE_DIFF = 1.0  # 兩個來源收盤價差超過 1% 視為不一致
MAX_INDEX_DIFF = 0.5
TWSE_GAP = 1.2         # 證交所有頻率限制，兩次請求間隔秒數

LOG = []
MKT_DAYS = []  # 最近 61 個大盤交易日，個股報酬依此對齊


def log(level, msg):
    """level: info / warn / error"""
    LOG.append({"lv": level, "msg": msg})
    print(f"[{level}] {msg}", flush=True)


# ---------- 共用工具 ----------
def retry(fn, what, tries=3, wait=2.0, quiet=False):
    """失敗或回傳空值就重試，退避等待；全部失敗回傳 None。"""
    last = None
    for i in range(tries):
        try:
            r = fn()
            if r:
                return r
            last = "回傳空值"
        except Exception as e:  # noqa: BLE001
            last = repr(e)[:160]
        if i < tries - 1:
            time.sleep(wait * (i + 1))
    if not quiet:
        log("warn", f"{what}：重試 {tries} 次仍失敗（{last}）")
    return None


def http_json(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (zhangsheng-dashboard)"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def num(s):
    """'1,234.50' / '+1.80' / '--' / NaN → float 或 None"""
    if s is None:
        return None
    try:
        x = float(str(s).replace(",", "").replace("+", "").strip())
    except ValueError:
        return None
    return x if math.isfinite(x) else None


def ok_price(x):
    return x is not None and math.isfinite(x) and x > 0


def rd(x, n=2):
    return None if x is None or not math.isfinite(x) else round(x, n)


def roc_date(s):
    """'115/12/09' 或 '1151209' → date"""
    s = str(s).strip().replace("/", "")
    y, m, d = int(s[:-4]) + 1911, int(s[-4:-2]), int(s[-2:])
    return dt.date(y, m, d)


def month_starts(n):
    y, m = TODAY.year, TODAY.month
    out = []
    for _ in range(n):
        out.append(f"{y}{m:02d}01")
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return out[::-1]


def drop_unclosed(series, what):
    """盤中執行時，Yahoo 會回傳今天尚未收盤的 K 棒，要丟掉以免誤當收盤價。"""
    if series and series[-1][0] == TODAY and NOW.time() < CLOSE_TIME:
        log("info", f"{what}：目前尚未收盤，忽略今日盤中價")
        return series[:-1]
    return series


# ---------- 資料源 ----------
def twse_index_series():
    rows = {}
    for ym in month_starts(4):
        url = f"https://www.twse.com.tw/rwd/zh/afterTrading/FMTQIK?date={ym}&response=json"
        j = retry(lambda u=url: http_json(u), f"證交所加權指數 {ym[:6]}")
        time.sleep(TWSE_GAP)
        if not j or j.get("stat") != "OK":
            continue
        fi = j.get("fields", [])
        k = fi.index("發行量加權股價指數") if "發行量加權股價指數" in fi else 4
        for row in j.get("data", []):
            c = num(row[k])
            if ok_price(c):
                rows[roc_date(row[0])] = (c, None)
    return sorted((d, c, v) for d, (c, v) in rows.items())


def twse_stock_series(code, months=1):
    """上市個股日線（官方）。months=1 只拿本月，用來交叉比對；備援時拿 4 個月算均線。"""
    rows = {}
    starts = month_starts(months)
    if months == 1 and TODAY.day <= 3:  # 月初本月可能還沒資料，多拿上個月
        starts = month_starts(2)
    for ym in starts:
        url = f"https://www.twse.com.tw/rwd/zh/afterTrading/STOCK_DAY?date={ym}&stockNo={code}&response=json"
        j = retry(lambda u=url: http_json(u), f"證交所 {code} {ym[:6]}", tries=2, quiet=True)
        time.sleep(TWSE_GAP)
        if not j or j.get("stat") != "OK":
            continue
        fi = j.get("fields", [])
        kc = fi.index("收盤價") if "收盤價" in fi else 6
        kv = fi.index("成交股數") if "成交股數" in fi else 1
        for row in j.get("data", []):
            c = num(row[kc])
            if ok_price(c):
                rows[roc_date(row[0])] = (c, num(row[kv]))
    return sorted((d, c, v) for d, (c, v) in rows.items())


def tpex_today():
    j = retry(lambda: http_json("https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes"),
              "櫃買中心每日收盤")
    out = {}
    for x in j or []:
        c = num(x.get("Close"))
        if ok_price(c):
            out[x.get("SecuritiesCompanyCode", "").strip()] = (roc_date(x["Date"]), c)
    return out


_yf = None


def yahoo_series(sym, period="9mo", need_volume=True):
    global _yf
    if _yf is None:
        import yfinance
        _yf = yfinance
    h = _yf.Ticker(sym).history(period=period, auto_adjust=False)
    if h is None or h.empty:
        return []
    out = []
    for idx, r in h.iterrows():
        c, v = num(r.get("Close")), num(r.get("Volume"))
        if not ok_price(c):
            continue
        if need_volume and not (v and v > 0):
            continue
        out.append((idx.date(), c, v))
    return out


def yahoo_eps(sym):
    info = _yf.Ticker(sym).info or {}
    return num(info.get("trailingEps"))


# ---------- 持股代碼 ----------
def holding_codes():
    tok = os.environ.get("HOLDINGS_TOKEN")
    if not tok:
        log("info", "未設定 HOLDINGS_TOKEN，持股代碼使用備用清單")
        return BACKUP_HOLDINGS, "backup"

    def get():
        req = urllib.request.Request(
            "https://api.github.com/repos/leppjoe1020/Stocks-data/contents/holdings.json",
            headers={"Accept": "application/vnd.github+json", "Authorization": "Bearer " + tok})
        with urllib.request.urlopen(req, timeout=20) as r:
            j = json.load(r)
        d = json.loads(base64.b64decode(j["content"]).decode("utf-8"))
        return sorted({h["c"].strip() for p in d.get("p", []) for h in p.get("h", []) if h.get("c")})

    codes = retry(get, "讀取私有持股檔")
    return (codes, "repo") if codes else (BACKUP_HOLDINGS, "backup")


# ---------- 計算 ----------
def metrics(series):
    c = [x[1] for x in series]
    v = [x[2] for x in series if x[2]]
    out = {"price": rd(c[-1]), "date": series[-1][0].isoformat(),
           "chg": rd((c[-1] / c[-2] - 1) * 100) if len(c) > 1 else None,
           "ret5": rd((c[-1] / c[-6] - 1) * 100) if len(c) > 5 else None,
           "ma5": rd(sum(c[-5:]) / 5) if len(c) >= 5 else None,
           "ma20": rd(sum(c[-20:]) / 20) if len(c) >= 20 else None,
           "ma60": rd(sum(c[-60:]) / 60) if len(c) >= 60 else None}
    if len(v) >= 20 and series[-1][2]:
        out["volr"] = rd(series[-1][2] / (sum(v[-20:]) / 20))
    if len(c) >= 65:
        out["ma60_prev"] = rd(sum(c[-65:-5]) / 60)
    return out


def merge_official(series, off, what, tol=MAX_SOURCE_DIFF, days=10):
    """用官方日線補齊 Yahoo 序列。off 是官方序列 [(日期, 收盤, 成交量)…]（只有一天也可以）。

    - 近 10 個官方交易日中 Yahoo 缺的每一天都補（只補最後一天的話，漲跌幅、5 日報酬與均線會算錯：
      2026-12-22 曾把 0050 的 −2.9% 顯示成 +0.5%）。
    - 官方有成交量就一起帶入，量比不會因為 Yahoo 還沒更新而消失。
    - 同一天價差過大以官方為準。"""
    off = [x if len(x) == 3 else (*x, None) for x in off or []][-days:]
    if not off:
        return series
    if not series:
        return off
    have = {x[0]: i for i, x in enumerate(series)}
    out = list(series)
    # 分割、減資當天前後，官方原始價與 Yahoo 還原價不同基準：只從最後一個「不一致的同日」之後開始補
    start = series[0][0]
    for od, oc, _ in off[:-1]:
        if od in have and abs(series[have[od]][1] / oc - 1) * 100 > tol:
            start = od
    filled = []
    for od, oc, ov in off:
        if od in have:
            i = have[od]
            d, c, v = out[i]
            if od > start and abs(c / oc - 1) * 100 > tol:
                log("warn", f"{what}：{od} 收盤 Yahoo {c:g} 與官方 {oc:g} 差異過大，改用官方")
                c = oc
            out[i] = (d, c, v or ov)
        elif od > start:
            out.append((od, oc, ov))
            filled.append(od)
    if filled:
        log("info", f"{what}：Yahoo 缺 {len(filled)} 天（{filled[0]}～{filled[-1]}），以官方收盤補上")
    return sorted(out, key=lambda x: x[0])


def sane(series, what, is_index=False, confirmed=False):
    """合理性檢查：最後一天漲跌幅超過上限、或均線乖離離譜，視為異常。
    confirmed=True 代表官方收盤也是這個價（例如減資、分割），只警告不擋。"""
    c = [x[1] for x in series]
    if len(c) >= 2:
        mv = (c[-1] / c[-2] - 1) * 100
        if abs(mv) > MAX_DAY_MOVE and len(c) > 5:
            if confirmed:
                log("warn", f"{what}：單日漲跌 {mv:+.1f}% 超過一般漲跌幅，但官方收盤相同，保留（可能是減資、分割或除權息）")
            else:
                log("error", f"{what}：單日漲跌 {mv:+.1f}% 超過合理範圍，判定資料異常")
                return False
    if len(c) >= 60:
        bias = (c[-1] / (sum(c[-60:]) / 60) - 1) * 100
        if abs(bias) > (40 if is_index else 80):
            log("warn", f"{what}：與 MA60 乖離 {bias:+.1f}%，數值偏離很大，請留意")
    return True


def fetch_market(prev):
    off = twse_index_series()
    yho = retry(lambda: yahoo_series("^TWII", need_volume=False), "Yahoo 加權指數", quiet=bool(off))
    yho = drop_unclosed(yho or [], "加權指數")
    src = []
    if len(off) >= 65:
        series, src = off, ["證交所"]
        if yho:
            src.append("Yahoo(比對)")
            if yho[-1][0] > off[-1][0]:
                log("info", f"加權指數：證交所尚未公布 {yho[-1][0]}，暫用 Yahoo 收盤")
                series = off + [yho[-1]]
            else:
                merge_official(yho, off[-1:], "加權指數(比對)", MAX_INDEX_DIFF)
    elif len(yho) >= 65:
        log("warn", "加權指數：證交所資料不足，改用 Yahoo")
        series, src = merge_official(yho, off, "加權指數", MAX_INDEX_DIFF), ["Yahoo"]
    else:
        series = []
    if not series or not sane(series, "加權指數", True):
        log("error", "加權指數：所有來源失敗，沿用上一筆資料")
        m = dict(prev.get("market") or {})
        if m:
            m["stale"] = True
        return m
    mt = metrics(series)
    MKT_DAYS[:] = [x[0] for x in series[-61:]]
    return {"r": aligned_returns(series, MKT_DAYS), "idx": mt["price"], "chg": mt["chg"], "ma60": mt["ma60"], "date": mt["date"],
            "dir": "down" if mt.get("ma60_prev") and mt["ma60"] < mt["ma60_prev"] else "up",
            "bias": rd((mt["price"] / mt["ma60"] - 1) * 100), "src": src}


def fetch_code(code, prev_item, tpex, want_eps):
    what = code
    series, src, mkt = [], [], (prev_item or {}).get("mkt")
    order = [".TWO", ".TW"] if mkt == "TPEx" or code in tpex else [".TW", ".TWO"]
    for suf in order:
        s = retry(lambda sym=code + suf: yahoo_series(sym), f"Yahoo {code}{suf}", tries=2, quiet=True)
        if s:
            series, mkt = s, ("TWSE" if suf == ".TW" else "TPEx")
            src.append("Yahoo")
            break
    series = drop_unclosed(series, what)

    # 官方交叉比對／備援
    offl = None
    if mkt == "TPEx" or (not mkt and code in tpex):
        mkt = "TPEx"
        if code in tpex:
            offl = tpex[code]
            series = merge_official(series, [offl], what)
            src.append("櫃買")
    else:
        off = twse_stock_series(code, months=1 if series else 4)
        if off:
            mkt = "TWSE"
            offl = (off[-1][0], off[-1][1])
            if series:
                series = merge_official(series, off, what)
                src.append("證交所")
            else:
                log("warn", f"{what}：Yahoo 失敗，改用證交所歷史資料")
                series, src = off, ["證交所"]
    # 個股不能比大盤新：收盤後不久執行時，個股已有今天的價、大盤還沒有，會配成「昨天的大盤＋今天的個股」
    if MKT_DAYS and series and series[-1][0] > MKT_DAYS[-1]:
        log("info", f"{what}：大盤資料日是 {MKT_DAYS[-1]}，先不採用個股 {series[-1][0]} 的價格")
        series = [x for x in series if x[0] <= MKT_DAYS[-1]]
    if not series:
        log("error", f"{what}：所有來源都抓不到，沿用上一筆資料")
        return stale(prev_item)
    confirmed = bool(offl and src and src[0] == "Yahoo" and series[-1][0] == offl[0] and series[-1][1] == offl[1])
    if not sane(series, what, confirmed=confirmed):
        return stale(prev_item)

    d = metrics(series)
    d.pop("ma60_prev", None)
    if len(series) < 20 and prev_item:  # 只有官方單日價（例如上櫃備援）：均線沿用上一筆
        for k in ("ma5", "ma20", "ma60", "ret5", "volr"):
            if d.get(k) is None and prev_item.get(k) is not None:
                d[k] = prev_item[k]
        d["maStale"] = True
    d["mkt"], d["src"] = mkt, src
    if len(MKT_DAYS) > 40 and len(series) > 40:
        d["r"] = aligned_returns(series, MKT_DAYS)
    d["vol60"] = rd(score_model.vol60([x[1] for x in series]), 4) if len(series) > 40 else None
    if len(series) >= 5 and all(x[2] for x in series[-5:]):
        d["_v5"], d["_days"] = sum(x[2] for x in series[-5:]), [x[0] for x in series[-5:]]
    if want_eps:
        sym = code + (".TW" if mkt == "TWSE" else ".TWO")
        eps = retry(lambda: yahoo_eps(sym), f"Yahoo {code} EPS", tries=2, quiet=True) if _yf else None
        if eps is None and prev_item:
            eps = prev_item.get("eps")
        d["eps"] = rd(eps)
        d["pe"] = rd(d["price"] / eps, 1) if eps and eps > 0 else None
    return d


def aligned_returns(series, days):
    """依大盤交易日 days 對齊的日報酬；缺日或疑似分割、減資（單日超過 11%）的日子給 None。網頁用它算 beta 與組合風險。"""
    c = {x[0]: x[1] for x in series}
    out = []
    for a, b in zip(days, days[1:]):
        r = c[b] / c[a] - 1 if a in c and b in c else None
        out.append(rd(r, 5) if r is not None and abs(r) <= 0.11 else None)
    return out


def save_bench():
    """0050 近三年收盤（分割已還原、不含息），網頁用來比較「買那天如果改買 0050」。失敗就保留舊檔。"""
    s = retry(lambda: yahoo_series("0050.TW", period="3y"), "0050 比較基準", tries=2)
    s = drop_unclosed(s or [], "0050 比較基準")
    if len(s) < 300:
        return log("warn", "0050 比較基準：資料不足，沿用舊檔")
    with open("bench.json", "w", encoding="utf-8") as f:
        json.dump({"code": "0050", "d": [str(x[0]) for x in s], "p": [rd(x[1]) for x in s]}, f, separators=(",", ":"))


def stale(prev_item):
    if not prev_item:
        return None
    p = dict(prev_item)
    p["stale"] = True
    return p


# ---------- 標的狀態與部位風險（score_model.py） ----------
def twse_dividend_yield(day):
    j = retry(lambda: http_json(f"https://www.twse.com.tw/rwd/zh/afterTrading/BWIBBU_d?date={day:%Y%m%d}&selectType=ALL&response=json"),
              "證交所殖利率", tries=2)
    time.sleep(TWSE_GAP)
    if not j or j.get("stat") != "OK":
        return {}
    c, y = j["fields"].index("證券代號"), j["fields"].index("殖利率(%)")
    return {r[c].strip(): num(r[y]) for r in j["data"]}


def twse_trust_net(days):
    """投信買賣超股數，逐日加總；任何一天抓不到就回傳空（寧可中性也不要算錯）。"""
    tot = {}
    for d in days:
        j = retry(lambda u=d: http_json(f"https://www.twse.com.tw/rwd/zh/fund/T86?date={u:%Y%m%d}&selectType=ALLBUT0999&response=json"),
                  f"證交所投信 {d}", tries=2)
        time.sleep(TWSE_GAP)
        if not j or j.get("stat") != "OK":
            log("info", "投信買賣超資料不齊，沿用上一次的值")
            return {}
        k = j["fields"].index("投信買賣超股數")
        for r in j["data"]:
            tot[r[0].strip()] = tot.get(r[0].strip(), 0) + (num(r[k]) or 0)
    return tot


def revenue_months(day, n=12):
    """day 當天已公布的最近 n 個營收月份（次月 12 日起視為已公布）。"""
    y, m = day.year, day.month
    back = 1 if day.day >= 12 else 2
    out = []
    for i in range(back, back + n):
        k = y * 12 + (m - 1) - i
        out.append(f"{k // 12}{k % 12 + 1:02d}")
    return out[::-1]


def mops_revenue(ym, codes):
    out, got = {}, 0
    for suf in ("_0", "_1"):
        url = f"https://mopsov.twse.com.tw/nas/t21/sii/t21sc03_{int(ym[:4]) - 1911}_{int(ym[4:])}{suf}.html"

        def get(u=url):
            req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0 (zhangsheng-dashboard)"})
            with urllib.request.urlopen(req, timeout=40) as r:
                return r.read().decode("big5", "replace")
        s = retry(get, f"月營收 {ym}{suf}", tries=2)
        time.sleep(3)
        got += bool(s)
        for c, row in re.findall(r"<tr[^>]*>\s*<td[^>]*>\s*(\d{4})\s*</td>(.*?)</tr>", s or "", re.S | re.I):
            if c in codes:
                td = [num(re.sub(r"<[^>]*>|&nbsp;", "", x)) for x in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S | re.I)]
                if len(td) >= 4:
                    out[c] = [td[1], td[3]]
    return out if got == 2 else None


def add_scores(stocks, prev, day):
    """就地加上 risk 與 state；回傳營收快取。評分失敗不影響其他資料。"""
    cache = {k: dict(v) for k, v in (prev.get("rev") or {}).items()}
    listed = [c for c, d in stocks.items() if re.fullmatch(r"[1-9]\d{3}", c) and d.get("mkt") == "TWSE"]
    months = revenue_months(day)
    for ym in months:
        need = [c for c in listed if ym not in cache.get(c, {})]
        if need:
            got = mops_revenue(ym, set(need))
            for c in need if got is not None else []:
                cache.setdefault(c, {})[ym] = got.get(c, [None, None])
    cache = {c: {m: v for m, v in cache[c].items() if m in months} for c in listed if c in cache}
    days = sorted({d for c in listed for d in stocks[c].get("_days", [])})[-5:]
    dy = {}
    for d in ([day] + [x for x in reversed(days) if x < day])[:3] if listed else []:
        dy = twse_dividend_yield(d)  # 當天傍晚前可能還沒公布，往前找最近一天
        if dy:
            break
    net = twse_trust_net(days) if len(days) == 5 else {}
    for c, d in stocks.items():
        v5 = d.pop("_v5", None)
        d.pop("_days", None)
        if d.get("stale"):
            continue
        if d.get("vol60") is not None:
            d["risk"] = score_model.risk(d["vol60"])
        d.pop("state", None)
        if c in listed:
            f = {"dy": dy.get(c), **score_model.revenue_features({m: v for m, v in cache.get(c, {}).items()})}
            if net and v5:
                f["it5"] = d["it5"] = rd(net.get(c, 0) / v5, 5)
            else:  # 投信資料還沒公布：沿用上一次的值，避免分數無故跳動
                f["it5"] = d["it5"] = (prev.get("stocks", {}).get(c) or {}).get("it5")
            s, parts = score_model.state(f)
            if s is not None:
                d["state"], d["stateParts"] = s, parts
    return cache


def keep_previous(prev, as_of, today, event):
    """遲到的排程、休市日的定時觸發：資料日沒有變，手上那份又是當天收盤後抓的，就不要覆寫。
    GitHub 排程常晚 5–22 小時才跑，曾把正確的「今日收盤資料」改成「非今日」，還清掉全部量比。
    推送 run-now.txt 或手動勾選 force 時才強制重抓。"""
    return event != "push" and prev.get("status") == "close" and prev.get("asOf") == str(as_of) and as_of != today


def fix_gaps(stocks, prev, days):
    """用前一個交易日的收盤回推今天的漲跌幅。接不起來代表來源少一天，漲跌幅改用回推值，五日與均線先不顯示。"""
    if len(days) < 2 or prev.get("asOf") != str(days[-2]):
        return
    for c, d in stocks.items():
        q = (prev.get("stocks") or {}).get(c) or {}
        if d.get("stale") or q.get("stale") or not q.get("price") or d.get("chg") is None:
            continue
        real = (d["price"] / q["price"] - 1) * 100
        if abs(real) <= 11 and abs(real - d["chg"]) > 0.06:
            log("error", f"{c}：漲跌幅 {d['chg']}% 和前一日收盤接不起來，改用 {real:.2f}%，五日與均線先不顯示")
            d["chg"], d["gap"] = rd(real), True
            for k in ("ret5", "ma5", "ma20", "ma60", "volr"):
                d[k] = None


def main():
    try:
        prev = json.load(open("data.json", encoding="utf-8"))
    except Exception:  # noqa: BLE001
        prev = {}
    prev_stocks = prev.get("stocks", {})

    market = fetch_market(prev)
    if market.get("date") and not market.get("stale") and keep_previous(
            prev, dt.date.fromisoformat(market["date"]), TODAY, os.environ.get("EVENT", "push")):
        print("資料日沒有變，保留", prev["asOf"], "收盤後那份，不覆寫")
        return
    tpex = tpex_today()
    hold, hsrc = holding_codes()
    codes = list(dict.fromkeys(WATCH + list(hold)))
    stocks, fresh = {}, 0
    for code in codes:
        d = fetch_code(code, prev_stocks.get(code), tpex, want_eps=code in WATCH)
        if d:
            stocks[code] = d
            fresh += 0 if d.get("stale") else 1

    if market.get("stale") and fresh == 0:
        sys.exit("大盤與個股全部抓取失敗，保留原本的 data.json")
    if not market:
        sys.exit("沒有任何大盤資料，保留原本的 data.json")

    as_of = dt.date.fromisoformat(market["date"]) if market.get("date") else None
    if as_of == TODAY and NOW.time() >= CLOSE_TIME:
        status, text = "close", "今日收盤資料"
    elif as_of == TODAY:
        status, text = "intraday", "盤中，非收盤價"
    else:
        status, text = "prev", f"最近交易日收盤 {as_of:%m/%d}（今天休市或官方尚未公布）" if as_of else "資料日不明"
    fix_gaps(stocks, prev, MKT_DAYS)
    old = [c for c, d in stocks.items() if d.get("stale") or (as_of and d.get("date") and d["date"] < str(as_of))]
    if old:
        log("warn", f"以下代碼不是最新收盤：{', '.join(old)}")

    try:
        rev = add_scores(stocks, prev, as_of or TODAY)
    except Exception as e:  # noqa: BLE001
        log("warn", f"標的狀態計算失敗，本次不顯示分數（{repr(e)[:120]}）")
        rev = prev.get("rev") or {}
        for d in stocks.values():
            for k in ("_v5", "_days"):
                d.pop(k, None)

    out = {"asOf": str(as_of) if as_of else prev.get("asOf"),
           "generated": NOW.isoformat(timespec="minutes"),
           "status": status, "statusText": text,
           "holdingsSource": hsrc,
           "market": market, "stocks": stocks, "rev": rev,
           "summary": {"codes": len(codes), "fresh": fresh, "stale": len(old)},
           "log": LOG[-40:]}
    try:
        save_bench()
    except Exception as e:  # noqa: BLE001
        print("bench 失敗", repr(e)[:160])
    txt = json.dumps(out, ensure_ascii=False, indent=1)
    txt = re.sub(r'("r": )\[([^\]]*)\]', lambda m: m[1] + "[" + re.sub(r"\s+", "", m[2]) + "]", txt)  # 報酬序列壓成一行
    with open("data.json", "w", encoding="utf-8") as f:
        f.write(txt)
    print("ok", out["asOf"], status, f"{fresh}/{len(codes)} fresh")


if __name__ == "__main__":
    main()
