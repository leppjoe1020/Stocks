"""從官方公開端點抓歷史行情，存成每年一個 parquet。低頻率、單執行緒、失敗會記錄。

用法：python fetch_official.py <kind> <year>
kind：
  twse   證交所每日收盤行情（含本益比；含當時掛牌、後來下市的公司）＋大盤報酬指數＋每月 PB／殖利率
  t86    證交所三大法人買賣超（2012-05 起）
  tpex   櫃買每日收盤行情＋每月本益比
  misc   除權息、減資、面額變更、ETF 分割、下市清單、Yahoo 對照組
  rev    公開資訊觀測站每月營收彙總表（上市、上櫃）
"""
import datetime as dt, gzip, json, os, re, sys, time, urllib.parse, urllib.request
import pandas as pd

KIND, YEAR = sys.argv[1], int(sys.argv[2])
OUT = "research/data"; os.makedirs(OUT, exist_ok=True)
T = "https://www.twse.com.tw/rwd/zh/"; O = "https://www.tpex.org.tw/www/zh-tw/"
GAP = {"twse": 2.0, "t86": 2.0, "tpex": 1.5, "misc": 3.0, "rev": 3.0}[KIND]
_last = [0.0]; LOG = []
TODAY = dt.date(2026, 12, 22)

def log(*a):
    s = " ".join(map(str, a)); LOG.append(s); print(s, flush=True)

def get(url, raw=False, tries=5):
    for i in range(tries):
        w = GAP - (time.time() - _last[0])
        if w > 0: time.sleep(w)
        _last[0] = time.time()
        try:
            rq = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (research; low-rate)", "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(rq, timeout=90) as r:
                b = r.read()
                if r.headers.get("Content-Encoding") == "gzip": b = gzip.decompress(b)
            return b if raw else json.loads(b)
        except Exception as e:  # noqa
            if "404" in repr(e): return None
            log("retry", i, url[-70:], repr(e)[:120]); time.sleep(15 * (i + 1))
    return None

def num(s):
    try: return float(re.sub(r"<[^>]*>", "", str(s)).replace(",", "").replace("+", "").strip())
    except ValueError: return float("nan")

def roc(s):
    y, m, d = re.findall(r"\d+", s); return dt.date(int(y) + 1911, int(m), int(d))

def months():
    return [dt.date(YEAR, m, 1) for m in range(1, 13) if dt.date(YEAR, m, 1) <= TODAY]

def calendar():
    days = {}
    for m in months():
        j = get(f"{T}afterTrading/FMTQIK?date={m:%Y%m%d}&response=json")
        if not j or j.get("stat") != "OK": log("NO FMTQIK", m); continue
        for r in j["data"]: days[roc(r[0])] = num(r[4])
    return days

def save(rows, cols, name):
    df = pd.DataFrame(rows, columns=cols)
    for c in df.columns:
        if df[c].dtype == "float64" and c not in ("vol", "value"): df[c] = df[c].astype("float32")
    df.to_parquet(f"{OUT}/{name}.parquet", compression="zstd", index=False); log("saved", name, len(df))

# 只留：一般股票（4 碼）、ETF（00 開頭）；特別股、受益證券、存託憑證不要
KEEP = re.compile(r"^(\d{4}|00\d{2,4}[A-Z]?)$")

