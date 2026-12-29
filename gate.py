"""發布前關卡：晚報（insights.json）與晨報（morning.json）推送之前先跑這支。

原則：寧可少發一點，也不要發錯。
- block：這一則不能發（那則評語、新聞、警示會被拿掉）；整份都不能發時回傳碼 2。
- warn ：可以發，但要改寫或補來源；留在紀錄裡。

用法
  python gate.py evening                 檢查 insights.json 對 data.json
  python gate.py evening --fix           把 block 的項目拿掉，寫回 insights.json
  python gate.py morning [--fix]         檢查 morning.json
只用標準函式庫，沒有網路連線，也不會用到任何金鑰。
"""
import datetime as dt
import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

TW = dt.timezone(dt.timedelta(hours=8))
N = r"([\d,]+(?:\.\d+)?)"


def num(s):
    return float(s.replace(",", ""))


def shown_tol(s):
    """顯示到小數第幾位，就容許那一位的一個單位（四捨五入與截斷都算對）。"""
    d = len(s.split(".")[1]) if "." in s else 0
    return 10 ** -d * 1.001


class Report:
    def __init__(self):
        self.items = []
        self.checked = 0      # 實際比對過的數字個數
        self.spans = {}       # 比對過的數字位置，稽核時用來找「沒被檢查到的數字」

    def saw(self, where, m, g):
        self.checked += 1
        self.spans.setdefault(where, []).append(m[g])

    def add(self, level, rule, where, msg):
        self.items.append({"level": level, "rule": rule, "where": where, "msg": msg})

    def blocks(self, prefix=""):
        return [x for x in self.items if x["level"] == "block" and x["where"].startswith(prefix)]


# ------------------------------------------------------------------ 晚報：個股評語
FUTURE = re.compile(r"觀察|留意|先看|關鍵在|能否|後續看|是突破關鍵")
MA = {"5日線": "ma5", "五日線": "ma5", "月線": "ma20", "季線": "ma60"}
NEG = re.compile(r"未|尚未|仍待|難|若|待|能否|前|挑戰|逼近|貼近|略|回測|附近|接近|不遠")


def past_part(t):
    """評語裡「觀察…」以後是展望，不拿來比對事實。"""
    m = FUTURE.search(t)
    return t[:m.start()] if m else t


