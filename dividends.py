"""每檔股票、ETF 的公開股利資料 → dividends.json（近兩年＋還沒除息的）、dividends-hist.json（2016 年起）。
只有公開資料：不讀持股、不用金鑰、不碰 LINE。誰領多少是網頁在使用者自己的裝置上算的（div.js）。

來源（除了標明的一項，全部是官方）
- 除權息日、除息前收盤：證交所「除權除息計算結果表」TWT49U、櫃買中心 exDailyQ
- 個股現金／股票股利、發放日：公開資訊觀測站「除權息公告」t108sb27（含已公告還沒除息的）
- ETF 每單位分配金額、發放日：證交所「ETF 收益分配」etfDiv（上櫃 ETF 沒有發放日來源，留空）
- 日期已定、金額還沒公告的 ETF：證交所「除權除息預告表」TWT48U、櫃買 tpex_exright_prepost
- 董事會已決議、還沒公告除息日（只有上市）：證交所 OpenAPI t187ap45_L。櫃買的同名資料停在 2021 年，不用。
- 上面那幾檔，公司常先講日期、過一陣子才上觀測站：日期取自 Yahoo 股市（唯一的非官方來源，網頁上會標示）
- 分割與面額變更：證交所 TWTCAU、TWTB8U；減資 TWTAUU（只用來判斷填息）；休市日：證交所 holidaySchedule
- 上櫃沒有分割、減資的彙總表：從收盤價與官方漲跌幅反推參考價來認（ref_jumps）
每個來源各自失敗、各自沿用舊資料；src 記下每個來源最後成功的時間，網頁上看得到。

每列：[除息日, 現金(元/股), 配股率(每股配幾股), 發放日, 除息前收盤, 填息天數, 旗標, 股利所屬期間最後月（有才寫）]，日期是 YYYYMMDD 整數，沒有就是 null。
旗標：0 一般、1 日期已定但金額還沒公告、2 交易所的除權息結果表沒有對應紀錄（只有公司公告，例如還沒上市櫃時配的）。
填息天數：null＝還沒填息，-1＝沒有當時的收盤資料。收盤價回到除息前收盤價的第幾個交易日，除息日當天算第 1 天；之後有分割會換算，不計後續配息。

用法：python dividends.py [--force]   （歷史重建見 research/div/build_history.py）
"""
import datetime as dt
import gzip
import html
import json
import math
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

TW = ZoneInfo("Asia/Taipei")
T, O = "https://www.twse.com.tw/rwd/zh/", "https://www.tpex.org.tw/www/zh-tw/"
MOPS = "https://mopsov.twse.com.tw/mops/web/ajax_t108sb27"
KEEP = re.compile(r"^([1-9]\d{3}|00\d{2,4}[A-Z]?)$")  # 和 universe.py 相同：普通股、ETF
CACHE = ".market-cache/hist.json.gz"                  # universe.py 留下的近 61 日全市場收盤
FIRST = 20160101
GAP = 3.0
SOURCES = ("twse", "tpex", "mops", "etf", "pre", "pre_o", "plan", "split", "par", "reduce", "holiday")
_last = [0.0]


# ---------- 共用 ----------
def get(url, data=None, tries=3):
    for i in range(tries):
        time.sleep(max(0, GAP - (time.time() - _last[0])))
        _last[0] = time.time()
        try:
            h = {"User-Agent": "Mozilla/5.0 (zhangsheng-dashboard)", "Accept-Encoding": "gzip"}
            rq = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode() if data else None, headers=h)
            with urllib.request.urlopen(rq, timeout=80) as r:
                b = r.read()
            return (gzip.decompress(b) if b[:2] == b"\x1f\x8b" else b).decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001
            print("retry", i, url[-70:], repr(e)[:100], flush=True)
            time.sleep(6 * (i + 1))
    return None


def clean(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]*>", " ", str(s if s is not None else "")))).strip()


def num(s):
    try:
        x = float(clean(s).replace(",", ""))
        return x if math.isfinite(x) else None
    except ValueError:
        return None


