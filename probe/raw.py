import gzip, json, os, re, time, urllib.parse, urllib.request
OUT = "probe/raw"; os.makedirs(OUT, exist_ok=True); ST = {}
UA = {"User-Agent": "Mozilla/5.0 (zhangsheng-dashboard)"}
last = [0]
def go(name, url, data=None, hdr=None, gap=3.0):
    for i in range(3):
        time.sleep(max(0, gap - (time.time() - last[0]))); last[0] = time.time()
        try:
            rq = urllib.request.Request(url, data=data, headers={**UA, **(hdr or {})})
            with urllib.request.urlopen(rq, timeout=90) as r: b = r.read(); ct = r.headers.get("Content-Type", "")
            if b[:2] == b"\x1f\x8b": b = gzip.decompress(b)
            gzip.open(f"{OUT}/{name}.gz", "wb").write(b); ST[name] = [200, len(b), ct]; break
        except Exception as e: ST[name] = ["ERR", repr(e)[:200]]; time.sleep(6 * (i + 1))
    print(name, ST[name], flush=True); json.dump(ST, open(f"{OUT}/_status.json", "w"), ensure_ascii=False, indent=1)
M = "https://mopsov.twse.com.tw/mops/web/"; F = {"Content-Type": "application/x-www-form-urlencoded", "Referer": M + "t108sb27"}
T = "https://www.twse.com.tw/rwd/zh/"; O = "https://www.tpex.org.tw/www/zh-tw/"
for u, n in (("https://law.moj.gov.tw/LawClass/LawAll.aspx?pcode=L0060001", "law_nhi"), ("https://law.moj.gov.tw/LawClass/LawAll.aspx?pcode=L0060034", "law_nhi_supp"),
             ("https://law.moj.gov.tw/LawClass/LawSingle.aspx?pcode=G0340003&flno=15", "law_tax15"), ("https://law.moj.gov.tw/LawClass/LawSingle.aspx?pcode=G0400074&flno=1", "law_x"),
             ("https://www.nhi.gov.tw/ch/sitemap-1.html", "nhi_map"), ("https://www.nhi.gov.tw/ch/np-2468-1.html", "nhi_a"),
             ("https://www.twse.com.tw/rwd/zh/holidaySchedule/holidaySchedule?response=json&queryYear=116", "hol_116"),
             ("https://www.twse.com.tw/rwd/zh/holidaySchedule/holidaySchedule?response=json&queryYear=115", "hol_115"),
             ("https://investor.tsmc.com/chinese/dividends", "tsmc_div"), ("https://www.yuantaetfs.com/product/detail/0050/Dividend", "yuanta_0050"),
             ("https://websys.fsit.com.tw/FubonETF/Fund/Dividend.aspx?stkId=006208", "fubon_006208")):
    go(n, u)
go("etfdiv", T + "ETF/etfDiv?stkNo=&startDate=20120101&endDate=20271231&response=json")
go("twt48u", T + "exRight/TWT48U?response=json"); go("t187ap45", "https://openapi.twse.com.tw/v1/opendata/t187ap45_L")
go("t187ap39_O", "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap39_O"); go("tpex_pre", O + "bulletin/exDailyPre?response=json")
go("tpex_pre2", O + "bulletin/prePost?response=json"); go("tpex_prepost", "https://www.tpex.org.tw/openapi/v1/tpex_exright_prepost")
go("split", T + "split/TWTCAU?startDate=20060101&endDate=20261231&response=json"); go("par", T + "change/TWTB8U?startDate=20060101&endDate=20261231&response=json")
go("reduction", T + "reducation/TWTAUU?startDate=20110101&endDate=20261231&response=json")
for y in range(2026, 2015, -1):
    go(f"ex_{y}", T + f"exRight/TWT49U?startDate={y}0101&endDate={y}1231&response=json")
    go(f"otcex_{y}", O + f"bulletin/exDailyQ?startDate={y}%2F01%2F01&endDate={y}%2F12%2F31&response=json")
for y in range(116, 104, -1):
    for k in ("sii", "otc"):
        go(f"mops_{k}_{y}", M + "ajax_t108sb27", urllib.parse.urlencode(dict(encodeURIComponent=1, step=1, firstin=1, off=1, TYPEK=k, year=str(y), month="", b_date="", e_date="", type="")).encode(), F, 5.0)
for s in "6770 2303 2344 1711 6155 1503 1802 3037 2412 2454 00679B 6488".split():
    go("y_" + s, f"https://tw.stock.yahoo.com/quote/{s}{'.TWO' if s in ('00679B', '6488') else '.TW'}/dividend", gap=1.5)
