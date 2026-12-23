"""全期重播現行兩套分數（不調整），2007-01～2026-12。"""
import json, numpy as np, pandas as pd
import panel as pn, stats as st
from common import *
P = pn.build(20060101, 20261222, flows=False); fw = pn.forward(P, H); dsel = P.dates >= 20070101; bm = bench(P, fw)
W = P.F["wscore"]; yr = P.dates // 10000; ci = {c: i for i, c in enumerate(P.codes)}; res = {}
res["universe"] = dict(stocks=int(P.univ[dsel].any(0).sum()), days=int(dsel.sum()), stock_days=int((P.univ & np.isfinite(W))[dsel].sum()), gone=int((P.univ[dsel].any(0) & ~P.listed[-1]).sum()),
                       avg_per_day=float(P.univ[dsel].sum(1).mean()), neutralised=len(P.info["neutralised_list"]), fixed=P.info["fixed_by_change"])
E3 = [(0, 4.5), (4.5, 7), (7, 10.01)]; L3 = ["紅 <4.5", "黃 4.5–7", "綠 ≥7"]
E1 = [(0, 2), (2, 3), (3, 4), (4, 5), (5, 6), (6, 7), (7, 8), (8, 9), (9, 10.01)]; L1 = ["<2", "2–3", "3–4", "4–5", "5–6", "6–7", "7–8", "8–9", "≥9"]
res["w3"] = bucket_table(W, E3, L3, P, fw, dsel, bm=bm); res["w9"] = bucket_table(W, E1, L1, P, fw, dsel, bm=bm)
k = P.univ & dsel[:, None] & np.isfinite(W)
res["dist"] = dict(min=float(W[k].min()), max=float(W[k].max()), share={l: float(((W[k] >= a) & (W[k] < b)).mean()) for (a, b), l in zip(E3, L3)})
def icset(s, mask=None, sel=None):
    mask = P.univ if mask is None else mask; sel = dsel if sel is None else sel; rk = st.rank_pct(s, mask); o = {}
    for h in H:
        ic = st.daily_ic(rk, fw[h][0], mask); ic[~sel] = np.nan; m, t, n = st.nw_t(ic, h); o[h] = dict(ic=m, t=t, n=n)
    return o
res["w_ic"] = icset(W); res["w_spread"] = {h: spread(W, 4.5, 7, P, fw, h, dsel)[0] for h in H}
# 大盤狀態（線上 market() 的定義）
m60 = pd.Series(P.taiex).rolling(60).mean().to_numpy(); m60p = pn.lag(m60[:, None], 5)[:, 0]
down = m60 < m60p; bear = (P.taiex < m60) & down; bull = (P.taiex > m60) & ~down; st_ = np.where(bear, "空頭", np.where(bull, "多頭", "盤整"))
res["regime"] = {}
i50 = ci["0050"]
for s in ("多頭", "盤整", "空頭"):
    d = dsel & (st_ == s); o = dict(days=int(d.sum()), ic={h: v for h, v in icset(W, sel=d).items()})
    o["w3"] = bucket_table(W, E3, L3, P, {20: fw[20], 60: fw[60]}, d, boot=False, bm=bm)
    for h in H:
        x = fw[h][0][:, i50].copy(); x[~d] = np.nan; z = x[np.isfinite(x)]; ww = np.where(dsel)[0]
        lo, hi = st.block_boot(x[ww[0]:], block=60)
        o[f"0050_{h}"] = dict(mean=z.mean(), med=np.median(z), win=(z > 0).mean(), p10=np.quantile(z, .1), n=len(z), ci=[lo[0], hi[0]], mae10=np.nanquantile(fw[h][1][d, i50], .1))
    res["regime"][s] = o
x = {h: fw[h][0][dsel, i50] for h in H}; res["regime"]["全部"] = {f"0050_{h}": dict(mean=np.nanmean(v), med=np.nanmedian(v), win=np.nanmean(v[np.isfinite(v)] > 0), p10=np.nanquantile(v, .1), n=int(np.isfinite(v).sum())) for h, v in x.items()}
per = {"2007–2009 金融海嘯": (20070101, 20091231), "2010–2012": (20100101, 20121231), "2013–2015": (20130101, 20151231), "2016–2019": (20160101, 20191231), "2020–2021": (20200101, 20211231), "2022": (20220101, 20221231), "2023–2024": (20230101, 20241231), "2025–2026": (20250101, 20261231)}
res["period"] = {n: dict(ic20=icset(W, sel=(P.dates >= a) & (P.dates <= b))[20], spread20=spread(W, 4.5, 7, P, fw, 20, (P.dates >= a) & (P.dates <= b))[0]["mean"], spread60=float(np.nanmean(spread(W, 4.5, 7, P, fw, 60, dsel)[1][(P.dates >= a) & (P.dates <= b)]))) for n, (a, b) in per.items()}
# 各零件單獨的 20 日 IC
v = np.nan_to_num(P.M["vol"].astype("float64")); m = P.ma; pf = P.pf
parts = {"站上 MA5（+1）": np.where(np.isfinite(m[5]), pf > m[5], np.nan), "站上 MA20（+1.5）": np.where(np.isfinite(m[20]), pf > m[20], np.nan), "站上 MA60（+1.5）": P.F["above60"],
         "均線多頭排列（+1）": np.where(np.isfinite(m[60]), (m[5] > m[20]) & (m[20] > m[60]), np.nan), "近 5 日漲跌（±1）": np.clip(P.F["ret5"] / .05, -1, 1),
         "放量上漲（+0.5）": np.where(np.isfinite(P.F["volr"]), (P.F["volr"] > 1.2) & (P.F["ret5"] > 0), np.nan), "近四季虧損（−1）": np.where(np.isfinite(P.pe), -(P.pe <= 0).astype(float), np.nan),
         "本益比>40（−0.5）": np.where(np.isfinite(P.pe), -(P.pe > 40).astype(float), np.nan)}