def check_comment(code, t, d, rep, where, prose=False):
    """prose=True 用在反方論點：只核對均線、五日漲跌、量比與本益比，不判斷收盤價與位置。"""
    t0 = t
    t = re.sub(r"(\d)\s*日線", r"\1日線", t).replace("五日線", "5日線")
    t = re.sub(r"(近\s*)?5\s*日(?!線|均)", "五日", t)
    if d.get("price") is None:
        return
    # 收盤價
    m = None if prose else re.search(rf"(?:收|市價)\s*{N}\s*元", t) or re.match(rf"\s*{N}\s*元", t)
    if m:
        rep.saw(where, m, 1)
    if m and abs(num(m[1]) - d["price"]) > shown_tol(m[1]) * 0.51:
        rep.add("block", "數字對不上", where, f"收盤寫 {m[1]}，data.json 是 {d['price']}")
    # 五日
    for m in re.finditer(r"(?:五日|週)(?:仍|累|重|再|報酬|續)*(漲|跌|挫)(約|逾|近)?\s*([\d.]+)\s*%", t):
        v = num(m[3]) * (1 if m[1] == "漲" else -1)
        r = d.get("ret5")
        if r is None:
            continue
        rep.saw(where, m, 3)
        ok = abs(v - r) <= max(shown_tol(m[3]), 0.51) or (m[2] == "逾" and abs(r) >= abs(v) and r * v > 0 and abs(r) - abs(v) < 1.5)
        if not ok:
            rep.add("block", "數字對不上", where, f"五日寫 {v:+g}%，data.json 是 {r:+g}%")
    # 單日漲跌
    u = re.sub(r"(?:五日|週)[^，。；、]*%", "", t)
    u = re.split(r"年增|月增|月減|年減|營收", u)[0]
    m = re.search(r"(漲|跌|挫)(?:停)?(約|逾|近)?\s*([\d.]+)\s*%", u)
    if m and d.get("chg") is not None and not prose:
        rep.saw(where, m, 3)
        v = num(m[3]) * (1 if m[1] == "漲" else -1)
        if abs(v - d["chg"]) > shown_tol(m[3]):
            rep.add("block", "數字對不上", where, f"單日寫 {v:+g}%，data.json 是 {d['chg']:+g}%")
    # 均線數字
    for m in re.finditer(rf"(5日線|月線|季線)\s*[（(]?\s*(?:約|為)?\s*{N}(?!\s*[%％倍成日])(\s*[–-]\s*{N})?", t):
        k, v = MA[m[1]], num(m[2])
        if d.get(k) is None or m[3]:
            continue
        rep.saw(where, m, 2)
        if abs(v - d[k]) > max(shown_tol(m[2]), d[k] * 0.0012):
            rep.add("block", "數字對不上", where, f"{m[1]}寫 {m[2]}，data.json 是 {d[k]}")
    # 量比（data.json 的 volr 是「今天量 ÷ 近 20 日均量」）
    m = re.search(r"量[^，。；%元]{0,12}?([\d.]+)\s*倍", t)
    if m and d.get("volr") is not None:
        rep.saw(where, m, 1)
    if m and d.get("volr") is not None and abs(num(m[1]) - d["volr"]) > max(shown_tol(m[1]), 0.06):
        rep.add("block", "數字對不上", where, f"量比寫 {m[1]} 倍，data.json 是 {d['volr']}")
    if re.search(r"(5|五)\s*日均量", t0):
        rep.add("block", "量的定義錯", where, "data.json 的量比是對 20 日均量，不是 5 日均量")
    # 本益比
    m = re.search(r"本益比(?:僅|只|仍|降至|高達|約|近|逾|不到)*\s*([\d.]+)\s*倍", t)
    if m and d.get("pe"):
        rep.saw(where, m, 1)
        v, pe = num(m[1]), d["pe"]
        w = re.search(r"本益比[^\d]*(近|逾|不到)", t)
        tol = 0.51 if "." not in m[1] else 0.051
        ok = abs(v - pe) <= tol or (w and w[1] == "逾" and v <= pe < v * 1.1) or (w and w[1] != "逾" and v * 0.95 <= pe <= v)
        if not ok:
            rep.add("block", "數字對不上", where, f"本益比寫 {m[1]}，data.json 是 {d['pe']}")
    if prose:
        return
    # 位置：說站上卻在線下，或說跌破卻在線上
    p = past_part(t)
    for cl in re.split(r"[，。；、]|但|，", p):
        for lab, k in (("5日線", "ma5"), ("月線", "ma20"), ("季線", "ma60")):
            if lab not in cl or d.get(k) is None:
                continue
            head = cl[:cl.index(lab)]
            up = re.search(r"(站上|站回|站穩|收復|守住|守在|突破)[^，。；]*$", head)
            dn = re.search(r"(跌破|失守|低於)[^，。；]*$", head)
            if NEG.search(head) or re.search(r"(得而復失|未過|未收復|尚未|壓|附近|止穩)", cl):
                continue
            gap = d["price"] / d[k] - 1
            if up and gap < -0.002 or dn and gap > 0.002:
                rep.add("block", "位置說反", where, f"「{cl.strip()}」，但收盤 {d['price']}、{lab} {d[k]}")
    if "空頭排列" in p and d.get("ma60") and not (d["ma5"] <= d["ma20"] <= d["ma60"]):
        rep.add("block", "位置說反", where, f"寫空頭排列，但均線是 {d['ma5']}/{d['ma20']}/{d['ma60']}")


