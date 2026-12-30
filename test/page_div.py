"""股利分頁的端對端測試：真的開瀏覽器操作，時間固定，股利資料用 test/fixture_div.json（固定一份，每天更新不會影響結果）。
人名（甲乙丙）和股數全部是編的，和任何人的持股無關。
需要 playwright 與 Chrome。執行：python test/page_div.py [Chrome 路徑]"""
import base64
import functools
import http.server
import json
import re
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
CHROME = sys.argv[1] if len(sys.argv) > 1 else "/usr/bin/google-chrome"
KEY = "zs-war-room-v1"
P = lambda n, *h, **k: {"n": n, "h": list(h), **k}  # noqa: E731
H = lambda c, n, q, t="stock", **k: {"c": c, "n": n, "t": t, "q": q, "cost": 10, **k}  # noqa: E731
SEED = {"tab": 0, "itab": 0, "saved": "x", "p": [
    P("甲", H("2330", "台積電", 200), H("0050", "元大台灣50", 4000, "etf")),
    P("乙", H("2454", "聯發科", 1000)), P("丙")]}
FIX = json.loads((ROOT / "test/fixture_div.json").read_text(encoding="utf-8"))
LOAD = lambda f: json.loads((ROOT / f).read_text(encoding="utf-8"))  # noqa: E731
passed = []


def check(name, cond, info=""):
    if not cond:
        raise SystemExit(f"✕ {name}\n   {info}")
    passed.append(name)
    print("✓", name)


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def serve(folder):
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(folder)))
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{s.server_address[1]}/index.html"


