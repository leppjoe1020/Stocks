"""全市場清單：上市＋上櫃的普通股與 ETF，給網頁「搜尋標的」與試算用。
輸出 universe.json，每檔一行：[代號, 名稱, 市場 T上市/O上櫃, 收盤, 漲跌%, beta, 個別波動(日,%), 差的情況%, 風險, 近20日均成交額(百萬)]
- 來源：證交所每日收盤行情、櫃買中心每日收盤行情（官方）。漲跌以官方「漲跌價差」計，除權息日不會被算成下跌。
- 近 61 個交易日的歷史放在 .market-cache/（GitHub Actions 快取）；快取不見也沒關係：每天只需抓到當天，beta 等沿用上一份，歷史分次補齊。
用法：python universe.py
"""
import datetime as dt
import gzip
import json
import math
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

import score_model

T, O = "https://www.twse.com.tw/rwd/zh/", "https://www.tpex.org.tw/www/zh-tw/"
KEEP = re.compile(r"^([1-9]\d{3}|00\d{2,4}[A-Z]?)$")  # 普通股 4 碼、ETF 00 開頭
CACHE, DAYS, GAP = ".market-cache/hist.json.gz", 61, 2.0
NOW = dt.datetime.now(ZoneInfo("Asia/Taipei"))
T0, BUDGET = time.time(), 10 * 60
_last = [0.0]


def get(url, tries=4):
    for i in range(tries):
        time.sleep(max(0, GAP - (time.time() - _last[0])))
        _last[0] = time.time()
        try:
            rq = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (zhangsheng-dashboard)", "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(rq, timeout=60) as r:
                b = r.read()
                return json.loads(gzip.decompress(b) if r.headers.get("Content-Encoding") == "gzip" else b)
        except Exception as e:  # noqa: BLE001
            print("retry", i, url[-60:], repr(e)[:100], flush=True)
            time.sleep(8 * (i + 1))
    return None


def num(s):
    try:
        x = float(re.sub(r"<[^>]*>", "", str(s)).replace(",", "").replace("+", "").strip())
        return x if math.isfinite(x) else None
    except ValueError:
        return None


def calendar():
    """近四個月交易日與加權指數。"""
    out, y, m = {}, NOW.year, NOW.month
    for _ in range(5):
        j = get(f"{T}afterTrading/FMTQIK?date={y}{m:02d}01&response=json")
        for r in (j or {}).get("data") or []:
            a, b, c = re.findall(r"\d+", r[0])
            out[f"{int(a) + 1911}-{b}-{c}"] = num(r[4])
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return out


def day(d):
    """單日全市場：{代號: [名稱, 市場, 收盤, 日報酬, 成交額]}；任一市場缺資料回 None。"""
    out = {}
    j = get(f"{T}afterTrading/MI_INDEX?date={d.replace('-', '')}&type=ALLBUT0999&response=json")
    t = [t for t in (j or {}).get("tables", []) if "每日收盤行情" in (t.get("title") or "")]
    if not t:
        return None
    for r in t[0]["data"]:
        c, p, ch = r[0].strip(), num(r[8]), num(r[10])
        if KEEP.match(c) and p:
            sg = re.sub(r"<[^>]*>", "", r[9]).strip()
            ret = None if ch is None or "X" in sg.upper() else (-ch if "-" in sg else ch) / (p + (ch if "-" in sg else -ch))
            out[c] = [r[1].strip(), "T", p, ret, num(r[4]) or 0]
    j = get(f"{O}afterTrading/otc?date={urllib.parse.quote(d.replace('-', '/'), safe='')}&type=EW&response=json")
    n = 0
    for tb in (j or {}).get("tables") or []:
        f = [re.sub(r"\s|<[^>]*>", "", x) for x in tb.get("fields", [])]
        if not tb.get("data") or "收盤" not in f:
            continue
        k = [f.index(x) for x in ("代號", "名稱", "收盤", "漲跌", "成交金額(元)")]
        for r in tb["data"]:
            c, p, ch = r[k[0]].strip(), num(r[k[2]]), num(r[k[3]])
            if KEEP.match(c) and p:
                n += 1
                out.setdefault(c, [r[k[1]].strip(), "O", p, None if ch is None or p - ch <= 0 else ch / (p - ch), num(r[k[4]]) or 0])
    return out if n > 300 else None


