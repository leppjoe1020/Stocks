"""股利資料程式的測試。解析用真實回應的片段；不連網、不碰 LINE。執行：python test/test_div.py"""
import datetime as dt
import gzip
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
import dividends as V  # noqa: E402
import push_line  # noqa: E402

CFG = json.loads((ROOT / "alerts.json").read_text(encoding="utf-8"))
HEAD = ("<tr><th>公司代號</th><th>公司名稱</th></tr><tr><th>盈餘轉增資配股(元/股)</th><th>法定盈餘公積、資本公積轉增資配股(元/股)</th><th>除權交易日</th>"
        "<th>盈餘分配之股東現金股利(元/股)</th><th>公積發放之現金(元/股)</th><th>特別股配發現金股利(元/股)</th><th>除息交易日</th><th>現金股利發放日</th></tr>")


def mops(*rows):
    return HEAD + "".join("<tr>" + "".join(f"<td>&nbsp;{x}</td>" for x in r) + "</tr>" for r in rows) + " " * 6000


TSMC = ["2330", "台積電", "115年第2季", "115/12/16", "", "", "", "7.00000137", "", "", "115/12/10", "116/01/07", "", "", "", "25,932,364,970", "115/11/25", "17:13:12", "新台幣10.0000元"]
YUNG = ["1711", "永光", "不適用", "115/10/26", "", "", "115/10/20", "", "", "", "", "", "50,000,000", "7.302571874", "34.00", "547,752,226", "115/10/13", "15:36:12", "新台幣10.0000元"]
CEM = ["1101", "台泥", "106年", "107/08/01", "1", "", "107/07/26", "1.5", "", "", "107/07/26", "107/08/24", "", "", "", "107/07/11", "17:28:09", "新台幣10.0000元"]  # 舊格式少一欄


def twse(*rows):
    return json.dumps({"stat": "OK", "fields": ["資料日期", "股票代號", "股票名稱", "除權息前收盤價", "除權息參考價", "權值+息值", "權/息"], "data": rows}, ensure_ascii=False)


class Parse(unittest.TestCase):
    def test_mops(self):
        a, b, c = V.p_mops(mops(TSMC, YUNG, CEM))
        self.assertEqual((a["cash"], a["exc"], a["pay"], a["per"]), (7.00000137, 20261210, 20270107, 202606))
        self.assertEqual((b["cash"], b["ratio"]), (0, 0))
        self.assertEqual((c["cash"], c["ratio"], c["exs"], c["pay"], c["ann"][0]), (1.5, .1, 20180726, 20180824, 20180711))

    def test_layout_change_is_refused(self):
        with self.assertRaises(ValueError):
            V.p_mops(mops(TSMC).replace("<th>除息交易日</th><th>現金股利發放日</th>", "<th>現金股利發放日</th><th>除息交易日</th>"))
        with self.assertRaises(ValueError):
            V.p_twse_ex(twse().replace("除權息前收盤價", "前收"))
        for page in ("<html>系統忙碌中</html>" + " " * 7000, "<html>THE PAGE CANNOT BE ACCESSED 因為安全性考量，您所執行的頁面無法呈現</html>", ""):
            with self.assertRaises(ValueError):       # 被擋下來不能當成「沒有公告」，否則已公告的會被刪掉
                V.p_mops(page)
        self.assertEqual(V.p_mops("公開資訊觀測站 公司股利分派公告資料彙總表 查無符合條件之資料"), [])

    def test_dates(self):
        self.assertEqual([V.ymd(x) for x in ("115/07/28", "115年07月28日", "1150728", "", "尚未公告", "115/02/30")], [20260728] * 3 + [None] * 3)

    def test_split_ratio(self):
        t = json.dumps({"fields": ["恢復買賣日期", "代號", "名稱", "停止買賣前收盤價格", "恢復買賣參考價"],
                        "data": [["114/06/18", "0050", "元大台灣50", "188.65", "47.16"], ["113/12/11", "00632R", "反1", "3.28", "22.96"]]})
        s = V.p_split(t)
        self.assertEqual(s["0050"], [[20250618, 4]])
        self.assertAlmostEqual(s["00632R"][0][1], 1 / 7, 6)

    def test_holiday(self):
        t = json.dumps({"data": [["2027-01-01", "開國紀念日"], ["2027-01-04", "國曆新年開始交易日"], ["2027-02-01", "農曆春節前最後交易日"], ["2027-02-02", "市場無交易"], ["2027-02-06", "春節"]]})
        self.assertEqual(V.p_holiday(t), [20270101, 20270202])


