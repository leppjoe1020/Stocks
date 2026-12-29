"""探路：哪些官方端點拿得到發放日、ETF 收益分配、已公告未除息。只存回應，不判斷。"""
import json, os, re, time, urllib.parse, urllib.request
OUT = "probe/out"; os.makedirs(OUT, exist_ok=True); ST = {}
UA = {"User-Agent": "Mozilla/5.0 (zhangsheng-dashboard)"}
def go(name, url, data=None, hdr=None, cap=600000):
    t = time.time()
    try:
        rq = urllib.request.Request(url, data=data, headers={**UA, **(hdr or {})})
        with urllib.request.urlopen(rq, timeout=50) as r:
            b = r.read(); ct = r.headers.get("Content-Type", "")
        s = None
        for enc in (["big5"] if "big5" in ct.lower() or "ms950" in ct.lower() else []) + ["utf-8", "big5", "latin1"]:
            try: s = b.decode(enc); break
            except UnicodeDecodeError: pass
        open(f"{OUT}/{name}.txt", "w", encoding="utf-8").write(s[:cap]); ST[name] = [r.status, len(b), ct, round(time.time() - t, 1)]
    except Exception as e:
        ST[name] = ["ERR", repr(e)[:200], round(time.time() - t, 1)]
    print(name, ST[name], flush=True); json.dump(ST, open(f"{OUT}/_status.json", "w"), ensure_ascii=False, indent=1); time.sleep(3)
form = lambda **k: urllib.parse.urlencode(k).encode()
M = "https://mopsov.twse.com.tw/mops/web/"
F = {"Content-Type": "application/x-www-form-urlencoded", "Referer": M + "t108sb27"}
J = {"Content-Type": "application/json", "Referer": "https://mops.twse.com.tw/mops/", "Origin": "https://mops.twse.com.tw"}
T = "https://www.twse.com.tw/rwd/zh/"; O = "https://www.tpex.org.tw/www/zh-tw/"
go("mops_sii_115", M + "ajax_t108sb27", form(encodeURIComponent=1, step=1, firstin=1, off=1, TYPEK="sii", year="115", month="", b_date="", e_date="", type=""), F, 3000000)
go("mops_otc_115_07", M + "ajax_t108sb27", form(encodeURIComponent=1, step=1, firstin=1, off=1, TYPEK="otc", year="115", month="07", b_date="1", e_date="31", type=""), F, 3000000)
go("mops_sii_116", M + "ajax_t108sb27", form(encodeURIComponent=1, step=1, firstin=1, off=1, TYPEK="sii", year="116", month="", b_date="", e_date="", type=""), F, 3000000)
go("mops_new_27", "https://mops.twse.com.tw/mops/api/t108sb27", json.dumps({"TYPEK": "sii", "year": "115", "month": "all", "firstDay": "", "lastDay": ""}).encode(), J)
go("mops_new_19", "https://mops.twse.com.tw/mops/api/t108sb19", json.dumps({"companyId": "2330", "dataType": "2", "year": "115", "month": "all", "firstDay": "", "lastDay": "", "subsidiaryCompanyId": ""}).encode(), J)
go("etfdiv_0050", T + "ETF/etfDiv?stkNo=0050&startDate=20200101&endDate=20271231&response=json")
go("etfdiv_all", T + "ETF/etfDiv?stkNo=&startDate=20250101&endDate=20271231&response=json", cap=3000000)
go("etfdiv_page", "https://www.twse.com.tw/zh/ETFortune/dividendList", cap=300000)
go("etfdiv_csv", "https://www.twse.com.tw/zh/ETFortune/dividendList?stkNo=&startDate=2025&endDate=2027", cap=900000)
go("twt48u", T + "exRight/TWT48U?response=json", cap=900000)
go("oa_twt48u", "https://openapi.twse.com.tw/v1/exchangeReport/TWT48U_ALL", cap=900000)
go("oa_t187ap45", "https://openapi.twse.com.tw/v1/opendata/t187ap45_L", cap=1500000)
go("oa_swagger", "https://openapi.twse.com.tw/v1/swagger.json", cap=900000)
go("tpex_swagger", "https://www.tpex.org.tw/openapi/swagger.json", cap=900000)
go("tpex_prepost", "https://www.tpex.org.tw/openapi/v1/tpex_exright_prepost", cap=900000)
go("tpex_prepost2", O + "bulletin/exDailyPre?response=json", cap=900000)
go("split", T + "split/TWTCAU?startDate=20060101&endDate=20261229&response=json")
go("sitca", "https://www.sitca.org.tw/ROC/Industry/IN2427.aspx?pid=IN22601_06", cap=200000)
for s in ("0050", "0056", "00981A", "00403A", "009816", "006208", "2330"):
    go("ystock_" + s, f"https://tw.stock.yahoo.com/quote/{s}.TW/dividend", cap=900000)
go("etf_info_0056", "https://www.twse.com.tw/zh/ETFortune/etfInfo/0056", cap=300000)
go("tpex_etf", "https://info.tpex.org.tw/api/etfDividend", cap=100000)