def twse():
    cal = calendar(); rows, names = [], {}
    tr = {}
    for m in months():
        j = get(f"{T}TAIEX/MFI94U?date={m:%Y%m%d}&response=json")
        if j and j.get("stat") == "OK":
            for r in j["data"]: tr[roc(r[0])] = num(r[1])
    save([(d.isoformat(), v, tr.get(d)) for d, v in sorted(cal.items())], ["date", "taiex", "taiex_tr"], f"idx_{YEAR}")
    miss = 0
    for d in sorted(cal):
        j = get(f"{T}afterTrading/MI_INDEX?date={d:%Y%m%d}&type=ALLBUT0999&response=json")
        t = [t for t in (j or {}).get("tables", []) if "每日收盤行情" in (t.get("title") or "")]
        if not t: log("MISS", d, (j or {}).get("stat")); miss += 1; continue
        for r in t[0]["data"]:
            c = r[0].strip()
            if not KEEP.match(c): continue
            sg = re.sub(r"<[^>]*>", "", r[9]).strip(); names[c] = r[1].strip()
            rows.append((int(f"{d:%Y%m%d}"), c, num(r[5]), num(r[6]), num(r[7]), num(r[8]), sg, num(r[10]), num(r[2]), num(r[4]), num(r[15])))
    save(rows, ["d", "c", "o", "h", "l", "p", "sg", "chg", "vol", "value", "pe"], f"px_{YEAR}")
    b = []
    for m in months():   # 每月第一個交易日的 PB／殖利率快照
        ds = [d for d in sorted(cal) if d.month == m.month]
        if not ds: continue
        j = get(f"{T}afterTrading/BWIBBU_d?date={ds[0]:%Y%m%d}&selectType=ALL&response=json")
        if not j or j.get("stat") != "OK": log("NO BWIBBU", ds[0]); continue
        f = j["fields"]; k = [f.index(x) for x in ("證券代號", "本益比", "殖利率(%)", "股價淨值比")]
        b += [(int(f"{ds[0]:%Y%m%d}"), r[k[0]].strip(), num(r[k[1]]), num(r[k[2]]), num(r[k[3]])) for r in j["data"]]
    save(b, ["d", "c", "pe", "dy", "pb"], f"pb_{YEAR}")
    json.dump(names, open(f"{OUT}/names_{YEAR}.json", "w"), ensure_ascii=False)
    log("days", len(cal), "miss", miss)

def t86():
    cal = calendar(); rows = []
    for d in sorted(cal):
        if d < dt.date(2012, 5, 2): continue
        j = get(f"{T}fund/T86?date={d:%Y%m%d}&selectType=ALLBUT0999&response=json")
        if not j or j.get("stat") != "OK": log("MISS", d, (j or {}).get("stat")); continue
        f = j["fields"]
        kf = [i for i, x in enumerate(f) if x in ("外資買賣超股數", "外陸資買賣超股數(不含外資自營商)")][0]
        kt = f.index("投信買賣超股數")
        for r in j["data"]:
            c = r[0].strip()
            if KEEP.match(c): rows.append((int(f"{d:%Y%m%d}"), c, num(r[kf]), num(r[kt])))
    save(rows, ["d", "c", "fi", "it"], f"t86_{YEAR}")

def tpex():
    """櫃買每日收盤（type=EW：不含權證的輕量版）＋每年除權息表＋每月本益比快照。"""
    cal = calendar(); rows = []; pe = []; names = {}
    ds = sorted(cal); firsts = {min(d for d in ds if d.month == m) for m in {d.month for d in ds}}
    if YEAR == 2017: ds = [d for d in ds if d >= dt.date(2017, 1, 1)]
    for d in ds:
        q = urllib.parse.quote(f"{d:%Y/%m/%d}", safe="")
        j = get(f"{O}afterTrading/otc?date={q}&type=EW&response=json")
        t = [x for x in (j or {}).get("tables") or [] if x.get("data")]
        if not t: log("MISS", d); continue
        for tb in t:
            f = [re.sub(r"\s|<[^>]*>", "", x) for x in tb.get("fields", [])]
            if "收盤" not in f: continue
            K = [f.index(x) for x in ("代號", "開盤", "最高", "最低", "收盤", "漲跌", "成交股數", "成交金額(元)")]
            for r in tb["data"]:
                c = r[K[0]].strip()
                if re.match(r"^\d{4}$", c):
                    names[c] = r[f.index("名稱")].strip()
                    rows.append((int(f"{d:%Y%m%d}"), c, *[num(r[k]) for k in K[1:]]))
        if d in firsts:
            j = get(f"{O}afterTrading/peQryDate?date={q}&response=json")
            for r in ((j or {}).get("tables") or [{}])[0].get("data", []):
                pe.append((int(f"{d:%Y%m%d}"), r[0].strip(), num(r[2]), num(r[5]), num(r[6])))
    ex = []
    j = get(f"{O}bulletin/exDailyQ?startDate={YEAR}%2F01%2F01&endDate={YEAR}%2F12%2F31&response=json")
    for tb in (j or {}).get("tables", []):
        f = tb["fields"]; K = [f.index(x) for x in ("除權息日期", "代號", "除權息前收盤價", "減除股利參考價", "權/息")]
        ex += [(int(f"{roc(r[K[0]]):%Y%m%d}"), r[K[1]].strip(), num(r[K[2]]), num(r[K[3]]), r[K[4]]) for r in tb["data"]]
    save(rows, ["d", "c", "o", "h", "l", "p", "chg", "vol", "value"], f"otc_{YEAR}")
    save(pe, ["d", "c", "pe", "dy", "pb"], f"otcpb_{YEAR}"); save(ex, ["d", "c", "before", "ref_div", "kind"], f"otcex_{YEAR}")
    json.dump(names, open(f"{OUT}/otcnames_{YEAR}.json", "w"), ensure_ascii=False)

