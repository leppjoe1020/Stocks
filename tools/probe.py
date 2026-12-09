"""暫時用：探測各資料源回傳格式，結果寫到 probe.json（驗證完會刪除）。"""
import json, urllib.request, datetime as dt
URLS = {
 "twse_all": "https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL",
 "twse_mi_index": "https://openapi.twse.com.tw/v1/exchangeReport/MI_INDEX",
 "fmtqik": "https://www.twse.com.tw/rwd/zh/afterTrading/FMTQIK?date=20261201&response=json",
 "stock_day": "https://www.twse.com.tw/rwd/zh/afterTrading/STOCK_DAY?date=20261201&stockNo=6155&response=json",
 "tpex_close": "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes",
 "yahoo_chart": "https://query1.finance.yahoo.com/v8/finance/chart/6155.TW?range=5d&interval=1d",
}
out = {"at": dt.datetime.utcnow().isoformat()}
for k, u in URLS.items():
    try:
        r = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=30)
        t = r.read().decode("utf-8", "replace")
        try:
            j = json.loads(t)
            if isinstance(j, list):
                pick = [x for x in j if isinstance(x, dict) and (x.get("Code") in ("6155", "0050", "6770") or x.get("SecuritiesCompanyCode") in ("6488",) or "加權" in json.dumps(x, ensure_ascii=False)[:200])][:4]
                out[k] = {"type": "list", "len": len(j), "first": j[:1], "pick": pick}
            else:
                out[k] = {"type": "dict", "keys": list(j)[:20], "fields": j.get("fields"), "head": (j.get("data") or [])[:2], "tail": (j.get("data") or [])[-2:], "stat": j.get("stat"), "chart": str(j)[:600] if "chart" in j else None}
        except Exception:
            out[k] = {"type": "text", "status": r.status, "head": t[:400]}
    except Exception as e:
        out[k] = {"error": repr(e)[:300]}
json.dump(out, open("probe.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
