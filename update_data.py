"""每日更新 data.json：加權指數 + 9 檔觀察名單（現價 / EPS / 本益比 / 均線）。
用法：pip install yfinance pandas && python update_data.py
"""
import json, sys, datetime as dt
import yfinance as yf

STOCKS = {"2330": "2330.TW", "6770": "6770.TW", "2303": "2303.TW", "2344": "2344.TW",
          "1711": "1711.TW", "6155": "6155.TWO", "1503": "1503.TW", "1802": "1802.TW", "3037": "3037.TW",
          "0050": "0050.TW", "006208": "006208.TW"}  # 後兩檔為持股 ETF，供健檢自動帶入現價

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
    if len(stocks) < 5:  # 空跑保護：整批失敗就不覆寫
        sys.exit("有效個股不足，保留舊檔")
    out = {"asOf": asof, "generated": dt.datetime.now().isoformat(timespec="minutes"),
           "market": {"idx": idx["price"], "ma60": idx["ma60"], "chg": idx["chg"],
                      "dir": "down" if idx.get("ma60_prev") and idx["ma60"] < idx["ma60_prev"] else "up"},
           "stocks": stocks}
    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("ok", asof, len(stocks), "stocks")

if __name__ == "__main__":
    main()