def ymd(s):
    """'115/07/28'、'115年07月28日'、'1150728' → 20260728；其他 → None"""
    m = re.match(r"^\s*(\d{2,3})\D*?(\d{2})\D*?(\d{2})\D*$", clean(s))
    if not m:
        return None
    y, mo, d = int(m[1]) + 1911, int(m[2]), int(m[3])
    try:
        dt.date(y, mo, d)
    except ValueError:
        return None
    return y * 10000 + mo * 100 + d


def D(n):
    return dt.date(n // 10000, n // 100 % 100, n % 100)


def rd(x, n=6):
    return None if x is None else round(x, n)


# ---------- 解析（輸入都是原始回應的文字，測試與歷史重建共用） ----------
def table(txt, need):
    """證交所／櫃買 JSON 表格 → (欄位, 資料)。格式不對就丟例外，由呼叫端當作這個來源失敗。"""
    j = json.loads(txt)
    t = j if "fields" in j else (j.get("tables") or [{}])[0]
    f = [clean(x).replace(" ", "") for x in t.get("fields", [])]
    for n in need:
        if n not in f:
            raise ValueError(f"欄位變了：找不到 {n}")
    return f, t.get("data") or []


def p_twse_ex(txt):
    """{(代號, 除息日): (除息前收盤, 權/息, 權值+息值)}"""
    f, data = table(txt, ["資料日期", "股票代號", "除權息前收盤價", "權/息", "權值+息值"])
    k = [f.index(x) for x in ("資料日期", "股票代號", "除權息前收盤價", "權/息", "權值+息值")]
    return {(clean(r[k[1]]), ymd(r[k[0]])): (num(r[k[2]]), clean(r[k[3]]), num(r[k[4]]), None, None) for r in data if KEEP.match(clean(r[k[1]]))}


def p_tpex_ex(txt):
    f, data = table(txt, ["除權息日期", "代號", "除權息前收盤價", "權/息", "現金股利", "每仟股無償配股"])
    k = [f.index(x) for x in ("除權息日期", "代號", "除權息前收盤價", "權/息", "權值+息值", "現金股利", "每仟股無償配股")]
    return {(clean(r[k[1]]), ymd(r[k[0]])): (num(r[k[2]]), clean(r[k[3]]).replace("除", ""), num(r[k[4]]), num(r[k[5]]) or 0, (num(r[k[6]]) or 0) / 1000)
            for r in data if KEEP.match(clean(r[k[1]]))}


PERIOD = [("第1季", 3), ("第2季", 6), ("第3季", 9), ("第4季", 12), ("前半", 6), ("上半", 6), ("後半", 12), ("下半", 12)]


def period_end(year, text):
    """股利所屬期間的最後一個月（YYYYMM），用來判斷董事會決議的那筆是不是已經公告過除息日。"""
    m = re.search(r"\d{2,3}", str(year or ""))
    if not m:
        return None
    y = int(m[0]) + 1911
    for k, mo in PERIOD:
        if k in text:
            return y * 100 + mo
    m = re.search(r"(\d{1,2})月", text)
    return y * 100 + (int(m[1]) if m and 1 <= int(m[1]) <= 12 else 12)


def p_mops(txt):
    """公開資訊觀測站除權息公告。欄位順序照表頭檢查，變了就丟例外，寧可沿用舊資料。"""
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", txt, re.S | re.I)
    cells = [[clean(x) for x in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", r, re.S | re.I)] for r in rows]
    head = [c for c in cells if c and c[0].startswith("盈餘轉增資")]
    if not head:
        if "查無符合條件之資料" in txt:
            return []
        raise ValueError("除權息公告看不懂（表頭變了，或被擋下來）")   # 不能當成「沒有公告」，否則會把已公告的刪掉
    if not ("除權" in head[0][2] and "除息" in head[0][6] and "發放日" in head[0][7]):
        raise ValueError("除權息公告的欄位順序變了")
    out = []
    for c in cells:
        if len(c) not in (18, 19) or not KEEP.match(c[0]):   # 107 年以前沒有「參加分派總股數」那一欄
            continue
        par = num(re.sub(r"[^\d.]", "", c[-1])) or 10.0
        cash = (num(c[7]) or 0) + (num(c[8]) or 0)
        ratio = ((num(c[4]) or 0) + (num(c[5]) or 0)) / par
        out.append({"c": c[0], "cash": cash, "exc": ymd(c[10]), "pay": ymd(c[11]), "ratio": ratio, "exs": ymd(c[6]),
                    "per": period_end(c[2], c[2]) if c[2] and c[2] != "不適用" else None, "ann": (ymd(c[-3]) or 0, c[-2]), "par": par})
    return out


def p_etf(txt):
    """{(代號, 除息日): (現金, 發放日)}"""
    f, data = table(txt, ["證券代號", "除息交易日", "收益分配發放日"])
    a = next(i for i, x in enumerate(f) if x.startswith("收益分配金額"))
    k = [f.index(x) for x in ("證券代號", "除息交易日", "收益分配發放日")]
    return {(clean(r[k[0]]), ymd(r[k[1]])): (num(r[a]), ymd(r[k[2]])) for r in data if KEEP.match(clean(r[k[0]])) and ymd(r[k[1]])}


def p_pre(txt):
    """預告表 {(代號, 除息日): 現金或 None（待公告）}；只取有除息的。"""
    f, data = table(txt, ["除權除息日期", "股票代號", "除權息", "現金股利"])
    k = [f.index(x) for x in ("除權除息日期", "股票代號", "除權息", "現金股利")]
    out = {}
    for r in data:
        c, d = clean(r[k[1]]), ymd(r[k[0]])
        if KEEP.match(c) and d and "息" in clean(r[k[2]]):
            x = num(r[k[3]])
            out[(c, d)] = x if x else None
    return out


def p_plan(txt):
    """上市公司股利分派情形 → {代號: [[期間最後月, 決議日, 現金, 配股率], …]}（同一期只留最後一次決議）"""
    out = {}
    for r in json.loads(txt):
        c, pe, day = clean(r["公司代號"]), period_end(r["股利年度"], clean(r["股利所屬年(季)度"])), ymd(r["董事會（擬議）股利分派日"])
        if not (KEEP.match(c) and pe and day):
            continue
        s = lambda pat: sum(num(v) or 0 for k, v in r.items() if re.search(pat, k))  # noqa: E731
        cash, stock = s(r"發放之現金\(元|分配之現金股利\(元"), s(r"轉增資配股\(元")
        old = out.setdefault(c, {}).get(pe)
        if not old or day >= old[1]:
            out[c][pe] = [pe, day, rd(cash), rd(stock / 10)]
    return {c: [v[k] for k in sorted(v)] for c, v in out.items()}


def p_split(txt):
    """分割／面額變更 → {代號: [[恢復買賣日, 1 股變幾股]]}。比例由停止買賣前收盤 ÷ 恢復參考價反推，接近整數就取整數。"""
    f, data = table(txt, ["停止買賣前收盤價格", "恢復買賣參考價"])
    a, b = f.index("停止買賣前收盤價格"), f.index("恢復買賣參考價")
    out = {}
    for r in data:
        c, d, x, y = clean(r[1]), ymd(r[0]), num(r[a]), num(r[b])
        if not (KEEP.match(c) and d and x and y):
            continue
        k = x / y
        n = round(k) if k >= 1 else 1 / round(1 / k)
        out.setdefault(c, []).append([d, rd(n if abs(k / n - 1) < .01 else k, 8)])
    return out


def p_reduce(txt):
    """減資 → {代號: [[恢復買賣日, 停止前收盤 ÷ 恢復參考價]]}。只用來把減資後的股價換回同一個基準看有沒有填息，不拿來換算股數。"""
    f, data = table(txt, ["停止買賣前收盤價格", "恢復買賣參考價"])
    a, b, out = f.index("停止買賣前收盤價格"), f.index("恢復買賣參考價"), {}
    for r in data:
        c, d, x, y = clean(r[1]), ymd(r[0]), num(r[a]), num(r[b])
        if KEEP.match(c) and d and x and y:
            out.setdefault(c, []).append([d, rd(x / y, 6)])
    return out


def ref_jumps(days, skip):
    """上櫃沒有分割、減資的彙總表，用「前一次收盤 ÷ 當天參考價」認；參考價＝收盤 ÷ (1＋官方漲跌幅)。
    平常這個比值是 1；很久沒成交的會差幾個百分點，所以門檻放寬。除權息日本來就會調整參考價，由 skip 排除。
    大很多＝面額變更或分割（要換算股數）；小一成以上＝減資（只拿來把股價換回同一個基準）。
    days：{日期: {代號: (收盤, 官方漲跌幅或 None)}}；除權息日漲跌幅是 None，但收盤仍要記，隔天才不會誤判。"""
    split, red, last = {}, {}, {}
    for d in sorted(days):
        for c, (px, ret) in days[d].items():
            if not px:
                continue
            if c in last and ret is not None and (c, d) not in skip:
                k = last[c] * (1 + ret) / px
                n = round(k * 2) / 2                   # 面額 10→1、10→5、10→4 分別是 10、2、2.5 倍
                if k > 1.4 and abs(k / n - 1) < .005:
                    split.setdefault(c, []).append([d, int(n) if n == int(n) else n])
                elif k < .9:
                    red.setdefault(c, []).append([d, rd(k)])
            last[c] = px
    return split, red


def join(a, *more):
    """合併 {代號: [[日期, 比例], …]}：前面的優先，同一檔 10 天內的視為同一件事。"""
    out = {c: list(v) for c, v in a.items()}
    for b in more:
        for c, v in b.items():
            for d, k in v:
                if all(abs((D(d) - D(x[0])).days) > 10 for x in out.get(c, [])):
                    out.setdefault(c, []).append([d, k])
    return {c: sorted(v) for c, v in sorted(out.items()) if v}


def p_prepost(txt):
    """櫃買預告（OpenAPI）→ 和 p_pre 相同格式"""
    out = {}
    for r in json.loads(txt):
        c, d = clean(r.get("SecuritiesCompanyCode")), ymd(r.get("ExRrightsExDividendDate"))
        if KEEP.match(c) and d and "息" in clean(r.get("ExRrightsExDividend")):
            out[(c, d)] = num(r.get("CashDividend")) or None
    return out


def p_holiday(txt):
    """開休市日期表 → 平日休市的日期（不含「開始交易」「最後交易」這類照常開盤的說明列）。"""
    j = json.loads(txt)
    out = []
    for r in j.get("data") or []:
        m = re.match(r"^(\d{4})-(\d\d)-(\d\d)$", clean(r[0]))
        if m and not re.search(r"開始交易|最後交易", clean(r[1])) and dt.date(int(m[1]), int(m[2]), int(m[3])).weekday() < 5:
            out.append(int(m[1] + m[2] + m[3]))
    return out


# ---------- 交易日曆：平日扣掉休市日，加上補行交易的週六 ----------
def count_days(a, b, cal):
    """a 到 b（含頭尾）有幾個交易日。"""
    x, y = D(a), D(b)
    n = sum((x + dt.timedelta(i)).weekday() < 5 for i in range((y - x).days + 1))
    return n - sum(a <= d <= b for d in cal["closed"]) + sum(a <= d <= b for d in cal["extra"])


def merge_cal(cal, days, future):
    """days：實際有收盤資料的日子（可推出颱風假）；future：官方公布的休市日，只用在還沒發生的日子。"""
    closed, extra = set(cal.get("closed", [])), set(cal.get("extra", []))
    if days:
        a, b, have = min(days), max(days), set(days)
        closed = {d for d in closed if not a <= d <= b}
        d = D(a)
        while d <= D(b):
            n = d.year * 10000 + d.month * 100 + d.day
            if d.weekday() < 5 and n not in have:
                closed.add(n)
            if d.weekday() >= 5 and n in have:
                extra.add(n)
            d += dt.timedelta(1)
        closed |= {d for d in future if d > b}
    else:
        closed |= set(future)
    return {"closed": sorted(closed), "extra": sorted(extra)}


# ---------- 合併 ----------
def adj(splits, c, ex, day):
    """除息日 ex 之後到 day 為止，1 股變成幾股。"""
    k = 1.0
    for d, r in splits.get(c, []):
        if ex < d <= day:
            k *= r
    return k


def combine(ex, mops, etf, pre, today):
    """官方結果表＋公司公告＋ETF 分配 → {代號: {除息日: 列}}。
    同時回傳對帳：交易所的結果表和公司（基金）公告是兩個獨立來源，兩邊都有的逐筆比金額。"""
    out, diff, seen = {}, [], [0]

    def row(c, d):
        return out.setdefault(c, {}).setdefault(d, [d, 0.0, 0.0, None, None, None, 2])

    # 同一檔同一除息日有多筆公告（更正）時，後公告的蓋前面的；一年多期同日除息的要相加，所以用期間當鍵
    cash, stock, period = {}, {}, {}
    for m in sorted(mops, key=lambda m: m["ann"]):
        if m["cash"] and m["exc"]:
            cash.setdefault((m["c"], m["exc"]), {})[m["per"]] = (m["cash"], m["pay"])
            period[(m["c"], m["exc"])] = m["per"]
        if m["ratio"] and m["exs"]:
            stock.setdefault((m["c"], m["exs"]), {})[m["per"]] = m["ratio"]
            period[(m["c"], m["exs"])] = m["per"]
    for (c, d), v in cash.items():
        r = row(c, d)
        r[1], r[3] = rd(sum(x[0] for x in v.values())), max((x[1] for x in v.values() if x[1]), default=None)
    for (c, d), v in stock.items():
        row(c, d)[2] = rd(sum(v.values()))
    for (c, d), per in period.items():
        if per and c in out and d in out[c]:
            out[c][d].append(per)
    for (c, d), (amt, pay) in etf.items():
        r = row(c, d)
        r[1], r[3] = rd(amt) if amt else (None if d >= today else 0.0), pay
    for (c, d), amt in pre.items():
        if d >= today:
            r = row(c, d)
            if not r[1]:
                r[1] = rd(amt) if amt else None
    for (c, d), (before, kind, tot, tc, ts) in ex.items():
        known = d in out.get(c, {})
        if not known and not ts and (tc is None and kind != "息" or not tc and "息" not in kind):
            continue                                   # 只有「權」：現金增資，不是股利。「權息」沒有公司公告：現金和配股分不開，寧可不收
        r = row(c, d)
        r[4], r[6] = before, 0
        val = tc if tc is not None else tot if kind == "息" else None   # 櫃買直接有現金股利；證交所只有權值＋息值，純除息時才等於現金
        if not known:
            r[1], r[2] = rd(val), rd(ts or 0)
        elif val is not None:
            if val and not r[1]:
                r[1] = rd(val)                         # 公告漏填金額
            else:
                seen[0] += 1
                if abs(val - r[1]) > 1e-3:
                    diff.append((c, d, r[1], val))
                    if c.startswith("00"):
                        r[1] = rd(val)                 # 外幣計價 ETF：公告寫台幣，結果表和股價同一個幣別
    for c in list(out):
        for d, r in list(out[c].items()):
            if r[1] is None:
                r[6] = 1
            elif not r[1] and not r[2]:
                del out[c][d]
            elif d >= today and r[6] == 2:
                r[6] = 0                               # 還沒除息，本來就不會在結果表裡
        if not out[c]:
            del out[c]
    return out, diff, seen[0]


def fill_days(rows, closes, splits, cal):
    """closes：{日期: {代號: 收盤}}，由舊到新逐日看。已經填息的不重算。"""
    todo = {}
    for c, v in rows.items():
        for r in v.values():
            if r[4] and r[5] is None:
                todo.setdefault(c, []).append(r)
    for d in sorted(closes):
        px = closes[d]
        for c in [c for c in todo if c in px]:
            for r in todo[c][:]:
                if d >= r[0] and px[c] * adj(splits, c, r[0], d) >= r[4] - 1e-6:
                    r[5] = count_days(r[0], d, cal)
                    todo[c].remove(r)


def name_period(mops, plan):
    """公告的所屬期間寫「不適用」時（2026 年有 3 筆），用金額對回董事會決議的那一期；對不到就留空。就地修改。"""
    for m in mops:
        if m["per"] is None and m["cash"]:
            hit = [p for p in plan.get(m["c"], []) if p[1] <= m["ann"][0] and p[2] and abs(p[2] / m["cash"] - 1) < .01]
            if hit:
                m["per"] = hit[-1][0]


def pending_plans(plan, mops, today):
    """董事會決議了、但還沒有除息公告的：期間比「已公告除息」的最後一期還新，而且一年內決議。
    決議不配發（0 元）的，只有去年同一期配過才留，網頁要靠它把那筆推估拿掉。mops 要含去年與今年。"""
    seen, paid = {}, set()
    for m in mops:
        if m["per"]:
            seen[m["c"]] = max(seen.get(m["c"], 0), m["per"])
            paid.add((m["c"], m["per"]))
    limit = int(f"{D(today) - dt.timedelta(330):%Y%m%d}")
    out = {}
    for c, v in plan.items():
        x = [[p[1], p[2], p[3], p[0]] for p in v if p[0] > seen.get(c, 0) and p[1] >= limit and (p[2] or p[3] or (c, p[0] - 100) in paid)]
        if x:
            out[c] = x
    return out


def p_yahoo(txt):
    """Yahoo 股市的股利頁 → [(除息日, 現金, 發放日)]"""
    i = txt.find('"dividends":[')
    n = lambda s: int(s[:10].replace("-", "")) if s else None  # noqa: E731
    out = []
    for r in json.JSONDecoder().raw_decode(txt[i + 12:])[0] if i >= 0 else []:
        e = r.get("exDividend") or {}
        if e.get("date") and num(e.get("cash")):
            out.append((n(e["date"]), num(e["cash"]), n(e.get("cashPayDate"))))
    return out


def add_dates(plans, prev, today, first=(), cap=60, fetch=None):
    """替已決議、還沒正式公告的補上公司先講的日期。金額要相同才採用；查不到就維持沒有日期。"""
    want = [c for c, v in plans.items() if any(p[1] for p in v)]
    want = sorted(want, key=lambda c: (c not in first, c))[:cap]
    for c in want:
        got = []
        for suf in (".TW", ".TWO"):
            t = (fetch or get)(f"https://tw.stock.yahoo.com/quote/{c}{suf}/dividend")
            got = p_yahoo(t) if t else []
            if got:
                break
        for p in plans[c]:
            hit = [g for g in got if g[0] > today and p[1] and abs(g[1] - p[1]) < .006]
            old = [q for q in prev.get(c, []) if q[:4] == p[:4] and len(q) > 4 and q[4] > today]
            if hit:
                p += [hit[0][0], hit[0][2]]
            elif old and not got:
                p += old[0][4:]


# ---------- 輸出 ----------
def dumps(o):
    return json.dumps(o, ensure_ascii=False, separators=(",", ":"))


def tidy(r):
    return [int(x) if isinstance(x, float) and x == int(x) else x for x in r]


def render(head, rows):
    """一檔一行：每天只有少數幾行會變，git 才不會越長越胖。"""
    body = ",\n".join(f"{dumps(c)}:{dumps([tidy(rows[c][d]) for d in sorted(rows[c], reverse=True)])}" for c in sorted(rows) if rows[c])
    return "{" + ",\n".join(f"{dumps(k)}:{dumps(v)}" for k, v in head.items()) + ',\n"rows":{\n' + body + "\n}}\n"


def load(path):
    """沒有檔案回傳空的；檔案壞掉就直接停，不能當成「沒有歷史」往下寫。"""
    if not os.path.exists(path):
        return {"rows": {}}
    with open(path, encoding="utf-8") as f:
        j = json.load(f)
    j["rows"] = {c: {r[0]: list(r) for r in v} for c, v in j["rows"].items()}
    return j


def put(path, txt, force=False):
    """除了更新時間以外都一樣，就不寫（連假不會每天多一個 commit）。回傳有沒有寫。"""
    body = lambda t: [x for x in t.split("\n") if not x.startswith(('"generated":', '"src":'))]  # noqa: E731
    if os.path.exists(path) and not force:
        with open(path, encoding="utf-8") as f:
            if body(f.read()) == body(txt):
                return False
    with open(path, "w", encoding="utf-8") as f:
        f.write(txt)
    return True


def save(all_rows, meta, today, touch=False):
    """近兩年的放 dividends.json（每次開網頁都要讀），更早的放 dividends-hist.json（進股利頁才讀）。
    touch：內容沒變也要寫，用在「上次確認」已經太久的時候。"""
    cut = (today // 10000 - 2) * 10000 + 1001  # 去年 1 月入帳的，除息日在前年第四季
    a = put("dividends.json", render({"_說明": "公開的股利資料，由 dividends.py 產生；欄位見該檔開頭", **meta, "from": cut},
                                     {c: {d: r for d, r in v.items() if d >= cut} for c, v in all_rows.items()}), touch)
    b = put("dividends-hist.json", render({"to": cut}, {c: {d: r[:7] for d, r in v.items() if d < cut} for c, v in all_rows.items()}))
    return a, b


def refresh(prev, fresh, ok, first, today):
    """用這次抓到的更新舊資料。來源抓成功，才會把「之前公告、現在不見了」的未除息項目拿掉（延期或取消）。"""
    rows = {c: {d: list(r) for d, r in v.items()} for c, v in prev.items()}
    for c, v in rows.items():
        etf = c.startswith("00")
        for d in [d for d in v if d >= today and d not in fresh.get(c, {})]:
            if (ok["etf"] and ok["pre"] and ok["pre_o"]) if etf else ok["mops"]:
                del v[d]
    for c, v in fresh.items():
        for d, r in v.items():
            if d < first:
                continue
            o = rows.setdefault(c, {}).get(d)
            if o:                                      # 這次沒抓到的欄位沿用上一次
                r = [d, r[1] if r[1] is not None else o[1], r[2] or o[2], r[3] or o[3], r[4] or o[4], o[5], min(r[6], o[6]) if r[1] is not None else r[6]] + (r[7:] or o[7:])
            rows[c][d] = r
    return {c: v for c, v in rows.items() if v}


def fresh_enough(src, now):
    """最近一次 18:00 以後已經全部抓成功，就不重抓：daily-update 遲到的排程一天會跑好幾次。"""
    line = now.replace(hour=18, minute=0, second=0, microsecond=0)
    line -= dt.timedelta(days=now < line)
    return all(k in src and dt.datetime.fromisoformat(src[k]) >= line for k in SOURCES)


def main(now=None, fetch=None, force=False):
    now = now or dt.datetime.now(TW)
    today, y = int(f"{now:%Y%m%d}"), now.year
    roc, stamp = y - 1911, now.isoformat(timespec="minutes")
    prev, hist = load("dividends.json"), load("dividends-hist.json")
    was_src = prev.get("src") or {}
    if fresh_enough(was_src, now) and not force:
        return print("今晚已經更新過，不重抓")
    src, ok, got = {k: v for k, v in was_src.items() if k in SOURCES}, {}, {}

    def pull(key, jobs, parse):
        """一個來源的每一份都成功才算成功；失敗就保留舊資料，時間不更新。"""
        got[key] = None
        try:
            parts = []
            for url, data in jobs:
                t = (fetch or get)(url, data)
                if t is None:
                    raise ValueError("抓不到")
                parts.append(parse(t))
            got[key] = [x for p in parts for x in p] if isinstance(parts[0], list) else {k: v for p in parts for k, v in p.items()}
            ok[key], src[key] = True, stamp
        except Exception as e:  # noqa: BLE001
            ok[key] = False
            print(f"::warning::股利來源 {key} 失敗，沿用 {src.get(key, '（沒有舊資料）')}：{repr(e)[:160]}", flush=True)
        return got[key] if got[key] is not None else {}

    ys = [y] + ([y - 1] if now.month <= 4 else [])     # 收盤快取有 61 天，要涵蓋得到那段的除權息日
    ex = {**pull("twse", [(f"{T}exRight/TWT49U?startDate={a}0101&endDate={a}1231&response=json", None) for a in ys], p_twse_ex),
          **pull("tpex", [(f"{O}bulletin/exDailyQ?startDate={a}%2F01%2F01&endDate={a}%2F12%2F31&response=json", None) for a in ys], p_tpex_ex)}
    form = lambda k, a: dict(encodeURIComponent=1, step=1, firstin=1, off=1, TYPEK=k, year=a, month="", b_date="", e_date="", type="")  # noqa: E731
    # 年度是「公告日」的年度：去年底公告、今年才除息的在去年那份；判斷決議有沒有公告過也要看去年
    mops = pull("mops", [(MOPS, form(k, a)) for a in [roc, roc - 1] + ([roc + 1] if now.month == 12 else []) for k in ("sii", "otc")], p_mops) or []
    etf = pull("etf", [(f"{T}ETF/etfDiv?stkNo=&startDate={y - 1}0101&endDate={y + 1}1231&response=json", None)], p_etf)
    pre = {**pull("pre_o", [("https://www.tpex.org.tw/openapi/v1/tpex_exright_prepost", None)], p_prepost),
           **pull("pre", [(f"{T}exRight/TWT48U?response=json", None)], p_pre)}
    plan = pull("plan", [("https://openapi.twse.com.tw/v1/opendata/t187ap45_L", None)], p_plan)
    official = join(pull("split", [(f"{T}split/TWTCAU?startDate=20160101&endDate={y}1231&response=json", None)], p_split),
                    pull("par", [(f"{T}change/TWTB8U?startDate=20160101&endDate={y}1231&response=json", None)], p_split))
    red = pull("reduce", [(f"{T}reducation/TWTAUU?startDate=20160101&endDate={y}1231&response=json", None)], p_reduce)
    hol = pull("holiday", [(f"{T}holidaySchedule/holidaySchedule?response=json&queryYear={a}", None) for a in (y, y + 1)], p_holiday) or []
    if not any(ok[k] for k in ("twse", "tpex", "mops", "etf")):
        return print("::warning::股利來源全部失敗，保留舊檔（網頁超過 5 天沒更新會自己提醒）")

    try:
        with gzip.open(CACHE, "rt", encoding="utf-8") as f:
            days = {int(d.replace("-", "")): v for d, v in json.load(f).items()}
    except Exception as e:  # noqa: BLE001
        days = {}
        print("::warning::沒有近期收盤快取，這次不更新填息天數", repr(e)[:80])
    closes = {d: {c: x[2] for c, x in v.items()} for d, v in days.items()}
    s2 = r2 = {}
    if ok["tpex"]:                                     # 不知道哪天除權息就不能認，會把除權息誤當減資
        s2, r2 = ref_jumps({d: {c: (x[2], x[3]) for c, x in v.items() if x[1] == "O"} for d, v in days.items()}, ex)
    splits, red = join(official, s2, prev.get("splits") or {}), join(red, r2, prev.get("red") or {})
    cal = merge_cal(prev.get("cal") or {}, sorted(closes), hol)
    name_period(mops, plan)
    fresh, diff, seen = combine(ex, mops, etf, pre, today)
    for x in diff:
        print("對不上", x)
    base = {c: {**hist["rows"].get(c, {}), **prev["rows"].get(c, {})} for c in {**hist["rows"], **prev["rows"]}}
    rows = refresh(base, fresh, ok, FIRST, today)
    fill_days(rows, closes, {c: splits.get(c, []) + red.get(c, []) for c in {**splits, **red}}, cal)
    plans = prev.get("plan") or {}
    if ok["plan"] and ok["mops"]:
        plans = pending_plans(plan, mops, today)
        try:
            with open("alerts.json", encoding="utf-8") as f:
                names = json.load(f)["names"]
            add_dates(plans, prev.get("plan") or {}, today, names, fetch=fetch)
        except Exception as e:  # noqa: BLE001
            print("::warning::補日期失敗", repr(e)[:120])
    n, was = (sum(len(v) for v in x.values()) for x in (rows, base))
    if n < was * .98:
        sys.exit(f"筆數從 {was} 掉到 {n}，疑似來源異常，保留舊檔")
    old = any(k not in was_src or now - dt.datetime.fromisoformat(was_src[k]) > dt.timedelta(days=3) for k in SOURCES if ok[k])
    wrote = save(rows, {"generated": stamp, "asOf": max([prev.get("asOf") or 0, *closes]), "src": src, "cal": cal, "splits": splits, "red": red, "plan": plans}, today, old)
    print("ok" if any(wrote) else "沒有變化，不寫檔", len(rows), "檔", n, "筆，未除息", sum(d >= today for v in rows.values() for d in v),
          "，對帳", seen, "筆，不同", len(diff), "，失敗來源", [k for k in SOURCES if not ok[k]])


if __name__ == "__main__":
    main(force="--force" in sys.argv)