class Combine(unittest.TestCase):
    ex = V.p_twse_ex(twse(["115年12月10日", "2330", "台積電", "2,120.00", "2,113.00", "7.000001", "息"], ["115年10月20日", "1711", "永光", "44.65", "43.75", "0.890838", "權"]))

    def test_capital_increase_is_not_a_dividend(self):
        rows, diff, seen = V.combine(self.ex, V.p_mops(mops(TSMC, YUNG)), {}, {}, 20261229)
        self.assertNotIn("1711", rows)
        self.assertEqual(rows["2330"][20261210], [20261210, 7.000001, 0.0, 20270107, 2120.0, None, 0, 202606])
        self.assertEqual((diff, seen), ([], 1))

    def test_inseparable_amount_is_not_guessed(self):
        """結果表只有「權值＋息值」，公司公告又抓不到時，除權息那筆不收，不把配股當成現金。"""
        ex = V.p_twse_ex(twse(["115年07月10日", "2882", "甲", "60", "55", "5.0", "權息"], ["115年07月11日", "2883", "乙", "20", "19", "1.0", "息"]))
        rows = V.combine(ex, [], {}, {}, 20261229)[0]
        self.assertNotIn("2882", rows)
        self.assertEqual(rows["2883"][20260711][1], 1.0)

    def test_wrong_amount_is_reported(self):
        bad = TSMC[:]
        bad[7] = "7.5"
        self.assertEqual(V.combine(self.ex, V.p_mops(mops(bad)), {}, {}, 20261229)[1], [("2330", 20261210, 7.5, 7.000001)])

    def test_correction_replaces_earlier_notice(self):
        fix = TSMC[:]
        fix[11], fix[16] = "116/01/12", "115/12/01"
        self.assertEqual(V.combine(self.ex, V.p_mops(mops(fix, TSMC)), {}, {}, 20261229)[0]["2330"][20261210][3], 20270112)

    def test_etf_amount_pending(self):
        rows = V.combine({}, [], {("0056", 20270121): (None, 20270210)}, {("0056", 20270121): None}, 20261229)[0]
        self.assertEqual(rows["0056"][20270121][1:4] + rows["0056"][20270121][6:], [None, 0.0, 20270210, 1])

    def test_failed_source_keeps_and_ok_source_removes(self):
        prev = {"2330": {20270311: [20270311, 9, 0, 20270408, None, None, 0]}, "0056": {20270121: [20270121, None, 0, None, None, None, 1]}}
        ok = {"etf": True, "pre": True, "pre_o": True, "mops": False}
        r = V.refresh(prev, {}, ok, V.FIRST, 20261229)
        self.assertIn("2330", r)          # 觀測站抓不到：保留
        self.assertNotIn("0056", r)       # ETF 來源正常但已經不在表上：延期或取消，拿掉
        done = {"2330": {20261210: [20261210, 7, 0, 20270107, 2120, 7, 0, 202606]}}
        self.assertEqual(V.refresh(done, {}, {**ok, "mops": True}, V.FIRST, 20261229), done)   # 已除息的歷史永遠不刪
        self.assertEqual(V.refresh(done, {"2330": {20261210: [20261210, 7.1, 0, None, None, None, 0]}}, ok, V.FIRST, 20261229)["2330"][20261210], [20261210, 7.1, 0, 20270107, 2120, 7, 0, 202606])