def cov(a, b):
    x, y = sum(a) / len(a), sum(b) / len(b)
    return sum((i - x) * (j - y) for i, j in zip(a, b)) / (len(a) - 1)


def rd(x, n):
    return None if x is None or not math.isfinite(x) else round(x, n)


def build(hist, idx, prev=None):
    """prev：上一份 universe.json 的 {代號: 列}。歷史天數不足時，beta、波動、成交額沿用上一份，只更新價格。"""
    prev = prev or {}
    ds = sorted(hist)[-DAYS:]
    last = ds[-1]
    mret = {b: idx[b] / idx[a] - 1 for a, b in zip(sorted(idx), sorted(idx)[1:])}
    rows = []
    for c, (name, mk, px, ret, _) in sorted(hist[last].items()):
        pts = [(hist[d][c][3], mret[d]) for d in ds[1:] if c in hist[d] and hist[d][c][3] is not None and abs(hist[d][c][3]) <= .11 and d in mret]
        beta = idio = w10 = lv = None
        if len(pts) >= 40:
            a, m = [x[0] for x in pts], [x[1] for x in pts]
            beta = cov(a, m) / cov(m, m)
            idio = math.sqrt(max(0, cov(a, a) - beta ** 2 * cov(m, m))) * 100
            rk = score_model.risk(math.sqrt(cov(a, a) * 245))
            w10, lv = rk["w10"], rk["lv"]
        elif c in prev:
            beta, idio, w10, lv = prev[c][5:9]
        val = [hist[d][c][4] if c in hist[d] else 0 for d in ds[-20:]]
        avg = rd(sum(val) / len(val) / 1e6, 1) if len(val) == 20 or c not in prev else prev[c][9]
        rows.append([c, name, mk, px, rd(ret * 100, 2) if ret is not None else None, rd(beta, 2), rd(idio, 2), w10, lv, avg])
    return {"asOf": last, "generated": NOW.isoformat(timespec="minutes"), "rows": rows}


def main():
    try:
        hist = json.load(gzip.open(CACHE, "rt", encoding="utf-8"))
    except Exception:  # noqa: BLE001
        hist = {}
    idx = calendar()
    if len(idx) < DAYS:
        sys.exit("交易日曆不足，保留舊檔")
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)

    def keep():
        with gzip.open(CACHE, "wt", encoding="utf-8") as f:
            json.dump(hist, f, ensure_ascii=False, separators=(",", ":"))

    for d in sorted(idx, reverse=True)[:DAYS]:  # 由新到舊；每抓一天就存，時間到先停，下次從快取接著抓
        if d not in hist and time.time() - T0 < BUDGET:
            x = day(d)
            print(d, len(x) if x else "尚無資料", flush=True)
            if x:
                hist[d] = x
                keep()
    hist = {d: hist[d] for d in sorted(hist)[-DAYS:]}
    if not hist:
        sys.exit("今天一天都沒抓到，保留舊檔")
    try:
        prev = json.load(open("universe.json", encoding="utf-8"))
    except Exception:  # noqa: BLE001
        prev = {}
    if max(hist) < prev.get("asOf", ""):
        sys.exit("抓到的資料比現有的舊，保留舊檔")
    print(f"歷史 {len(hist)}/{DAYS} 天" + ("，不足的部分沿用上一份" if len(hist) < 45 else ""))
    keep()
    out = build(hist, idx, {x[0]: x for x in prev.get("rows", [])})
    if len(out["rows"]) < 1500:
        sys.exit(f"只有 {len(out['rows'])} 檔，疑似來源異常，保留舊檔")
    j = lambda x: json.dumps(x, ensure_ascii=False, separators=(",", ":"))
    with open("universe.json", "w", encoding="utf-8") as f:
        f.write('{"asOf":%s,"generated":%s,"rows":[\n%s\n]}\n' % (j(out["asOf"]), j(out["generated"]), ",\n".join(map(j, out["rows"]))))
    print("ok", out["asOf"], len(out["rows"]))


if __name__ == "__main__":
    main()
