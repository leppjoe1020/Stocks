"""另外抓一份收盤資料（Yahoo），給 gate.py 核對晨報的市場數字。不碰 LINE、不需要金鑰。

python market_truth.py             寫出 market_truth.json（每個市場最近一個收盤日）
python market_truth.py --history   印出 12/1 以來每天的收盤（稽核用）
"""
import json
import sys

SYM = {"twse": "^TWII", "spx": "^GSPC", "ndx": "^IXIC", "dji": "^DJI", "sox": "^SOX", "tsm": "TSM", "brent": "BZ=F", "twd": "TWD=X"}


def closes(sym, period="2mo"):
    import yfinance
    h = yfinance.Ticker(sym).history(period=period, auto_adjust=False)
    return [(i.date().isoformat(), float(r["Close"])) for i, r in h.iterrows() if r["Close"] == r["Close"]]


def main():
    out, hist = {}, "--history" in sys.argv
    for k, s in SYM.items():
        try:
            c = closes(s)
        except Exception as e:  # noqa: BLE001  抓不到就少一個比對來源，不能讓晨報停擺
            print(k, "抓不到：", repr(e)[:120])
            continue
        rows = [{"date": d, "close": round(p, 3), "chgPct": round((p / q - 1) * 100, 2)} for (_, q), (d, p) in zip(c, c[1:])]
        if hist:
            print("TRUTH", k, json.dumps([r for r in rows if r["date"] >= "2026-12-01"]))
        elif rows:
            out[k] = rows[-1]
    if not hist:
        json.dump(out, open("market_truth.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("寫出", list(out))


if __name__ == "__main__":
    main()