class Fill(unittest.TestCase):
    cal = {"closed": [20261225], "extra": []}

    def test_days(self):
        rows = {"A": {20261222: [20261222, 1, 0, None, 50, None, 0]}}
        V.fill_days(rows, {20261222: {"A": 49}, 20261223: {"A": 49.95}, 20261224: {"A": 49.9}, 20261228: {"A": 50}}, {}, self.cal)
        self.assertEqual(rows["A"][20261222][5], 4)          # 22、23、24、28；25 日休市不算

    def test_split_and_not_filled(self):
        rows = {"A": {20261222: [20261222, 1, 0, None, 200, None, 0]}, "B": {20261222: [20261222, 1, 0, None, 200, None, 0]}}
        V.fill_days(rows, {20261223: {"A": 50, "B": 50}}, {"A": [[20261223, 4]]}, self.cal)
        self.assertEqual((rows["A"][20261222][5], rows["B"][20261222][5]), (2, None))

    def test_typhoon_day_found_from_prices(self):
        c = V.merge_cal({"closed": [20261224]}, [20261222, 20261224, 20261228], [20270101, 20261223])
        self.assertEqual(c["closed"], [20261223, 20261225, 20270101])


class OtcReference(unittest.TestCase):
    def test_split_reduction_and_ex_date(self):
        """寶雅 2026/8/10 一拆十（真實數字）；除息日收盤要記、但不能誤判；很久沒成交差幾個百分點不算。"""
        days = {20260731: {"5904": (720.0, .01), "8111": (10.0, 0), "8222": (50.0, 0), "8333": (10.0, 0), "8444": (100.0, 0)},
                20260806: {"8222": (47.0, None), "8333": (9.6, 0), "8444": (51.0, .02)},      # 8444 配股一比一：參考價剛好腰斬，但那是除權
                20260807: {"8222": (47.0, 0)},
                20260810: {"5904": (79.2, 7.2 / 72), "8111": (22.0, .1), "8222": (47.5, .5 / 47)}}
        split, red = V.ref_jumps(days, {("8222", 20260806), ("8444", 20260806)})
        self.assertEqual(split, {"5904": [[20260810, 10]]})
        self.assertEqual(red, {"8111": [[20260810, .5]]})

    def test_same_change_is_not_counted_twice(self):
        self.assertEqual(V.join({"0050": [[20250618, 4]]}, {"0050": [[20250619, 4]], "5904": [[20260810, 10]]}, {"5904": [[20260810, 10]]}),
                         {"0050": [[20250618, 4]], "5904": [[20260810, 10]]})


class Plans(unittest.TestCase):
    def test_pending(self):
        m = V.p_mops(mops(TSMC))
        p = {"2330": [[202606, 20260811, 7.000001, 0], [202609, 20261110, 9.0, 0]], "1102": [[202609, 20261111, 0, 0]]}
        self.assertEqual(V.pending_plans(p, m, 20261229), {"2330": [[20261110, 9.0, 0, 202609]]})

    def test_period_not_given(self):
        """同欣電 2026 年的公告寫「不適用」：用金額對回 114 年度那次決議，才不會以為還有一筆沒發。"""
        row = ["6271", "同欣電", "不適用", "115/06/16", "", "", "", "3.0", "", "", "115/06/10", "115/07/03", "", "", "", "100", "115/05/25", "19:08:08", "新台幣10.0000元"]
        plan = {"6271": [[202512, 20260225, 3.0, 0], [202606, 20261029, 0, 0]]}
        m = V.p_mops(mops(row))
        self.assertIn("6271", V.pending_plans(plan, m, 20261229))
        V.name_period(m, plan)
        self.assertEqual((m[0]["per"], V.pending_plans(plan, m, 20261229)), (202512, {}))

    def test_date_needs_same_amount(self):
        page = '"dividends":' + json.dumps([{"exDividend": {"cash": "9.00", "date": "2027-03-11T00:00:00+08:00", "cashPayDate": "2027-04-08T00:00:00+08:00"}}])
        a, b = {"2330": [[20261110, 9.0, 0, 202609]]}, {"2330": [[20261110, 8.0, 0, 202609]]}
        V.add_dates(a, {}, 20261229, fetch=lambda u: page)
        V.add_dates(b, {}, 20261229, fetch=lambda u: page)
        self.assertEqual((a["2330"][0][4:], b["2330"][0][4:]), ([20270311, 20270408], []))


