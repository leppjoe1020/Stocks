"""故障演練：用真實歷史重現 2026-12 發生過的狀況。執行：python test/test_ops.py
需要完整的 git 歷史。不連網、不碰 LINE。"""
import datetime as dt
import json
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import gate  # noqa: E402
import line_common  # noqa: E402
import push_line  # noqa: E402
import push_morning  # noqa: E402
import update_data as U  # noqa: E402

CFG = json.loads((ROOT / "alerts.json").read_text(encoding="utf-8"))


def at(path, commit):
    return json.loads(subprocess.run(["git", "show", f"{commit}:{path}"], capture_output=True, text=True, check=True, cwd=ROOT).stdout)


def tw(s):
    return dt.datetime.fromisoformat(s).replace(tzinfo=line_common.TW)


class Late(unittest.TestCase):
    """GitHub 排程遲到"""

    def test_late_run_keeps_close(self):
        prev = at("data.json", "6e0cc2d")      # 12/23 20:41 的正確資料
        day = dt.date(2026, 12, 23)
        self.assertTrue(U.keep_previous(prev, day, dt.date(2026, 12, 24), "schedule"))
        self.assertTrue(U.keep_previous(prev, day, dt.date(2026, 12, 25), "workflow_dispatch"))  # 休市日的鬧鐘
        self.assertFalse(U.keep_previous(prev, day, dt.date(2026, 12, 24), "push"))              # run-now.txt 強制
        self.assertFalse(U.keep_previous(prev, dt.date(2026, 12, 24), dt.date(2026, 12, 24), "schedule"))
        self.assertFalse(U.keep_previous(at("data.json", "4b9bffe"), day, dt.date(2026, 12, 24), "schedule"))  # 手上不是收盤後那份

    def test_stock_never_newer_than_market(self):
        d15, d16 = dt.date(2026, 12, 15), dt.date(2026, 12, 16)
        days = [d15 - dt.timedelta(days=i) for i in range(70, -1, -1)]
        ser = [(d, 2000.0, 1000.0) for d in days]
        keep = U.MKT_DAYS[:], U.yahoo_series, U.twse_stock_series
        try:
            U.MKT_DAYS[:] = days[-61:]
            U.yahoo_series = lambda *a, **k: ser
            U.twse_stock_series = lambda *a, **k: ser[-5:] + [(d16, 2020.0, 900.0)]
            d = U.fetch_code("2330", None, {}, False)
        finally:
            U.MKT_DAYS[:], U.yahoo_series, U.twse_stock_series = keep
        self.assertEqual((d["price"], d["date"]), (2000.0, "2026-12-15"))

    def test_history_mix_is_caught(self):
        mixed = at("data.json", "7a34eac")     # 12/16 14:09：大盤 12/15、個股 12/16
        self.assertGreaterEqual(len([x for x in gate.check_data(mixed, at("data.json", "83f11e4")).blocks() if x["rule"] == "日期混在一起"]), 15)

    def test_no_midnight_push(self):
        d = {"status": "close", "asOf": "2026-12-23"}
        self.assertFalse(push_line.decide(d, {}, tw("2026-12-24T03:12"))[0])
        self.assertTrue(push_line.decide(d, {}, tw("2026-12-23T20:42"))[0])
        self.assertFalse(push_line.decide(d, {"evening": "2026-12-23"}, tw("2026-12-23T20:55"))[0])   # 第二次觸發不重複


class Gap(unittest.TestCase):
    """資料源少一天（12/22）"""

    def test_fix(self):
        prev, d = at("data.json", "6cebd65"), at("data.json", "0ffaff6")
        U.fix_gaps(d["stocks"], prev, [dt.date(2026, 12, 21), dt.date(2026, 12, 22)])
        self.assertEqual(d["stocks"]["0050"]["chg"], -2.9)
        self.assertEqual(d["stocks"]["00981A"]["chg"], -5.25)
        self.assertEqual(d["stocks"]["2330"]["chg"], -2.28)
        self.assertIsNone(d["stocks"]["0050"]["ma20"])
        self.assertFalse(gate.check_data(d, prev).blocks())
        self.assertTrue(any("主動統一台股增長（00981A） 大跌 -5.25%" in x for x in push_line.alerts(d, prev, CFG)))  # 當時漏掉的警示

    def test_no_false_alarm_on_good_days(self):
        ok = ["c0ccb75", "6193e54", "7a6a8df", "83f11e4", "18f88d5", "9007357", "285a8be", "ac44c76", "6cebd65"]
        for a, b in zip(ok, ok[1:]):
            self.assertEqual(gate.check_data(at("data.json", b), at("data.json", a)).blocks(), [], b)