def check_market_text(t, m, rep, where="market"):
    g = re.search(rf"收(?:盤)?\s*{N}\s*點", t)
    if g:
        rep.saw(where, g, 1)
    if g and abs(num(g[1]) - m["idx"]) > 1.01:
        rep.add("block", "數字對不上", where, f"指數寫 {g[1]}，data.json 是 {m['idx']}")
    g = re.search(r"(漲|跌|[＋+\-−-])\s*([\d.]+)\s*%", t)
    if g:
        rep.saw(where, g, 2)
        v = num(g[2]) * (1 if g[1] in "漲＋+" else -1)
        if abs(v - m["chg"]) > shown_tol(g[2]):
            rep.add("block", "數字對不上", where, f"漲跌寫 {v:+g}%，data.json 是 {m['chg']:+g}%")
    prev = m["idx"] / (1 + m["chg"] / 100)
    g = re.search(rf"(漲|跌|重挫|挫)\s*{N}\s*點", re.sub(r"[^，。；]*(一度|盤中)[^，。；]*", "", t))
    if g:
        rep.saw(where, g, 2)
    if g and abs(num(g[2]) - abs(m["idx"] - prev)) > 6:
        rep.add("block", "數字對不上", where, f"點數寫 {g[2]}，換算約 {abs(m['idx'] - prev):.0f}")
    g = re.search(r"(?:負乖離|下方)[^\d，。；]{0,8}([\d.]+)\s*%", t)
    if g:
        rep.saw(where, g, 1)
    if g and abs(num(g[1]) + m["bias"]) > max(shown_tol(g[1]), 0.51 if "." not in g[1] else 0):
        rep.add("block", "數字對不上", where, f"季線乖離寫 {g[1]}%，data.json 是 {m['bias']}%")


# ------------------------------------------------------------------ 晚報：新聞、財報
WIRE = r"(AP|Reuters|路透|美聯社|中央社|Bloomberg|彭博)"
OWN = {"cna.com.tw": "中央社", "reuters.com": "Reuters", "apnews.com": "AP", "bloomberg.com": "Bloomberg"}
SAMEDAY = re.compile(r"今日|今天|尾盤")
PRIVATE = re.compile(r"(我|哥哥|弟弟|媽媽|爸爸|家人|航員)[^，。；]{0,6}(持有|持股|買進|成本)|持股(股數|成本|占比)|未實現損益|\d+\s*股(?!東)")
ADVICE = re.compile(r"(建議|應|宜|可)(逢低|分批)?(買進|賣出|加碼|減碼|布局)|分批布局|適合[^，。；]{0,6}長期持有")


def days(a, b):
    return (dt.date.fromisoformat(a) - dt.date.fromisoformat(b)).days


def check_news(n, day, rep, where, seen):
    txt = n.get("title", "") + "。" + n.get("summary", "") + "。" + n.get("impact", "")
    age = days(day, n["date"]) if n.get("date") else None
    if age is None:
        rep.add("block", "缺日期", where, "新聞沒有日期")
    elif age < 0:
        rep.add("block", "日期不合理", where, f"新聞日期 {n['date']} 晚於資料日 {day}")
    elif age > 6:
        rep.add("block", "舊聞當新聞", where, f"來源是 {n['date']}，已經 {age} 天，超過「近一週」")
    if age and age > 0:
        m = SAMEDAY.search(n.get("summary", ""))
        if m and not re.search(r"(美東|美國時間|\d{1,2}/\d{1,2})[^。]*" + m[0], n.get("summary", "")):
            rep.add("block", "來源不可能支持", where, f"來源是 {n['date']} 的文章，摘要卻寫「{m[0]}」發生的事")
    if n.get("url") in seen:
        rep.add("block", "重複內容", where, f"同一個連結在 {seen[n['url']]} 用過")
    src, host = n.get("source", ""), urlparse(n.get("url", "")).hostname or ""
    w = re.search(WIRE, src)
    if w and not re.search(r"轉載|引", src) and not any(host.endswith(k) and v in src for k, v in OWN.items()):
        rep.add("block", "歸因未確認", where, f"來源寫「{src}」，網域是 {host}；沒有寫明轉載就不能掛通訊社名稱")
    if not n.get("url"):
        rep.add("warn", "沒有連結", where, "沒有可以核對的網址")


