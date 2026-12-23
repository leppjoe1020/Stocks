"""樣本外審判新評分。只讀 frozen_spec.json，不調任何參數。用法：python judge_new.py [twse|tpex]"""
import json, sys
import numpy as np, pandas as pd
import panel as pn, stats as st
from common import *
MK = sys.argv[1] if len(sys.argv) > 1 else "twse"
spec = json.load(open(f"{OUT}/frozen_spec.json"))
O0, O1 = 20180101, 20261222
P = pn.build(20160101 if MK == "twse" else 20170101, O1, MK, flows=any(f["f"][:2] in ("fi", "it") for f in spec["features"]))
fw = pn.forward(P, H); dsel = (P.dates >= O0) & (P.dates <= O1); res = dict(market=MK, info={k: v for k, v in P.info.items() if k != "neutralised_list"})
if MK == "tpex":   # 0050 只在證交所掛牌：借上市面板的 0050
    A = pn.build(20170101, O1, "twse", flows=False); fa = pn.forward(A, H); ix = pd.Index(A.dates).get_indexer(P.dates)
    bm = {h: np.where(ix >= 0, fa[h][0][ix, list(A.codes).index("0050")], np.nan) for h in H}
else: bm = bench(P, fw)
res["universe"] = dict(stocks=int(P.univ[dsel].any(0).sum()), avg_per_day=float(P.univ[dsel].sum(1).mean()), days=int(dsel.sum()), stock_days=int(P.univ[dsel].sum()),
                       gone=int((P.univ[dsel].any(0) & ~P.listed[-1]).sum()))
