"""一次性：用官方原始表格與每日收盤，重建 2016 年起的股利歷史（之後每天由 dividends.py 接著更新）。
用法：python research/div/build_history.py 原始表格資料夾 收盤資料夾 YYYYMMDD
- 原始表格：ex_YYYY、otcex_YYYY、mops_{sii,otc}_民國年、etfdiv、twt48u、tpex_prepost、t187ap45、split、par、reduction、hol_116（.gz）
- 收盤：origin/scorecourt-data 分支 research/data/ 的 px_YYYY.parquet（上市 2006 起）、otc_YYYY.parquet（上櫃 2024 起，更早沒有，填息天數留空）
"""
import glob
import gzip
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import dividends as V  # noqa: E402

RAW, PX, TODAY = sys.argv[1], sys.argv[2], int(sys.argv[3])


def R(name):
    f = glob.glob(f"{RAW}*/{name}.gz") + glob.glob(f"{RAW}/{name}.gz")
    return gzip.open(f[0]).read().decode("utf-8", "replace") if f else None


def par_changes(mops, known):
    """上櫃 2024 年以前沒有逐日收盤，改用公告裡的每股面額認：前後兩次股利的面額變了，就在後一次的除息日記一筆。"""
    by, out = {}, {}
    for m in sorted(mops, key=lambda m: m["ann"]):
        by.setdefault(m["c"], []).append((m["exc"] or m["exs"], m["par"]))
    for c, v in by.items():
        for (d0, p0), (d1, p1) in zip(v, v[1:]):
            k = p0 / p1
            if d0 and d1 and k > 1.4 and not any(d0 < x[0] <= d1 for x in known.get(c, [])):
                out.setdefault(c, []).append([d1, V.rd(k)])
    return out


def main():
    ex, mops, etf, y1 = {}, [], V.p_etf(R("etfdiv")), TODAY // 10000
    for y in range(2016, y1 + 1):
        ex.update(V.p_twse_ex(R(f"ex_{y}")))
        for part in [R(f"otcex_{y}")] if R(f"otcex_{y}") else [R(f"otcex_{y}a"), R(f"otcex_{y}b")]:   # 逾時的年份分上下半年抓
            ex.update(V.p_tpex_ex(part))
        for k in ("sii", "otc"):
            mops += V.p_mops(R(f"mops_{k}_{y - 1911}"))
    pre = {**V.p_prepost(R("tpex_prepost")), **V.p_pre(R("twt48u"))}
    decided = V.p_plan(R("t187ap45"))
    V.name_period(mops, decided)
    rows, diff, seen = V.combine(ex, mops, {k: v for k, v in etf.items() if k[1] >= V.FIRST}, pre, TODAY)
    rows = {c: {d: r for d, r in v.items() if d >= V.FIRST} for c, v in rows.items()}
    rows = {c: v for c, v in rows.items() if v}

    px = pd.concat([pd.read_parquet(f, columns=["d", "c", "p"]) for y in range(2016, y1 + 1) for f in glob.glob(f"{PX}/px_{y}.parquet") + glob.glob(f"{PX}/otc_{y}.parquet")])
    px = px[px.p.notna() & px.c.isin(rows)]
    closes = {int(d): dict(zip(g.c, g.p.astype(float).round(4))) for d, g in px.groupby("d")}
    otc = pd.concat([pd.read_parquet(f, columns=["d", "c", "p", "chg"]) for y in range(2016, y1 + 1) for f in glob.glob(f"{PX}/otc_{y}.parquet")])
    otc = otc[otc.p.notna()]
    s2, r2 = V.ref_jumps({int(d): {c: (p, x / (p - x) if x == x and p > x else None) for c, p, x in zip(g.c, g.p.astype(float).round(4), g.chg.astype(float).round(4))} for d, g in otc.groupby("d")}, ex)
    splits = V.join(V.p_split(R("split")), V.p_split(R("par")), s2)
    old = par_changes(mops, splits)
    print("上櫃分割（由參考價認）", {c: v for c, v in s2.items()}, "\n上櫃分割（由面額認）", old, "\n上櫃減資（由參考價認）", r2)
    splits = V.join(splits, old)
    red = V.join({c: [x for x in v if x[0] >= V.FIRST] for c, v in V.p_reduce(R("reduction")).items()}, r2)
    cal = V.merge_cal({}, sorted(closes), V.p_holiday(R("hol_116")))
    V.fill_days(rows, closes, {c: splits.get(c, []) + red.get(c, []) for c in {**splits, **red}}, cal)
    # 收盤資料涵蓋不到除息日的（上櫃 2024 年以前、上櫃 ETF、當天停牌後復牌…），填息天數記 -1＝沒有資料，不是還沒填息
    first = {}
    for d in sorted(closes):
        for c in closes[d]:
            first.setdefault(c, d)
    recent = sorted(closes)[-45]                       # 近期的留給每日更新接著算（universe 快取有 61 天）
    for c, v in rows.items():
        for r in v.values():
            if r[4] and not first.get(c, 99999999) <= r[0] and not (r[0] >= recent and r[5] is None):
                r[5] = -1
    plan = V.pending_plans(decided, mops, TODAY)
    V.add_dates(plan, {}, TODAY, fetch=lambda u: R("y_" + u.split("/quote/")[1].split(".")[0]))
    stamp = f"{V.D(TODAY)}T09:00+08:00"
    V.save(rows, {"generated": stamp, "asOf": max(closes), "src": {k: stamp for k in V.SOURCES}, "cal": cal, "splits": splits, "red": red, "plan": plan}, TODAY, True)
    print(len(rows), "檔", sum(map(len, rows.values())), "筆；交易所結果表與公司公告逐筆對帳", seen, "筆，差超過 0.001 元的", len(diff))
    for x in diff:
        print("  對不上", x)


if __name__ == "__main__":
    main()