def check_text(t, rep, where):
    if PRIVATE.search(t):
        rep.add("block", "疑似持股資訊", where, "出現持股、成本或誰持有的字眼：" + PRIVATE.search(t)[0])
    if ADVICE.search(t):
        rep.add("block", "像買賣建議", where, "「" + ADVICE.search(t)[0] + "」")
    if re.search(r"(Fed|聯準會|官員|點陣圖)[^。]*半碼|半碼[^。]*(Fed|聯準會|點陣圖)", t) and "央行" not in t:
        rep.add("block", "利率單位", where, "Fed 以 1 碼（0.25）為單位；half-point 是 2 碼，不是半碼")


def bare(t):
    """文字裡的數字（去掉日期、代碼、期別這類不是主張的數字）。"""
    t = re.sub(r"\d{4}-\d\d-\d\d|\d{1,2}/\d{1,2}|\d+\s*(月|日|年|季|點半|時)|Q\d|S&P\s*500|標普\s*500|台灣\s*50|0050|0056|006208|009816|00\d{3}A|前\s*\d+", " ", t)
    return re.findall(r"\d[\d,]*(?:\.\d+)?", t)


def check_facts(text, facts, rep, where):
    """schema 2：每個數字都要在 facts 找得到，而且附原文片段（20 字以內）。沒有就不能寫。"""
    pool = " ".join(str(f.get("n", "")) + " " + str(f.get("quote", "")) for f in facts or []).replace(",", "")
    miss = [n for n in bare(text) if n.replace(",", "") not in pool]
    if miss:
        rep.add("block", "數字沒有原文片段", where, "找不到出處：" + "、".join(miss[:5]))
    if any(not f.get("quote") for f in facts or []):
        rep.add("block", "數字沒有原文片段", where, "facts 有一項沒有附原文")
    if any(len(str(f.get("quote", ""))) > 20 for f in facts or []):
        rep.add("block", "引文太長", where, "原文片段請在 20 字以內")


def turnover(t):
    """本期談到的「當天成交值」（億元）。"""
    return [num(x) for x in re.findall(rf"成交(?:值|量)?(?:縮至|約|僅|放大至|金額|略增|、)*\s*{N}\s*億", t)]


def check_evening(ins, data, history=(), now=None):
    """history：前幾期 insights（新到舊）。"""
    rep = Report()
    day = ins.get("date")
    if day != data.get("asOf"):
        rep.add("block", "資料日不符", "all", f"insights {day}，data.json {data.get('asOf')}")
        return rep
    check_market_text(ins.get("market", ""), data["market"], rep)
    for c, d in data["stocks"].items():
        t = ins.get("comments", {}).get(c)
        if not t:
            rep.add("warn", "缺評語", f"comments.{c}", "沒有評語")
            continue
        check_comment(c, t, d, rep, f"comments.{c}")
        check_text(t, rep, f"comments.{c}")
    seen, per = {}, {}
    for h in history:
        if days(day, h["date"]) > 14:
            continue
        for n in h.get("news", []):
            seen.setdefault(n.get("url"), h["date"])
        for e in h.get("earnings", []):
            per.setdefault((e["code"], re.sub(r"\D", "", e["period"])[:2]), h["date"])
    for i, n in enumerate(ins.get("news", [])):
        check_news(n, day, rep, f"news.{i}", {k: v for k, v in seen.items() if k})
        if ins.get("schema") == 2:
            check_facts(n.get("title", "") + "。" + n.get("summary", ""), n.get("facts"), rep, f"news.{i}")
        check_text(n.get("title", "") + "。" + n.get("summary", "") + "。" + n.get("impact", ""), rep, f"news.{i}")
    for i, e in enumerate(ins.get("earnings", [])):
        k = (e["code"], re.sub(r"\D", "", e["period"])[:2])
        if ins.get("schema") == 2:
            check_facts("。".join(e.get("points", [])), e.get("facts"), rep, f"earnings.{i}")
        if k in per:
            rep.add("block", "重複內容", f"earnings.{i}", f"{e['name']} {e['period']} 在 {per[k]} 講過了")
    for i, b in enumerate(ins.get("bear", [])):
        for j, t in enumerate([b.get("thesis", ""), *b.get("risks", []), b.get("watch", "")]):
            check_text(t, rep, f"bear.{i}")
            if b.get("code") in data["stocks"]:
                check_comment(b["code"], t, data["stocks"][b["code"]], rep, f"bear.{i}", prose=True)
    v = turnover(ins.get("market", "")) + [x for n in ins.get("news", []) if n.get("date") == day for x in turnover(n.get("summary", ""))]
    if v and max(v) / min(v) - 1 > 0.0008 and max(v) / min(v) < 1.2:
        rep.add("block", "同一天兩個數字", "market", f"成交值前後寫了 {sorted(set(v))}")
    return rep


