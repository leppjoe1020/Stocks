"""探測各官方端點的欄位格式，存原始回應（只取少量日期）。"""
import json, os, time, urllib.request, urllib.parse
OUT = "probe"; os.makedirs(OUT, exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (research; low-rate)"}
T = "https://www.twse.com.tw/rwd/zh/"
U = {
 "fmtqik_2006": T+"afterTrading/FMTQIK?date=20060101&response=json",
 "mi_2006": T+"afterTrading/MI_INDEX?date=20060705&type=ALLBUT0999&response=json",
 "mi_2015": T+"afterTrading/MI_INDEX?date=20150702&type=ALLBUT0999&response=json",
 "mi_2026": T+"afterTrading/MI_INDEX?date=20261222&type=ALLBUT0999&response=json",
 "ex_2006": T+"exRight/TWT49U?startDate=20060101&endDate=20061231&response=json",
 "ex_2025": T+"exRight/TWT49U?startDate=20250101&endDate=20251231&response=json",
 "red_a": T+"reducation/TWTAUU?startDate=20110101&endDate=20261222&response=json",
 "red_b": T+"reducation/TWTAUU?startDate=20060101&endDate=20101231&response=json",
 "par": T+"change/TWTB8U?startDate=20060101&endDate=20261222&response=json",
 "split": T+"split/TWTCAU?startDate=20060101&endDate=20261222&response=json",
 "bw_2006": T+"afterTrading/BWIBBU_d?date=20060705&selectType=ALL&response=json",
 "bw_2026": T+"afterTrading/BWIBBU_d?date=20261222&selectType=ALL&response=json",
 "t86_2012": T+"fund/T86?date=20120702&selectType=ALLBUT0999&response=json",
 "t86_2026": T+"fund/T86?date=20261222&selectType=ALLBUT0999&response=json",
 "delist": T+"company/suspendListing?response=json",
 "rev_95": "https://mopsov.twse.com.tw/nas/t21/sii/t21sc03_95_6_0.html",
 "rev_95b": "https://mopsov.twse.com.tw/nas/t21/sii/t21sc03_95_6.html",
 "rev_115": "https://mopsov.twse.com.tw/nas/t21/sii/t21sc03_115_11_0.html",
 "rev_102_1": "https://mopsov.twse.com.tw/nas/t21/sii/t21sc03_102_6_1.html",
 "tpex_new_a": "https://www.tpex.org.tw/www/zh-tw/afterTrading/dailyQuotes?date=2024%2F01%2F05&response=json",
 "tpex_new_b": "https://www.tpex.org.tw/www/zh-tw/afterTrading/otc?date=2024%2F01%2F05&type=EW&response=json",
 "tpex_2008": "https://www.tpex.org.tw/www/zh-tw/afterTrading/dailyQuotes?date=2008%2F07%2F02&response=json",
 "tpex_pe": "https://www.tpex.org.tw/www/zh-tw/afterTrading/peQryDate?date=2024%2F01%2F05&response=json",
 "tpex_ex": "https://www.tpex.org.tw/www/zh-tw/bulletin/exDailyQ?startDate=2024%2F01%2F01&endDate=2024%2F12%2F31&response=json",
 "yahoo_0050": "https://query1.finance.yahoo.com/v8/finance/chart/0050.TW?period1=1135987200&period2=1798000000&interval=1d&events=div%2Csplits",
 "isin": "https://isin.twse.com.tw/isin/C_public.jsp?strMode=2",
}
S = {}
for k, u in U.items():
    t = time.time()
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=60) as r:
            b = r.read(); S[k] = [r.status, len(b), r.headers.get("content-type"), round(time.time()-t, 2)]
        open(f"{OUT}/{k}.txt", "wb").write(b[:400000] if not k.startswith(("mi_",)) else b[:1500000])
    except Exception as e:
        S[k] = ["ERR", repr(e)[:300]]
    print(k, S[k], flush=True)
    time.sleep(3)
json.dump(S, open(f"{OUT}/_status.json", "w"), indent=1)