class Lamp(unittest.TestCase):
    """燈號與名稱"""

    def test_good_day_has_no_red(self):
        t = push_line.message(at("data.json", "285a8be"), at("data.json", "9007357"), CFG)   # 12/17 大漲 3.8%
        self.assertNotIn("🔴", t)
        self.assertIn("🟢 加權單日 +3.80%", t)
        self.assertIn("🟢 季線乖離收斂到 -15% 以內", t)

    def test_names(self):
        t = push_line.message(at("data.json", "6cebd65"), at("data.json", "ac44c76"), CFG)   # 12/21
        self.assertIn("元大台灣50（0050） 站回月線", t)
        self.assertNotIn("500050", t)

    def test_bad_day_still_red(self):
        t = push_line.message(at("data.json", "7a6a8df"), at("data.json", "6193e54"), CFG)   # 12/11 重挫
        self.assertIn("🔴 加權單日 -5.31%", t)
        self.assertIn("🔴 季線乖離跌到 -15% 以下", t)


class Morning(unittest.TestCase):
    M = {"12": "30dc6be", "13": "9b68675", "14": "40b208d", "11": "6de4173", "17": "8dffff0", "18": "2f90fe5", "23": "e6bfbf1", "24": "4e95a89", "16": "2a6a641"}

    def m(self, d):
        return at("morning.json", self.M[d])

    def test_weekend_no_repeat(self):
        self.assertIn("🟢 費半 +4.24%", push_morning.message(self.m("12"), self.m("11"), CFG))
        for a, b in (("13", "12"), ("14", "13")):
            t = push_morning.message(self.m(a), self.m(b), CFG)
            self.assertNotIn("費半 +4.24%", t)
            self.assertNotIn("Brent -6.00%", t)

    def test_gate_and_fill(self):
        truth = json.loads((ROOT / "audit/market_truth_history.json").read_text())
        near = lambda iso: {k: {"date": iso, **v[iso]} for k, v in truth.items() if iso in v}
        x = self.m("18")
        rep = gate.check_morning(x, self.m("17"), near("2026-12-17"))
        y, done = gate.fill(gate.strip(x, rep)[0], near("2026-12-17"))
        self.assertEqual(y["markets"]["brent"]["close"], 89.66)
        self.assertEqual(y["markets"]["tsm"]["chgPct"], 7.1)            # 當時漏填
        self.assertNotIn("高盛", json.dumps(y, ensure_ascii=False))
        self.assertIn("費半 +8.65%、台積電 ADR +7.10%", push_morning.message(y, self.m("17"), CFG))
        z = gate.strip(self.m("24"), gate.check_morning(self.m("24"), self.m("23"), near("2026-12-23")))[0]
        self.assertNotIn("1/1", json.dumps(z, ensure_ascii=False))
        self.assertEqual(len(z["big3"]), 2)

    def test_missing_source_keeps_going(self):
        self.assertEqual(gate.fill(self.m("24"), None)[1], [])          # 核對來源掛掉：原樣放行，不影響文字檢查