class WholeRun(unittest.TestCase):
    """整支程式連著跑好幾天，來源用假的（不連網）。"""

    def setUp(self):
        self.dir, self.tmp = os.getcwd(), tempfile.TemporaryDirectory()
        os.chdir(self.tmp.name)
        self.addCleanup(lambda: (os.chdir(self.dir), self.tmp.cleanup()))
        Path("alerts.json").write_text((ROOT / "alerts.json").read_text(encoding="utf-8"), encoding="utf-8")
        t = lambda f, *r: json.dumps({"stat": "OK", "fields": f, "data": list(r)}, ensure_ascii=False)  # noqa: E731
        ref = ["恢復買賣日期", "代號", "名稱", "停止買賣前收盤價格", "恢復買賣參考價"]
        self.page = {
            "TWT49U": twse(["115年12月10日", "2330", "台積電", "2,120.00", "2,113.00", "7.000001", "息"]),
            "exDailyQ": t(["除權息日期", "代號", "名稱", "除權息前收盤價", "權/息", "權值+息值", "現金股利", "每仟股無償配股"],
                          ["115/07/22", "5904", "寶雅", "700", "除息", "20", "20", "0"]),
            "sii": mops(TSMC), "otc": "查無符合條件之資料",
            "etfDiv": t(["證券代號", "除息交易日", "收益分配發放日", "收益分配金額 (每1受益權益單位)"], ["0056", "115年10月22日", "115年11月11日", "1.72"], ["0056", "116年01月21日", "116年02月10日", None]),
            "TWT48U": t(["除權除息日期", "股票代號", "除權息", "現金股利"], ["116年01月21日", "0056", "息", "待公告實際收益分配金額"]),
            "tpex_exright_prepost": "[]", "t187ap45_L": "[]", "TWTCAU": t(ref), "TWTB8U": t(ref), "TWTAUU": t(ref),
            "holidaySchedule": json.dumps({"data": [["2027-01-01", "開國紀念日"]]})}
        self.down = set()
        self.days = {20261222: 2100, 20261223: 2110, 20261224: 2120}

    def fetch(self, url, data=None):
        key = data["TYPEK"] if data else next((k for k in self.page if k in url), None)
        return None if key in self.down or key is None else self.page[key]

    def run_at(self, when, cache=True, force=False):
        os.makedirs(".market-cache", exist_ok=True)
        if cache:
            with gzip.open(V.CACHE, "wt", encoding="utf-8") as f:
                json.dump({f"{V.D(d)}": {"2330": ["台積電", "T", p, 0, 1], "5904": ["寶雅", "O", 70, 0, 1]} for d, p in self.days.items()}, f)
        before = {f: Path(f).read_text(encoding="utf-8") if Path(f).exists() else None for f in ("dividends.json", "dividends-hist.json")}
        V.main(dt.datetime.fromisoformat(when).replace(tzinfo=V.TW), self.fetch, force)
        after = {f: Path(f).read_text(encoding="utf-8") if Path(f).exists() else None for f in before}
        return [f for f in before if before[f] != after[f]], json.loads(after["dividends.json"]) if after["dividends.json"] else None

    def test_days_in_a_row(self):
        wrote, a = self.run_at("2026-12-24T20:45")
        self.assertEqual(a["rows"]["2330"], [[20261210, 7.000001, 0, 20270107, 2120, 11, 0, 202606]])   # 12/24 收 2120，除息日起第 11 個交易日
        self.assertEqual(a["rows"]["0056"][0], [20270121, None, 0, 20270210, None, None, 1])
        self.assertEqual(self.run_at("2026-12-25T06:25")[0], [])                  # 遲到的排程：今晚已經更新過，不重抓
        self.assertEqual(self.run_at("2026-12-25T20:45")[0], [])                  # 休市、內容沒變：重抓過但不寫檔，不會多一個 commit
        wrote, b = self.run_at("2026-12-28T20:45")
        self.assertEqual((wrote, b["rows"]), (["dividends.json"], a["rows"]))     # 超過 3 天沒確認：更新時間要往前
        self.down = {"sii", "otc"}
        self.page["TWT48U"] = self.page["TWT48U"].replace("116年01月21日", "116年01月22日")
        self.page["etfDiv"] = self.page["etfDiv"].replace("116年01月21日", "116年01月22日")
        wrote, c = self.run_at("2026-12-29T20:45")                                # 觀測站掛掉、ETF 改期
        self.assertEqual(c["rows"]["2330"], a["rows"]["2330"])                    # 發放日還在
        self.assertEqual([r[0] for r in c["rows"]["0056"]], [20270122, 20261022])
        self.assertTrue(c["src"]["mops"] < c["src"]["twse"])                      # 網頁看得出哪個來源舊了
        self.down = set(self.page)
        self.assertEqual(self.run_at("2026-12-30T20:45")[0], [])                  # 全部抓不到：一個字都不動

    def test_new_year_moves_old_rows_without_losing_any(self):
        old = {"2330": [[20241212, 4, 0, 20250109, 1045, 1, 0, 202406], [20250318, 4.5, 0, 20250410, 970, 1, 0, 202409], [20260317, 6, 0, 20260409, 1845, 1, 0, 202509]]}
        V.save({c: {r[0]: r for r in v} for c, v in old.items()}, {"generated": "2026-12-01T20:00+08:00", "src": {}, "cal": {"closed": [], "extra": []}, "splits": {}, "red": {}, "plan": {}}, 20261201)
        count = lambda: sum(len(v) for f in ("dividends.json", "dividends-hist.json") for v in json.loads(Path(f).read_text(encoding="utf-8"))["rows"].values())  # noqa: E731
        self.assertEqual(count(), 3)
        self.run_at("2027-01-04T20:45")
        a, b = (json.loads(Path(f).read_text(encoding="utf-8")) for f in ("dividends.json", "dividends-hist.json"))
        self.assertEqual((a["from"], b["to"]), (20251001, 20251001))
        self.assertEqual([r[0] for r in b["rows"]["2330"]], [20250318, 20241212])
        self.assertEqual([r[0] for r in a["rows"]["2330"]], [20261210, 20260317])

    def test_broken_file_stops_instead_of_wiping_history(self):
        self.run_at("2026-12-24T20:45")
        Path("dividends-hist.json").write_text('{"to":', encoding="utf-8")
        with self.assertRaises(ValueError):
            self.run_at("2026-12-25T20:45")
        self.assertEqual(Path("dividends-hist.json").read_text(encoding="utf-8"), '{"to":')

    def test_no_price_cache(self):
        wrote, a = self.run_at("2026-12-24T20:45", cache=False)
        self.assertIsNone(a["rows"]["2330"][0][5])            # 沒有收盤就不判斷填息，不猜