def misc():
    ex = []
    for y in range(2006, 2027):
        j = get(f"{T}exRight/TWT49U?startDate={y}0101&endDate={y}1231&response=json")
        if not j or j.get("stat") != "OK": log("NO EX", y); continue
        f = j["fields"]; g = lambda r, n: r[f.index(n)] if n in f else None
        for r in j["data"]:
            ex.append((int(f"{roc(g(r,'資料日期')):%Y%m%d}"), g(r, "股票代號").strip(), num(g(r, "除權息前收盤價")), num(g(r, "除權息參考價")),
                       num(g(r, "權值+息值")), g(r, "權/息"), num(g(r, "減除股利參考價")), num(g(r, "息值")) if "息值" in f else float("nan")))
    save(ex, ["d", "c", "before", "ref", "tot", "kind", "ref_div", "cash"], "exright")
    ev = []
    for k, u in {"reduction": "reducation/TWTAUU?startDate=20110101", "par": "change/TWTB8U?startDate=20060101", "split": "split/TWTCAU?startDate=20060101"}.items():
        j = get(f"{T}{u}&endDate=20261222&response=json"); f = j["fields"]
        for r in j["data"]:
            ev.append((k, int(f"{roc(r[0]):%Y%m%d}"), r[1].strip(), num(r[f.index("停止買賣前收盤價格")]), num(r[f.index("恢復買賣參考價")])))
    save(ev, ["kind", "d", "c", "before", "ref"], "events")
    j = get(f"{T}company/suspendListing?response=json")
    save([(int(f"{roc(r[0]):%Y%m%d}"), r[1], r[2]) for r in j["data"]], ["d", "name", "c"], "delisted")
    y = []
    for s in ["0050", "006208", "0056", "2330", "6770", "2303", "2344", "1711", "6155", "1503", "1802", "3037", "2317", "2412", "2603", "1301", "2882", "3008", "2308", "9910"]:
        j = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{s}.TW?period1=1135987200&period2=1798000000&interval=1d&events=div%2Csplits")
        try:
            r = j["chart"]["result"][0]; q = r["indicators"]["quote"][0]; a = r["indicators"]["adjclose"][0]["adjclose"]
            for ts, c, v, ac in zip(r["timestamp"], q["close"], q["volume"], a):
                if c: y.append((int((dt.datetime.fromtimestamp(ts, dt.timezone.utc) + dt.timedelta(hours=8)).strftime("%Y%m%d")), s, c, v or 0, ac))
        except Exception as e: log("YAHOO", s, repr(e)[:100])  # noqa
    save(y, ["d", "c", "close", "vol", "adj"], "yahoo")

def rev():
    rows = []
    for m in [x.month for x in months()]:
        r0 = YEAR - 1911
        for mk in (["sii", "otc"] if YEAR >= 2016 else ["sii"]):
            for suf in (["_0", "_1"] if YEAR >= 2013 else [""]):
                b = get(f"https://mopsov.twse.com.tw/nas/t21/{mk}/t21sc03_{r0}_{m}{suf}.html", raw=True)
                if not b: log("NO REV", mk, YEAR, m, suf); continue
                s = b.decode("big5", "replace"); n0 = len(rows)
                for blk in re.split(r"產業別[：:]", s)[1:]:
                    ind = re.split(r"[<\s]", blk.strip())[0]
                    for tr in re.findall(r"<tr[^>]*>\s*<td[^>]*>\s*(\d{4})\s*</td>(.*?)</tr>", blk, re.S | re.I):
                        td = [re.sub(r"<[^>]*>|&nbsp;", "", x).strip() for x in re.findall(r"<td[^>]*>(.*?)(?:</td>|$)", tr[1], re.S | re.I)]
                        if len(td) >= 6: rows.append((YEAR * 100 + m, mk, tr[0], ind, num(td[1]), num(td[2]), num(td[3]), num(td[5])))
                log("rev", mk, YEAR, m, suf, len(rows) - n0)
    save(rows, ["ym", "mk", "c", "ind", "rev", "rev_lm", "rev_ly", "yoy"], f"rev_{YEAR}")

try:
    globals()[KIND]()
finally:
    open(f"{OUT}/log_{KIND}_{YEAR}.txt", "w").write("\n".join(LOG))