class Quota(unittest.TestCase):
    def run_month(self, n, weekend=True, start=1, used=0):
        """start、used：月中才啟用，先前已經用掉的額度。"""
        st, m, e = {"pushes": 0}, 0, 0
        for i in range(start, 32):
            d = dt.date(2027, 1, i)
            if (weekend or d.weekday() < 5) and line_common.morning_allowed((200, used), st, d)[0] and used + n <= 200:
                used, st["pushes"], m = used + n, st["pushes"] + 1, m + 1
            if d.weekday() < 5 and i != 1:
                self.assertLessEqual(used + n, 200, f"{n} 位好友，{d} 晚報沒有額度")
                line_common.morning_allowed((200, used), st, d)
                used, st["pushes"], e = used + n, st["pushes"] + 1, e + 1
        return m, e

    def test_evening_never_cut(self):
        for n in range(1, 9):
            self.assertEqual(self.run_month(n)[1], 20, n)
        self.assertEqual(self.run_month(3), (31, 20))
        self.assertEqual(self.run_month(4, weekend=False), (21, 20))

    def test_enable_mid_month(self):
        self.assertEqual(self.run_month(3, start=15, used=66), (17, 11))   # 月中啟用不能把舊用量當成好友人數

    def test_none_waits_for_backup(self):
        import contextlib
        import io
        out, keep = io.StringIO(), (sys.argv, push_line.dt.datetime, push_line.broadcast)

        class Clock(dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return cls(2026, 12, 28, 20, 7, tzinfo=tz)
        try:
            sys.argv, push_line.dt.datetime = ["x", "--none", "測試"], Clock
            push_line.broadcast = lambda *_: self.fail("20:07 還有備援，不應該說沒有")
            with contextlib.redirect_stdout(out):
                push_line.main()
        finally:
            sys.argv, push_line.dt.datetime, push_line.broadcast = keep
        self.assertIn("備援", out.getvalue())


class Privacy(unittest.TestCase):
    def test_words(self):
        for t in ("家人持有這檔", "持股成本 100 元", "建議逢低買進", "媽媽持股很多"):
            r = gate.Report()
            gate.check_text(t, r, "x")
            self.assertTrue(r.blocks(), t)


class Schema2(unittest.TestCase):
    """新版格式：沒有原文片段的數字不能發"""

    def test_facts(self):
        r = gate.Report()
        good = [{"n": "354.4", "quote": "revenue $35.44 billion"[:20]}, {"n": "97%", "quote": "up 97% year over year"[:20]}]
        gate.check_facts("博通上季營收 354.4 億美元、年增 97%", good, r, "news.0")
        self.assertEqual(r.blocks(), [])
        gate.check_facts("博通上季營收 354.4 億美元、年增 97%，毛利率 77%", good, r, "news.0")
        self.assertIn("77", r.blocks()[0]["msg"])

    def test_morning(self):
        m = {"schema": 2, "date": "2026-12-18", "markets": {}, "big3": [{"title": "A", "src": "u", "src_date": "2026-12-17", "basis": "報導"}],
             "alerts": [{"text": "高盛 11/2 報告上調預測", "src": "u", "src_date": "2026-11-02", "basis": "報導"}, {"text": "1/1 是期限", "src": "u", "src_date": "2026-12-18", "basis": "推算"}, {"text": "沒有出處"}]}
        b = {(x["where"], x["rule"]) for x in gate.check_morning(m).blocks()}
        self.assertEqual({w for w, _ in b}, {"alerts.0", "alerts.1", "alerts.2"})


class MonthEnd(unittest.TestCase):
    """12/28、12/29 的真實晨報：布蘭特近月合約換月，Yahoo 已經跳到 3 月合約，媒體報的還是 2 月"""
    REAL = [("2f32adf", "9fceaea", {"brent": {"date": "2026-12-24", "close": 87.94, "chgPct": -2.99}}),
            ("0415039", "2f32adf", {"brent": {"date": "2026-12-28", "close": 88.05, "chgPct": -3.03}, "twd": {"date": "2026-12-28", "close": 33.057, "chgPct": 0.01}})]

    def test_right_numbers_are_left_alone(self):
        for c, p, truth in self.REAL:
            mo = at("morning.json", c)
            rep = gate.check_morning(mo, at("morning.json", p), truth)
            self.assertEqual([x["msg"] for x in rep.blocks()], [], c)
            doc, done = gate.fill(gate.strip(mo, rep)[0], truth)
            self.assertEqual((doc["markets"], done), (mo["markets"], []), c)

    def test_wrong_numbers_still_caught(self):
        c, p, truth = self.REAL[1]
        for k, bad in (("brent", {"close": 93.4, "chgPct": 1.1, "date": "12/28"}), ("brent", {"close": 90.15, "chgPct": 2.4, "date": "12/28"}), ("twd", {"close": 32.33, "date": "12/28"})):
            mo = at("morning.json", c)
            mo["markets"][k] = bad
            rep = gate.check_morning(mo, at("morning.json", p), truth)
            self.assertEqual([x["where"] for x in rep.blocks()], ["markets." + k], bad)
            self.assertNotIn(k, gate.fill(gate.strip(mo, rep)[0], truth)[0]["markets"])      # 拿掉就好，不拿別的合約來補

    def test_window(self):
        D = dt.date
        self.assertEqual([gate.rolling(d) for d in (D(2026, 12, 17), D(2026, 12, 23), D(2026, 12, 24), D(2026, 12, 31), D(2027, 1, 4), D(2027, 2, 19), D(2027, 2, 26))], [False, False, True, True, False, False, True])

    def test_new_year(self):
        D = dt.date
        for s, ref, want in (("12/31", D(2027, 1, 1), D(2026, 12, 31)), ("12/31", D(2027, 1, 4), D(2026, 12, 31)), ("1/4", D(2027, 1, 5), D(2027, 1, 4)), ("12/31", D(2026, 12, 31), D(2026, 12, 31)),
                             ("1/4", D(2026, 12, 31), D(2027, 1, 4)), ("12/28", D(2026, 12, 29), D(2026, 12, 28)), ("6/30", D(2027, 7, 1), D(2027, 6, 30)), ("7/1", D(2027, 6, 30), D(2027, 7, 1))):
            self.assertEqual(gate.md(s, ref), want, (s, ref))
        # 元旦那期：市場日期是去年 12/31，布蘭特剛好換成 3 月合約，兩邊一致就不該擋
        mo = at("morning.json", "0415039")
        prev = json.loads(json.dumps(mo))
        prev["date"], prev["markets"]["brent"] = "2026-12-31", {"close": 90.3, "chgPct": 0.2, "date": "12/30"}
        mo["date"], mo["markets"] = "2027-01-01", {"brent": {"close": 87.6, "chgPct": -0.44, "date": "12/31"}, "spx": {"close": 7400.0, "chgPct": 0.1, "date": "12/31"}}
        truth = {"brent": {"date": "2026-12-31", "close": 87.61, "chgPct": -0.43}, "spx": {"date": "2026-12-31", "close": 7450.0, "chgPct": 0.78}}
        self.assertEqual([x["where"] for x in gate.check_morning(mo, prev, truth).blocks() if x["where"].startswith("markets")], ["markets.spx"])
        # 1/5 那期漏改、還停在去年的數字：要換成新的
        mo["date"] = "2027-01-05"
        self.assertEqual(gate.fill(mo, {"spx": {"date": "2027-01-04", "close": 7460.0, "chgPct": 0.1}})[0]["markets"]["spx"]["date"], "1/4")

    def test_paper_moves_to_new_contract(self):
        c, p, _ = self.REAL[1]
        mo = at("morning.json", c)
        mo["date"], mo["markets"]["brent"] = "2026-12-30", {"close": 87.6, "chgPct": -0.44, "date": "12/29"}      # 改報 3 月合約
        rep = gate.check_morning(mo, at("morning.json", c), {"brent": {"date": "2026-12-29", "close": 87.61, "chgPct": -0.43}})
        self.assertEqual([x for x in rep.blocks() if x["where"] == "markets.brent"], [])


class Record(unittest.TestCase):
    """關卡改過檔案的早上，「已推播」也要記得進去（12/28、12/29 沒記到）"""

    def test_push_is_recorded(self):
        for wf in ("morning-push", "daily-update"):
            y = (ROOT / f".github/workflows/{wf}.yml").read_text(encoding="utf-8")
            step = textwrap.dedent(y.split("- name: 記下已推播", 1)[1].split("run: |\n", 1)[1].split("\n      - ", 1)[0])
            with tempfile.TemporaryDirectory() as t:
                run = lambda c, d=t: subprocess.run(["bash", "-e", "-c", c], cwd=d, capture_output=True, text=True)
                run("git init -q --bare r.git; git clone -q r.git a; cd a; git config user.name x; git config user.email x@x; for f in morning data push_state; do echo 1 > $f.json; done; git add .; git commit -qm i; git push -q -u origin HEAD")
                a = Path(t) / "a"
                for f in ("morning", "data", "push_state"):
                    (a / f"{f}.json").write_text("2")
                run(step.replace("sleep 5", "sleep 0"), a)
                self.assertEqual(run("git --git-dir r.git show HEAD:push_state.json").stdout, "2", wf)
                self.assertEqual(run("git --git-dir r.git show HEAD:morning.json").stdout, "1\n", wf)      # 只記推播，不順手改別的


if __name__ == "__main__":
    unittest.main()