def main():
    url = serve(ROOT)
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])

        def page(seed=SEED, block=(), swap=None, cloud=None, base=url, token=False, now="2026-12-29T10:00:00+08:00"):
            c = b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, locale="zh-TW", timezone_id="Asia/Taipei")

            def route(r):
                u = r.request.url
                if "api.github.com" in u and cloud is not None:
                    if r.request.method == "PUT":
                        cloud.append(json.loads(base64.b64decode(json.loads(r.request.post_data)["content"]).decode()))
                        return r.fulfill(json={"content": {"sha": "2"}})
                    return r.fulfill(json={"sha": "1", "content": base64.b64encode(json.dumps({"p": cloud[-1]["p"], "saved": "雲端"}).encode()).decode()})
                if "127.0.0.1" not in u or any(x in u for x in block):
                    return r.abort()
                for k, v in {**FIX, **(swap or {})}.items():
                    if u.endswith(k):
                        return r.fulfill(json=v)
                return r.continue_()
            c.route("**/*", route)
            if seed:
                c.add_init_script(f"if(!localStorage.getItem('{KEY}'))localStorage.setItem('{KEY}',{json.dumps(json.dumps(seed))})")
            if token:
                c.add_init_script("localStorage.setItem('zs-gh-token','test-only')")
            g = c.new_page()
            g.errs = []
            g.on("pageerror", lambda e: g.errs.append(str(e)))
            g.clock.set_fixed_time(now)
            g.goto(base)
            g.wait_for_timeout(700)
            return g
        T = lambda g, s: re.sub(r"\s+", " ", g.locator(s).inner_text())  # noqa: E731
        store = lambda g: g.evaluate(f"JSON.parse(localStorage.getItem('{KEY}'))")  # noqa: E731

        def edit_q(g, i, q):
            g.locator("[data-go=hold]").click()
            g.locator("[data-a=edit]").click()
            g.locator("[data-k=q]").nth(i).fill(str(q))
            g.locator("[data-a=save]").click()
            g.locator("[data-go=today]").click()

        print("— 第一屏")
        g = page()
        t = T(g, "#dnext")
        check("下一筆是台積電 1/7 入帳 1,400 元、12/10 已除息", all(x in t for x in ("1,400 元", "台積電", "入帳 1/7（四）", "除息 12/10（四）", "已除息，等入帳")), t)
        box = g.locator("#dnext .ds").bounding_box()
        check("手機第一屏不用捲就看得到", box["y"] + box["height"] < 844 - 70, box)
        check("今年已入帳：台積電 (5+6+6+7)×200＋0050 1.6×4000＝11,200", "2026 年已入帳約 11,200" in t, t)
        check("沒填買進日的，第一屏就說清楚", "2 檔沒填買進日，先當作整年都持有" in t, t)
        check("未來一年：台積電 (7+9+6+7)×200＋0050 1.6×4000＝12,200", "未來 12 個月約 12,200" in t, t)
        check("再來是推估的 0050，不寫死日期", "再來大概是 照去年推估 元大台灣50 約 1 月" in t and "約 4,000 元" in t, t)
        g.locator(".dtop [data-t='1']").click()
        t = T(g, "#dnext")
        check("換人，各看各的：聯發科 1/29 入帳 24,500，1/4 收盤前持有就領得到", all(x in t for x in ("乙的下一筆", "24,500", "入帳 1/29（五）", "除息 1/5（二）", "1/4（一）收盤前持有就領得到")), t)
        g.locator(".dtop [data-t='2']").click()
        t = T(g, "#dnext")
        check("沒有持股：看到的是怎麼開始", "從輸入持股開始" in t and "元 " not in t, t)

        print("— 舊功能還在")
        check("大盤", re.search(r"\d{2},\d{3}\.\d\d", T(g, "#mk")), T(g, "#mk"))
        for tab, sel, n in (("hold", "#ctl button", 2), ("calc", "#wqs button", 3), ("watch", "#wl details", 9), ("news", "#intel .card", 1)):
            g.locator(f"[data-go={tab}]").click()
            check(f"{tab} 分頁", g.locator(sel).count() >= n and g.locator(sel).first.is_visible())
        check("可以搜尋全市場", "可搜尋" in g.locator("#un").inner_text() or "可搜尋" in g.evaluate("document.getElementById('un').textContent"))

        print("— 從零輸入")
        g.locator("[data-go=today]").click()
        g.locator("#dnext [data-edit]").click()
        for c, q in (("0056", 10000), ("0050", 1000)):
            g.locator("[data-a=add]").click()
            g.locator("[data-k=c]").first.fill(c)
            g.locator("[data-k=c]").first.press("Tab")
            g.locator("[data-k=q]").first.fill(str(q))
        g.locator("[data-a=save]").click()
        g.locator("[data-go=today]").click()
        t = T(g, "#dnext")
        check("輸入後立刻有下一筆（標明推估）；同時還有的另一檔也列出", all(x in t for x in ("8,660", "元大高股息", "照去年推估", "約 1 月", "約 2 月", "差不多同時還有元大台灣50 約 1,000 元")), t)

        print("— 股利分頁")
        g.locator("[data-go=div]").click()
        g.wait_for_timeout(600)
        g.locator("section[data-v=div] [data-t='1']").click()
        t = T(g, "#dahead")
        check("要在 1/4 收盤前持有（1/5 除息，元旦連假後第一天）", "1/5（二）除息，1/4（一）收盤前持有才領得到" in t, t)
        check("單筆達 2 萬：二代健保最多扣 517 元", "二代健保最多扣 517 元" in t, t)
        g.locator("section[data-v=div] [data-t='0']").click()
        t = T(g, "#dahead")
        check("台積電 3/11 那筆用公司宣布的日期並標明來源", "3/11" in t and "Yahoo 股市" in t and "約 1,800 元" in t, t)
        months = g.eval_on_selector_all(".cf button", "a=>a.map(x=>+(x.getAttribute('aria-label').match(/約 ([\\d,]+) 元/)[1].replace(/,/g,'')))")
        check("逐月加總＝全年", sum(months) == 12200, months)
        t = T(g, "#dflow").replace(" ", "")
        check("已公告 3,200、推估 9,000 分開標", "已公告或已決議3,200" in t and "照去年推估9,000" in t, t)
        g.locator(".cf button").nth(1).click()
        check("點 2 月看明細", "2027 年 2 月，約 4,000 元" in T(g, "#dflow"), T(g, "#dflow"))

        print("— 加減碼")
        edit_q(g, 0, 1000)
        t = T(g, "#dnext")
        check("加碼到 1,000 股：已除息的 1/7 仍是 1,400、今年已入帳不變", "1,400 元" in t and "已入帳約 11,200" in t, t)
        check("未來的立刻變：1,400＋(9+6+7)×1000＋6,400", "未來 12 個月約 29,800" in t, t)
        g.locator("[data-go=div]").click()
        g.locator("[data-relock]").click()
        check("更正打錯的股數：一鍵改用現在的股數", "30,400" in T(g, "#dgot"), T(g, "#dgot"))
        g.locator("#dgot summary").click()
        g.locator("#dgot [data-q='2330|20260317']").click()
        g.locator("#dq").fill("50")
        g.locator("[data-qok]").click()
        check("改某一次的當時股數：少 950×6＝5,700", "24,700" in T(g, "#dgot"), T(g, "#dgot"))
        dv = store(g)["p"][0]["dv"]
        g.reload()
        g.wait_for_timeout(700)
        check("重新整理後還在", store(g)["p"][0]["dv"] == dv and "24,700" in T(g, "#dgot"))

        print("— 每檔紀錄")
        g.locator("#dqs").fill("中華電")
        g.locator("#dpk [data-c='2412']").click()
        t = T(g, "#dhist")
        check("查沒有持有的標的：中華電 2026 年 5 元多，附逐次紀錄", "2026" in t and re.search(r"5\.\d+ 元", t), t)
        g.locator("#dhist details summary").click()
        check("逐次：除息、入帳、填息", "2026/7/9" in T(g, "#dhist"), T(g, "#dhist"))
        g.locator("#dqs").fill("寶雅")
        g.locator("#dpk [data-c='5904']").click()
        t = T(g, "#dhist")
        check("寶雅 2026/8 一拆十：舊股利換算成現在的一股", "已換算成現在的一股" in t and not re.search(r"\b2\d(\.\d+)? 元", t), t)

        print("— 隱藏金額")
        g.locator("#bHide").click()
        leak = g.evaluate("""()=>{const bad=[];document.querySelectorAll('#dnext,#dahead,#dflow,#dgot').forEach(r=>{const w=document.createTreeWalker(r,4);while(w.nextNode()){const n=w.currentNode;
          if(/\\d,\\d{3}/.test(n.data)&&!n.parentElement.closest('.amt'))bad.push(n.data)}
          r.querySelectorAll('[aria-label],[title]').forEach(x=>{for(const k of['aria-label','title'])if(/\\d,\\d{3}/.test(x.getAttribute(k)||''))bad.push(x.getAttribute(k))})});return bad}""")
        check("沒有任何金額漏出來（含報讀標籤）", leak == [], leak)
        check("到這裡沒有程式錯誤", g.errs == [], g.errs)
        saved = store(g)
        g.context.close()

        print("— 換一天看")
        g = page(now="2027-01-04T10:00:00+08:00")
        g.locator(".dtop [data-t='1']").click()
        check("除息前一天：寫「今天收盤前持有」", "今天收盤前持有就領得到" in T(g, "#dnext"), T(g, "#dnext"))
        g.locator(".dtop [data-t='0']").click()
        check("新年還沒有任何一筆入帳：顯示去年全年，不是 0", "2026 年共入帳約 11,200" in T(g, "#dnext"), T(g, "#dnext"))
        g.context.close()
        g = page(now="2027-01-04T20:30:00+08:00")
        g.locator(".dtop [data-t='1']").click()
        check("除息前一天晚上（已收盤）：不能再叫人「收盤前」持有", "今天收盤時已持有就領得到" in T(g, "#dnext"), T(g, "#dnext"))
        g.context.close()
        g = page(now="2027-01-08T10:00:00+08:00")
        t = T(g, "#dnext")
        check("最近的只有推估時：先列推估，另外附上已經確定的那筆", all(x in t for x in ("元大台灣50", "照去年推估", "已經確定的 已公告 台積電 3/11（四）除息", "3/10（三）收盤前持有才領得到")), t)
        check("新的一年從 1/7 那筆算起", "2027 年已入帳約 1,400" in t, t)
        g.locator("[data-go=div]").click()
        check("超過 5 天沒更新會說", "超過 5 天沒有更新" in T(g, "section[data-v=div]"), "")
        g.context.close()

        print("— 006208 分割（2027/2/23）")
        d = LOAD("data.json")
        d["asOf"] = "2027-02-24"
        d["stocks"]["006208"] = {**d["stocks"].get("006208", {}), "price": 36.0, "date": "2027-02-24"}
        g = page(seed={"tab": 0, "itab": 0, "p": [P("甲", H("006208", "富邦台50", 1000, "etf")), P("乙"), P("丙")]}, swap={"data.json": d}, now="2027-02-24T21:00:00+08:00")
        t0 = T(g, "#dnext")
        check("分割前買的：提醒換算；換算前後，未來一年的股利一樣", "已分割" in T(g, "#todo") and "未來 12 個月約 8,630" in t0, t0)
        g.locator("[data-split]").click()
        check("按了換算：6,000 股，股利不變", store(g)["p"][0]["h"][0]["q"] == 6000 and "未來 12 個月約 8,630" in T(g, "#dnext"), T(g, "#dnext"))
        g.locator(".dtop [data-t='1']").click()
        g.locator("#dnext [data-edit]").click()
        g.locator("[data-a=add]").click()
        g.locator("[data-k=c]").first.fill("006208")
        g.locator("[data-k=c]").first.press("Tab")
        g.locator("[data-k=q]").first.fill("6000")
        g.locator("[data-a=save]").click()
        g.locator("[data-go=today]").click()
        check("分割後才買的：不會被要求換算，股利也不會多算 6 倍", "已分割" not in T(g, "#todo") and "未來 12 個月約 8,630" in T(g, "#dnext"), T(g, "#todo") + T(g, "#dnext"))
        check("沒有程式錯誤", g.errs == [], g.errs)
        g.context.close()

        print("— 資料抓不到")
        g = page(block=("dividends.json",))
        t = T(g, "#dnext")
        check("讀不到股利資料：明說，不顯示數字", "讀不到股利資料" in t and not re.search(r"\d", t), t)
        check("其他功能照常", "持股市值" in T(g, "#asset") and re.search(r"\d{2},\d{3}\.\d\d", T(g, "#mk")))
        edit_q(g, 0, 300)
        check("這時存檔也不會出錯", g.errs == [] and store(g)["p"][0]["h"][0]["q"] == 300, g.errs)
        g.context.close()
        g = page(block=("dividends-hist.json",))
        g.locator("[data-go=div]").click()
        g.wait_for_timeout(500)
        t = T(g, "#dhist")
        check("只有歷史檔讀不到：近兩年照樣看得到，並說明", "更早的紀錄讀不到" in t and "2026" in t and "1,400" in T(g, "#dahead"), t)
        g.context.close()

        print("— 不在資料範圍的標的")
        g = page(seed={"tab": 0, "itab": 0, "p": [P("甲", H("2881A", "富邦特", 1000)), P("乙", H("2881A", "富邦特", 1000), H("0056", "元大高股息", 1000, "etf")), P("丙")]})
        t = T(g, "#dnext")
        check("只有特別股：說沒有收錄，不寫成 0 元", "沒有收錄股利資料" in t and "已入帳約 — " in t and "0 元" not in t, t)
        g.locator(".dtop [data-t='1']").click()
        check("混著持有：總額標明不含哪一檔", "不含富邦特（沒有收錄）" in T(g, "#dnext"), T(g, "#dnext"))
        g.context.close()

        print("— 同步與退版")
        cloud = [{"p": saved["p"]}]
        g = page(seed=None, cloud=cloud, token=True)
        check("新裝置從雲端載入，股利一樣", "24,700" in T(g, "#dnext"), T(g, "#dnext"))
        g.context.close()
        with tempfile.TemporaryDirectory() as old:
            for f in ("index.html", "core.js"):
                Path(old, f).write_bytes(subprocess.run(["git", "show", f"2b4a06a:{f}"], capture_output=True, check=True, cwd=ROOT).stdout)
            for f in ("data.json", "universe.json", "events.json", "bench.json", "lookthrough.json", "insights.json"):
                Path(old, f).write_bytes((ROOT / f).read_bytes())
            g = page(seed=None, cloud=cloud, token=True, base=serve(old))
            g.locator("[data-go=hold]").click()
            g.locator("[data-a=edit]").click()
            g.locator("[data-k=q]").first.fill("1001")
            g.locator("[data-a=save]").click()
            g.wait_for_timeout(300)
            check("退回沒有股利的舊版再存檔，股利紀錄原樣保留", len(cloud) == 2 and cloud[-1]["p"][0]["dv"] == dv and cloud[-1]["p"][0]["h"][0]["q"] == 1001)
            g.context.close()
        b.close()
    print(len(passed), "項通過")


if __name__ == "__main__":
    main()