score, comp = composite(P, spec); S = {"xs": score}
if MK == "twse":       # 可部署版：每年用前一個日曆年的分布當對照表
    dep = np.full(P.c.shape, np.nan)
    for y in range(2018, 2027):
        T = table_from(P, spec, (P.dates // 10000) == y - 1); a = apply_table(P, spec, T, True); k = (P.dates // 10000) == y; dep[k] = a[k]
    S["table"] = np.where(P.univ, dep, np.nan)
S["wscore"] = P.F["wscore"]; rng = np.random.default_rng(42); S["random"] = np.where(P.univ, rng.random(P.c.shape) * 10, np.nan)
S["above60"] = np.where(P.univ, P.F["above60"] * 10, np.nan)
h1 = dsel & (P.dates < 20220101); h2 = dsel & (P.dates >= 20220101)
yr = P.dates // 10000
for nme, s in S.items():
    rk = st.rank_pct(s, P.univ); d = {}
    for h in H:
        ic = st.daily_ic(rk, fw[h][0], P.univ); ic[~dsel] = np.nan
        m, t, n = st.nw_t(ic, h); hi, lo = ((7, 4.5) if nme == "wscore" else (7, 3))
        sp, x = spread(s, lo, hi, P, fw, h, dsel)
        d[h] = dict(ic=m, t=t, n=n, ic_pos=float(np.mean(ic[np.isfinite(ic)] > 0)), spread=sp, halves=[[np.nanmean(ic[a]), np.nanmean(x[a])] for a in (h1, h2)],
                    by_year={int(y): [np.nanmean(ic[dsel & (yr == y)]), np.nanmean(x[dsel & (yr == y)])] for y in range(2018, 2027) if np.isfinite(ic[dsel & (yr == y)]).any()})
    res[nme] = d
B = [(0, 3), (3, 7), (7, 10.01)]; L = ["紅 <3", "黃 3–7", "綠 ≥7"]
for nme in [k for k in ("xs", "table") if k in S]: res[nme + "_buckets"] = bucket_table(S[nme], B, L, P, fw, dsel, bm=bm)
res["xs_deciles"] = bucket_table(score, [(i, i + 1.0001 if i == 9 else i + 1) for i in range(10)], [f"{i}–{i+1}" for i in range(10)], P, {20: fw[20], 60: fw[60]}, dsel, boot=False, bm=bm)
# ---- 投組 ----
w = np.where(dsel)[0]; t0, t1 = w[0], len(P.dates) - 1
if MK == "twse": c50 = P.cf[:, list(P.codes).index("0050")]
else: c50 = pd.Series(A.cf[:, list(A.codes).index("0050")], A.dates).reindex(P.dates).ffill().to_numpy()
b = np.r_[0, c50[t0 + 1:t1 + 1] / c50[t0:t1] - 1]; b[:2] = 0
port = {"hold0050": perf(b)}
sel = lambda s, th: (lambda t, held: np.where(P.univ[t] & (s[t] >= th))[0])
curves = {}
for nme, pk in {"new_green": sel(score, 7), "new_table_green": sel(S.get("table", score), 7), "new_top10pct": sel(score, 9), "old_green": sel(S["wscore"], 7), "above60": sel(S["above60"], 5), "universe": lambda t, held: np.where(P.univ[t])[0]}.items():
    for cost in (True, False):
        r, to, nn = portfolio(P, pk, dsel, cost=cost); q = perf(r, b); q.update(turnover=to, names=nn); port[nme + ("" if cost else "_gross")] = q
        if cost: curves[nme] = r
# 隨機：檔數與留任率比照新評分綠燈，40 次
keep = 1 - port["new_green"]["turnover"]; rr = []
for sd in range(40):
    g = np.random.default_rng(1000 + sd)
    def pk(t, held, g=g):
        u = np.where(P.univ[t])[0]; n = int((score[t] >= 7).sum()); k = np.intersect1d(held, u); k = k[g.random(len(k)) < keep][:n]
        return np.r_[k, g.choice(np.setdiff1d(u, k), max(n - len(k), 0), False)]
    rr.append(perf(portfolio(P, pk, dsel)[0])["cagr"])
port["random"] = dict(cagr=float(np.mean(rr)), lo=float(np.min(rr)), hi=float(np.max(rr)), n=len(rr))
# 0050 站上季線才持有
m60 = pd.Series(c50).rolling(60).mean().to_numpy(); on = np.r_[False, (c50 > m60)[:-1]]; on1 = np.r_[False, on[:-1]]   # t 收盤訊號 → t+1 收盤成交 → t+2 起有報酬
ret = np.r_[0, c50[1:] / c50[:-1] - 1]; sw = np.diff(on1.astype(int), prepend=0)
tim = np.where(on1, ret, 0) - (sw == 1) * BUY - (sw == -1) * SELL_ETF
port["timing0050"] = perf(tim[t0:t1 + 1], b); port["timing0050"]["trades"] = int((np.abs(sw[t0:]) > 0).sum())
res["portfolio"] = port
# 「照綠燈隨手挑 5 檔，抱 60 天」對 0050
g = np.random.default_rng(5); d5 = {}
for nme, s, lo, hi in (("new_green", score, 7, 11), ("new_red", score, -1, 3), ("old_green", S["wscore"], 7, 11), ("any", score, -1, 11)):
    o = []
    for t in w[::5]:
        k = np.where(P.univ[t] & (s[t] >= lo) & (s[t] < hi) & np.isfinite(fw[60][0][t]))[0]
        if len(k) < 5 or not np.isfinite(bm[60][t]): continue
        for _ in range(20): o.append(fw[60][0][t, g.choice(k, 5, False)].mean() - bm[60][t])
    o = np.array(o); d5[nme] = dict(n=len(o), beat=(o > 0).mean(), mean=o.mean(), p10=np.quantile(o, .1), p50=np.median(o), p90=np.quantile(o, .9))
res["pick5"] = d5
# ---- 風險燈：樣本內係數，樣本外校準 ----
v = P.vol60; mae = fw[60][1]; k = P.univ & dsel[:, None] & np.isfinite(v) & np.isfinite(mae)
rs = spec["risk"]; pm = -(rs["median"][0] + rs["median"][1] * v); pw = -(rs["worst10"][0] + rs["worst10"][1] * v)
ic = st.daily_ic(st.rank_pct(-v, P.univ), mae, P.univ); ic[~dsel] = np.nan; m, t, n = st.nw_t(ic, 60)
ed = np.quantile(v[k], np.linspace(0, 1, 11)); ed[-1] += 1; cal = []
for a, c in zip(ed[:-1], ed[1:]):
    j = k & (v >= a) & (v < c); cal.append(dict(vol=float(v[j].mean()), n=int(j.sum()), pred_med=pm[j].mean(), act_med=np.median(mae[j]), pred_w10=pw[j].mean(), act_w10=np.quantile(mae[j], .1), p20=(mae[j] <= -.2).mean(), p30=(mae[j] <= -.3).mean()))
lv = {}
t1_, t2_ = rs["terciles"]
for lab, a, c in (("低", 0, t1_), ("中", t1_, t2_), ("高", t2_, 99)):
    j = k & (v >= a) & (v < c); lv[lab] = dict(n=int(j.sum()), act_med=np.median(mae[j]), act_w10=np.quantile(mae[j], .1), p20=(mae[j] <= -.2).mean(), p30=(mae[j] <= -.3).mean())
def pin(y, q, tau): e = y - q; return float(np.mean(np.maximum(tau * e, (tau - 1) * e)))
y = mae[k]; const = {t: np.quantile(y, t) for t in (.5, .1)}
be = P.F["above60"][k] == 0
res["risk"] = dict(ic=m, t=t, n=n, calib=cal, levels=lv, cover10=float((y < pw[k]).mean()), cover50=float((y < pm[k]).mean()),
                   pinball10=dict(model=pin(y, pw[k], .1), const=pin(y, const[.1], .1)), above60=dict(below_p20=(y[be] <= -.2).mean(), above_p20=(y[~be] <= -.2).mean()),
                   by_year={int(q): float(np.nanmean(ic[yr == q])) for q in range(2018, 2027) if np.isfinite(ic[yr == q]).any()})
save(f"new_{MK}", res)
np.savez_compressed(f"/home/claude/work01/curves_{MK}.npz", dates=P.dates[t0:t1 + 1], hold=b, tim=tim[t0:t1 + 1], **curves)
if "table" in S:        # 供網頁使用的最新對照表：2025-12-23～2026-12-22
    T = table_from(P, spec, P.dates > 20251222); json.dump({k: [float(f"{x:.5g}") for x in v] for k, v in T.items()}, open(f"{OUT}/score_table.json", "w"))
print(json.dumps({k: {h: (round(v[h]["ic"], 4), round(v[h]["t"], 2)) for h in H} for k, v in res.items() if k in S}, indent=0))
