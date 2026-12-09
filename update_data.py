"""每日更新 data.json：加權指數 + 9 檔觀察名單（現價 / EPS / 本益比 / 均線）。
用法：pip install yfinance pandas && python update_data.py
"""
import json, os, sys, base64, urllib.request, datetime as dt
import yfinance as yf

STOCKS = {"2330": "2330.TW", "6770": "6770.TW", "2303": "2303.TW", "2344": "2344.TW",
          "1711": "1711.TW", "6155": "6155.TWO", "1503": "1503.TW", "1802": "1802.TW", "3037": "3037.TW",
          "0050": "0050.TW", "006208": "006208.TW"}
# 讀不到私有持股檔時的備用清單（航員持股代碼）
EXTRA = ["0056", "009816", "00403A", "00981A"]


SRC = "backup"  # 持股代碼來源：repo＝讀到私有持股檔，backup＝備用清單


def holding_codes():
    global SRC
    """從私有 repo 讀 holdings.json，取出三位航員所有持股代碼。需要 secret HOLDINGS_TOKEN。"""
    tok = os.environ.get("HOLDINGS_TOKEN")
    if not tok:
        return EXTRA
    try:
        req = urllib.request.Request(
            "https://api.github.com/repos/leppjoe1020/Stocks-data/contents/holdings.json",
            headers={"Accept": "application/vnd.github+json", "Authorization": "Bearer " + tok})
        j = json.load(urllib.request.urlopen(req, timeout=20))
        d = json.loads(base64.b64decode(j["content"]).decode("utf-8"))
        SRC = "repo"
        return sorted({h["c"] for p in d.get("p", []) for h in p.get("h", []) if h.get("c")})
    except Exception as e:
        print("讀取持股失敗，改用備用清單", e)
        return EXTRA


def last_price(code):
    """只抓最新收盤價（新上市 ETF 歷史短也可以），先試上市 .TW 再試上櫃 .TWO。"""
    for sym in (code + ".TW", code + ".TWO"):
        try:
            h = yf.Ticker(sym).history(period="1mo", auto_adjust=False).dropna(subset=["Close"])
            if len(h):
                c = h["Close"]
                return {"price": rd(c.iloc[-1]),
                        "chg": rd((c.iloc[-1] / c.iloc[-2] - 1) * 100) if len(c) > 1 else None}
        except Exception:
            pass
    return None

def rd(x, n=2):
    try:
        x = float(x)
        return None if x != x else round(x, n)
    except Exception:
        return None

def history(sym):
    h = yf.Ticker(sym).history(period="9mo", auto_adjust=False)
    h = h.dropna(subset=["Close"])
    return h[h["Volume"] > 0] if sym != "^TWII" else h

def snap(sym):
    h = history(sym)
    if len(h) < 25:
        return None, None
    c, v = h["Close"], h["Volume"]
    out = {"price": rd(c.iloc[-1]), "chg": rd((c.iloc[-1] / c.iloc[-2] - 1) * 100),
           "ret5": rd((c.iloc[-1] / c.iloc[-6] - 1) * 100),
           "volr": rd(v.iloc[-1] / v.tail(20).mean()),
           "ma5": rd(c.tail(5).mean()), "ma20": rd(c.tail(20).mean()),
           "ma60": rd(c.tail(60).mean()) if len(c) >= 60 else None}
    if len(c) >= 65:
        out["ma60_prev"] = rd(c.iloc[-65:-5].tail(60).mean())
    return out, str(h.index[-1].date())

def main():
    idx, asof = snap("^TWII")
    if not idx or idx["ma60"] is None:
        sys.exit("加權指數抓取失敗，保留舊檔")
    stocks = {}
    for code, sym in STOCKS.items():
        try:
            d, _ = snap(sym)
            if not d:
                continue
            info = yf.Ticker(sym).info or {}
            eps = rd(info.get("trailingEps"))
            pe = rd(info.get("trailingPE"), 1) or (rd(d["price"] / eps, 1) if eps and eps > 0 else None)
            d.update(eps=eps, pe=pe)
            d.pop("ma60_prev", None)
            stocks[code] = d
        except Exception as e:
            print("skip", code, e)
    for code in holding_codes():  # 持股中不在觀察名單的，只補現價
        if code in stocks:
            continue
        d = last_price(code)
        if d:
            stocks[code] = d
        else:
            print("skip", code)
    if len(stocks) < 5:  # 空跑保護：整批失敗就不覆寫
        sys.exit("有效個股不足，保留舊檔")
    out = {"asOf": asof, "generated": dt.datetime.now().isoformat(timespec="minutes"), "holdingsSource": SRC,
           "market": {"idx": idx["price"], "ma60": idx["ma60"], "chg": idx["chg"],
                      "dir": "down" if idx.get("ma60_prev") and idx["ma60"] < idx["ma60_prev"] else "up"},
           "stocks": stocks}
    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("ok", asof, len(stocks), "stocks")

if __name__ == "__main__":
    main()