class Files(unittest.TestCase):
    """已經放進 repo 的兩個資料檔"""

    def test_public_and_consistent(self):
        a, b = (json.loads((ROOT / f).read_text(encoding="utf-8")) for f in ("dividends.json", "dividends-hist.json"))
        self.assertLessEqual(set(a), {"_說明", "generated", "asOf", "src", "cal", "splits", "red", "plan", "from", "rows"})  # 不能多出任何持股欄位
        self.assertLessEqual(set(b), {"to", "rows"})
        self.assertEqual(a["from"], b["to"])
        self.assertGreater(len(a["rows"]), 1500)             # 全市場都在，看不出誰持有哪一檔
        for j, lo, hi in ((a, a["from"], 99999999), (b, V.FIRST, b["to"] - 1)):
            for c, v in j["rows"].items():
                self.assertRegex(c, V.KEEP)
                self.assertEqual([r[0] for r in v], sorted({r[0] for r in v}, reverse=True))
                for r in v:
                    self.assertTrue(lo <= r[0] <= hi and len(r) in (7, 8), (c, r))
                    self.assertTrue(r[1] is None or r[1] >= 0, (c, r))
                    self.assertTrue(r[3] is None or r[3] >= r[0], (c, r))
                    self.assertTrue(r[5] is None or r[5] == -1 or r[5] >= 1, (c, r))

    def test_known_answers(self):
        """釘住幾筆三個來源（交易所結果表、公司或基金公告、Yahoo 股市）都一致的，重建資料時不能變。"""
        a, b = (json.loads((ROOT / f).read_text(encoding="utf-8"))["rows"] for f in ("dividends.json", "dividends-hist.json"))
        for c, ex, cash, pay in (("2330", 20261210, 7.0, 20270107), ("0050", 20250117, 2.7, 20250220), ("0056", 20261022, 1.72, 20261111),
                                 ("006208", 20261117, 3.88, 20261210), ("2303", 20220622, 3.0, 20220714), ("00981A", 20261216, .16, 20270111)):
            r = next(r for r in a.get(c, []) + b.get(c, []) if r[0] == ex)
            self.assertAlmostEqual(r[1], cash, 3, msg=c)
            self.assertEqual(r[3], pay, c)