# ------------------------------------------------------------------ data.json 自己對不對
def check_data(data, prev):
    """今天的收盤 ÷ 上一個交易日的收盤，要等於今天寫的漲跌幅。來源少抓一天時，這裡會接不起來。
    prev 必須是前一個交易日的 data.json。除權息、分割會被標成提醒，不會被當成錯。"""
    rep = Report()
    m, pm = data["market"], prev["market"]
    if abs((m["idx"] / pm["idx"] - 1) * 100 - m["chg"]) > 0.03:
        rep.add("block", "資料少一天", "market", f"指數寫 {m['chg']}%，由前一日換算是 {(m['idx'] / pm['idx'] - 1) * 100:.2f}%")
    for c, d in data["stocks"].items():
        q = prev["stocks"].get(c)
        if d.get("date") and d["date"] != data["asOf"]:
            rep.add("block", "日期混在一起", f"stocks.{c}", f"這一檔是 {d['date']}，整份標的是 {data['asOf']}")
        if not q or not q.get("price") or d.get("chg") is None or d.get("stale") or q.get("stale"):
            continue
        real = (d["price"] / q["price"] - 1) * 100
        if abs(real) > 11:
            rep.add("warn", "價格基準改變", f"stocks.{c}", "可能是分割或減資，漲跌幅不適用")
        elif abs(real - d["chg"]) > 0.06:
            rep.add("block", "資料少一天", f"stocks.{c}", f"漲跌寫 {d['chg']}%，由前一日收盤換算是 {real:.2f}%")
    return rep


# ------------------------------------------------------------------ 晨報
NAME = {"twse": "台股加權", "spx": "S&P 500", "ndx": "Nasdaq", "dji": "Dow", "sox": "費半", "tsm": "台積電ADR", "brent": "Brent", "twd": "新台幣"}


def md(s, ref):
    """「12/31」補上年份：取離 ref 最近的那一年，元旦前後才不會差一年。"""
    a, b = map(int, s.split("/"))
    d = dt.date(ref.year, a, b)
    return d if abs((d - ref).days) < 180 else d.replace(year=d.year + (1 if d < ref else -1))