res["parts"] = {}
for n, s in parts.items():
    s = np.asarray(s, float); o = icset(s); a, _ = spread(s, 1e-9 if n[0:2] not in ("近四", "本益") else -.5, .5 if n[0:2] not in ("近四", "本益") else -.5, P, fw, 20, dsel); o["on_off20"] = a; res["parts"][n] = o
# 分數穩定度：隔天、五天後換燈號的機率
col = np.where(W >= 7, 2, np.where(W >= 4.5, 1, 0)); ok = k.copy(); fl = {}
for h in (1, 5, 20):
    a = ok[:-h] & ok[h:]; fl[h] = dict(change=float((col[:-h] != col[h:])[a].mean()), green_lost=float((col[h:][a & (col[:-h] == 2)] != 2).mean()), move=float(np.abs(W[h:] - W[:-h])[a].mean()))
res["flip"] = fl
# 觀察名單 9 檔 vs 全市場
WL = ["2330", "6770", "2303", "2344", "1711", "6155", "1503", "1802", "3037"]; mk = np.zeros(P.c.shape, bool); mk[:, [ci[c] for c in WL]] = True
res["watch9"] = dict(all_time=bucket_table(W, E3 + [(0, 10.01)], L3 + ["全部"], P, fw, dsel, mask=mk & P.listed, bm=bm), y2=bucket_table(W, E3 + [(0, 10.01)], L3 + ["全部"], P, fw, P.dates >= 20250101, mask=mk & P.listed, bm=bm),
                     market_y2=bucket_table(W, [(0, 10.01)], ["全市場"], P, fw, P.dates >= 20250101, boot=False, bm=bm), market=bucket_table(W, [(0, 10.01)], ["全市場"], P, fw, dsel, bm=bm))
# 一般個股贏 0050 的比率（ETF 加分到底有沒有道理）
ann = pn.forward(P, (240,)); r = ann[240][0]; e = r - r[:, [i50]]; kk = P.univ & dsel[:, None] & np.isfinite(e)
res["etf_vs_stock"] = {h: dict(beat=float((fw[h][0] - bm[h][:, None])[P.univ & dsel[:, None] & np.isfinite(fw[h][0])  & np.isfinite(bm[h])[:, None]].__gt__(0).mean())) for h in H}
res["etf_vs_stock"][240] = dict(beat=float((e[kk] > 0).mean()), med=float(np.median(e[kk])), mean=float(e[kk].mean()), n=int(kk.sum()))
res["etf_vs_stock"]["mae"] = {h: dict(stock_med=np.nanmedian(fw[h][1][P.univ & dsel[:, None]]), stock_p10=np.nanquantile(fw[h][1][P.univ & dsel[:, None]], .1), etf_med=np.nanmedian(fw[h][1][dsel, i50]), etf_p10=np.nanquantile(fw[h][1][dsel, i50], .1)) for h in H}
# ---- 持股健檢 analyse()：假設 20/60/120/240 天前買進 ----
rnd = lambda s: np.floor(np.clip(s, 0, 10) * 10 + .5) / 10
A = {}; p = P.pf; below = np.isfinite(m[60]) & (np.floor(p * 100 + .5) < np.floor(m[60] * 100 + .5))
LAG = (20, 60, 120, 240); raw = {}
for q in LAG:
    pl = (p / pn.lag(p, q) - 1) * 100; s = 5 + np.clip(pl / 10, -2, 2) - bear[:, None] * 1.0 - below * .5; s = np.where(np.isfinite(pl) & P.univ, rnd(s), np.nan); raw[q] = s
    A[q] = dict(ic=icset(s), b3=bucket_table(s, E3, L3, P, fw, dsel, bm=bm), spread={h: spread(s, 4.5, 7, P, fw, h, dsel)[0] for h in H}, share={l: float(((s[k] >= a) & (s[k] < b)).mean()) for (a, b), l in zip(E3, L3)})
    A[q]["pl_only_ic"] = icset(np.clip(pl / 10, -2, 2))
base = np.where(P.univ, 5 - bear[:, None] * 1.0 - below * .5, np.nan)
res["analyse"] = A; res["analyse_noPL"] = icset(np.where(P.univ, -below.astype(float), np.nan))
g = np.random.default_rng(3); tt = np.where(dsel)[0]; tt = tt[tt > 260][::5]; dif, dc = [], []
for t in tt:
    u = np.where(P.univ[t])[0]; a, b = g.integers(5, 250, len(u)), g.integers(5, 250, len(u)); sc = []
    for x_ in (a, b):
        pl = (p[t, u] / p[t - x_, u] - 1) * 100; sc.append(rnd(5 + np.clip(pl / 10, -2, 2) - bear[t] - below[t, u] * .5))
    o = np.isfinite(sc[0]) & np.isfinite(sc[1]); dif += list(np.abs(sc[0] - sc[1])[o]); c_ = lambda s: np.where(s >= 7, 2, np.where(s >= 4.5, 1, 0)); dc += list((c_(sc[0]) != c_(sc[1]))[o])
dif = np.array(dif); res["same_stock_two_people"] = dict(n=len(dif), mean=dif.mean(), p_ge1=(dif >= 1).mean(), p_ge2=(dif >= 2).mean(), p_ge3=(dif >= 3).mean(), p90=np.quantile(dif, .9), diff_color=float(np.mean(dc)))
save("old", res); print("ok")