class Line(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((ROOT / "data.json").read_text(encoding="utf-8"))
        self.dir, self.tmp = os.getcwd(), tempfile.TemporaryDirectory()
        os.chdir(self.tmp.name)
        self.addCleanup(lambda: (os.chdir(self.dir), self.tmp.cleanup()))
        rows = {"0050": [[20270104, .6, 0, None, None, None, 0]], "0056": [[20270104, None, 0, None, None, None, 1]], "2454": [[20270104, 24.5, 0, None, None, None, 0]], "2330": [[20270105, 7, 0, None, None, None, 0]]}
        Path("dividends.json").write_text(json.dumps({"cal": {"closed": [20270101], "extra": []}, "rows": rows}), encoding="utf-8")
        self.data["asOf"] = "2026-12-31"
        self.on = {**CFG, "dividend_reminder": {"enabled": True}}

    def test_off_by_default(self):
        self.assertFalse(CFG["dividend_reminder"]["enabled"])
        self.assertEqual(push_line.message(self.data, None, CFG), push_line.message(self.data, None, {k: v for k, v in CFG.items() if k != "dividend_reminder"}))
        self.assertNotIn("除息", push_line.message(self.data, None, CFG))

    def test_on(self):
        t = push_line.message(self.data, None, self.on)
        self.assertIn("1/4 除息（今天收盤時已持有的就領得到）\n・元大台灣50（0050） 每股 0.6 元\n・元大高股息（0056） 金額待公告\n", t)   # 跨過元旦連假
        self.data["stocks"]["2454"] = dict(self.data["stocks"]["2330"])
        self.assertNotIn("聯發科", t)
        self.assertNotIn("2454", push_line.ex_tomorrow(self.data, self.on))   # 就算持股裡有，也不會因此出現在提醒

    def test_company_date_not_listed_by_exchange_yet(self):
        """公司已宣布除息日、交易所預告表還沒列出（或那幾晚沒抓到）：照樣提醒；兩邊都有只寫一次，日期不同以交易所為準。"""
        said, line = {"2330": [[20261110, 9.0, 0.0, 202609, 20270311, 20270408], [20270210, 9.5, 0.0, 202612]]}, "\n3/11 除息（今天收盤時已持有的就領得到）\n・台積電（2330） 每股 9 元\n"

        def at(day, rows):
            Path("dividends.json").write_text(json.dumps({"cal": {"closed": [], "extra": []}, "rows": {"2330": rows}, "plan": said}), encoding="utf-8")
            return push_line.ex_tomorrow({**self.data, "asOf": day}, self.on)
        self.assertEqual(at("2027-03-10", []), line)
        self.assertEqual(at("2027-03-10", [[20270311, 9, 0, 20270408, None, None, 0, 202609]]), line)
        self.assertEqual(at("2027-03-09", []) + at("2027-03-11", []), "")
        moved = [[20270315, 9, 0, 20270412, None, None, 0, 202609]]
        self.assertEqual(at("2027-03-10", moved), "")
        self.assertIn("3/15 除息", at("2027-03-12", moved))

    def test_never_breaks_the_evening_push(self):
        Path("dividends.json").write_text("{壞掉", encoding="utf-8")
        self.assertEqual(push_line.message(self.data, None, self.on), push_line.message(self.data, None, CFG))
        os.remove("dividends.json")
        self.assertEqual(push_line.ex_tomorrow(self.data, self.on), "")


if __name__ == "__main__":
    unittest.main()