def rolling(d):
    """布蘭特近月合約月底到期，Yahoo 會比媒體早幾天跳到下個月，一差就是兩三美元（12/24 起的那幾天就是）。"""
    return ((d.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - d).days <= 8


def check_morning(mo, prev=None, truth=None, now=None):
    """prev：前一期 morning.json。truth：market_truth.py 另外抓的收盤 {key: {close, chgPct, date}}，沒有就跳過。"""
    rep = Report()
    today = dt.date.fromisoformat(mo["date"])
    mk, pm = mo.get("markets", {}), (prev or {}).get("markets", {})
    for k, lab in NAME.items():
        x = mk.get(k)
        if not x:
            rep.add("warn", "缺市場欄位", f"markets.{k}", f"{lab} 沒有數字，門檻警示不會觸發")
            continue
        t, p = (truth or {}).get(k), pm.get(k)
        same = bool(t) and md(x["date"], today) == dt.date.fromisoformat(t["date"])
        # 新台幣：報紙用台北匯市收盤、Yahoo 是全天報價，差幾分錢是正常的，差超過 0.5% 才算寫錯
        if same and (abs(x["close"] / t["close"] - 1) > (0.005 if k == "twd" else 0.0006) or (k != "twd" and x.get("chgPct") is not None and abs(x["chgPct"] - t["chgPct"]) > 0.06)):
            roll = k == "brent" and rolling(md(x["date"], today)) and p and (      # 換月那幾天：接得上前一期就不動
                p == x if p.get("date") == x.get("date") else x.get("chgPct") is not None and abs(p["close"] * (1 + x["chgPct"] / 100) / x["close"] - 1) <= 0.0004)
            rep.add("warn" if roll else "block", "期貨換月，不更正" if roll else "與收盤資料不符", f"markets.{k}",
                    f"{lab} 寫 {x['close']}（{x.get('chgPct')}%），另一來源 {t['close']}（{t['chgPct']}%）")
        if same:          # 已經有獨立收盤價可比，不必再靠前一期推算
            continue
        if p and p.get("date") != x.get("date") and x.get("chgPct") is not None and days(mo["date"], prev["date"]) <= 4:
            want = p["close"] * (1 + x["chgPct"] / 100)
            if abs(want / x["close"] - 1) > 0.0004:
                rep.add("block", "前後期接不起來", f"markets.{k}",
                        f"{lab} 前期 {p['close']} 加上 {x['chgPct']:+}% 應是 {want:,.2f}，本期寫 {x['close']:,}：兩期至少一個不是收盤價")
    rows = [("big3." + str(i), b.get("title", "")) for i, b in enumerate(mo.get("big3", []))]
    rows += [("alerts." + str(i), a.get("text", "")) for i, a in enumerate(mo.get("alerts", []))]
    old = {a.get("text", "") for a in (prev or {}).get("alerts", [])}
    for w, t in rows:
        if re.search(r"\d{1,2}/\d{1,2}\s*前?[^，。]{0,3}(須|必須|簽署或否決|決定)", t) and "推算" not in t:
            rep.add("block", "推算當事實", w, f"「{t}」把推算的期限寫成確定；要寫「推算」並附依據")
        if "盤中" in t and w.startswith("alerts"):
            rep.add("block", "收盤後還報盤中", w, "06:00 美股已收盤，要用收盤漲跌")
        if re.search(r"多數預期|普遍預期|市場認為", t):
            rep.add("warn", "共識沒有出處", w, "「多數預期」需要調查或媒體名稱")
        if re.search(r"\d+\s*人?\s*(死|傷|失蹤)", t):
            rep.add("warn", "傷亡數會變", w, "發布前再查一次最新數字，並寫「初步」")
        if re.search(r"上調|下修|調升|調降", t) and re.search(r"高盛|大摩|摩根|花旗|券商|投顧", t):
            rep.add("block", "機構預測要附日期", w, "券商報告常被反覆轉載，必須寫出報告日期")
        if t in old:
            rep.add("warn", "重複內容", w, "和前一期一字不差")
    if mo.get("schema") == 2:       # 新版：頭條與警示都要有出處日期，推算要寫明
        for w, x in [(f"big3.{i}", b) for i, b in enumerate(mo.get("big3", []))] + [(f"alerts.{i}", a) for i, a in enumerate(mo.get("alerts", []))]:
            t = x.get("title") or x.get("text", "")
            if not x.get("src") or not x.get("src_date"):
                rep.add("block", "沒有出處", w, "缺 src 或 src_date")
            elif days(mo["date"], x["src_date"]) > 2 or days(mo["date"], x["src_date"]) < 0:
                rep.add("block", "舊聞當新聞", w, f"出處日期是 {x['src_date']}")
            if x.get("basis") == "推算" and "推算" not in t:
                rep.add("block", "推算當事實", w, "basis 是推算，標題或警示要寫出「推算」")
    return rep


# ------------------------------------------------------------------ 拿掉有問題的項目
def strip(doc, rep):
    """把 block 的項目拿掉。回傳（新文件, 被拿掉的清單）。"""
    doc = json.loads(json.dumps(doc))
    gone = []
    for x in rep.blocks():
        top, _, key = x["where"].partition(".")
        if top in ("comments", "markets") and key in doc.get(top, {}):
            del doc[top][key]
            gone.append(x)
        elif top == "market":
            doc["market"] = ""
            gone.append(x)
    for top in ("news", "earnings", "bear", "alerts", "big3"):
        bad = {int(x["where"].split(".")[1]) for x in rep.blocks(top + ".")}
        if bad and isinstance(doc.get(top), list):
            doc[top] = [v for i, v in enumerate(doc[top]) if i not in bad]
            gone += rep.blocks(top + ".")
    return doc, gone


def fill(mo, truth, data=None):
    """市場數字以另外抓的收盤為準：漏填的補上、不符的換掉。加權指數用官方的 data.json。新台幣口徑不同，不動；布蘭特換月那幾天也不動。"""
    mo, done = json.loads(json.dumps(mo)), []
    ref = {k: v for k, v in (truth or {}).items() if k != "twd"}
    if data and data.get("market", {}).get("date"):
        m = data["market"]
        ref["twse"] = {"date": m["date"], "close": m["idx"], "chgPct": m["chg"]}
    for k, t in ref.items():
        if t["date"] >= mo["date"] or k not in NAME:
            continue
        d = dt.date.fromisoformat(t["date"])
        if k == "brent" and rolling(d):
            continue
        x = mo.setdefault("markets", {}).get(k)
        if x and md(x["date"], d) > d:
            continue      # 另一來源比較舊，不拿來覆蓋
        if not x or md(x["date"], d) < d or abs(x["close"] / t["close"] - 1) > 0.0006 or abs((x.get("chgPct") or 0) - t["chgPct"]) > 0.06:
            mo["markets"][k] = {"close": round(t["close"], 2), "chgPct": t["chgPct"], "date": f"{d.month}/{d.day}"}
            done.append(f"{NAME[k]}：{x['close'] if x else '漏填'} → {t['close']:,.2f}（{t['chgPct']:+}%）")
    return mo, done


def past(path, n, key, day):
    """git 歷史裡 day 之前的最近 n 份（新到舊）。"""
    run = lambda *a: subprocess.run(["git", *a], capture_output=True, text=True, check=True).stdout
    out = []
    try:
        for h in run("log", f"-{n * 6}", "--format=%h", "--", path).split():
            d = json.loads(run("show", f"{h}:{path}"))
            if d.get(key, "9") < day and d.get("status", "close") == "close" and all(d[key] != o[key] for o in out):
                out.append(d)
            if len(out) == n:
                break
    except Exception as e:  # noqa: BLE001
        print("讀歷史失敗，略過要比對前幾期的項目：", repr(e)[:80])
    return out


def main():
    kind, fix = sys.argv[1], "--fix" in sys.argv
    load = lambda p: json.loads(Path(p).read_text(encoding="utf-8"))
    data = load("data.json") if Path("data.json").exists() else None
    if kind == "evening":
        f, doc = "insights.json", load("insights.json")
        rep = check_evening(doc, data, past(f, 10, "date", doc["date"]))
        prev = past("data.json", 1, "asOf", data["asOf"])
        if prev:
            for x in check_data(data, prev[0]).blocks():      # 資料本身有問題的那一檔，評語也不能留
                rep.items += [x] + ([{**x, "where": "comments." + x["where"].split(".")[1]}] if "." in x["where"] else [])
    else:
        f, doc = "morning.json", load("morning.json")
        truth = load("market_truth.json") if Path("market_truth.json").exists() else None
        rep = check_morning(doc, (past(f, 1, "date", doc["date"]) or [None])[0], truth)
    for x in rep.items:
        print(f"[{x['level']}] {x['rule']}｜{x['where']}｜{x['msg']}")
    b = rep.blocks()
    print(f"合計 {len(b)} 項要擋、{len(rep.items) - len(b)} 項提醒")
    if any(x["where"] == "all" for x in b):
        sys.exit(2)
    if fix:
        doc, gone = strip(doc, rep)
        if kind == "morning":
            doc, done = fill(doc, truth, data)
            print("市場數字更正：", "；".join(done) or "沒有")
        else:
            done = []
        if gone or done:
            Path(f).write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            print(f"已從 {f} 拿掉 {len({g['where'] for g in gone})} 項、更正 {len(done)} 項")
    sys.exit(1 if b and not fix else 0)


if __name__ == "__main__":
    main()
