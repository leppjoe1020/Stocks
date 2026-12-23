"""樣本內（2007-01～2017-09）挑選「標的狀態」特徵，照 PROTOCOL.md 的規則跑一次，寫出 frozen_spec.json。
資料只載入到 2017-12-31，程式碰不到樣本外。"""
import json, sys, time
import numpy as np, pandas as pd
from math import erfc, sqrt
import panel as pn, stats as st
OUT = "/home/claude/work01/v2/research/results"
IS0, IS1 = 20070101, 20170930
CAND = ["p_ma5", "p_ma20", "p_ma60", "p_ma120", "p_ma240", "ret5", "ret20", "ret60", "mom120_20", "mom240_20", "high52", "volr", "wscore", "above60",
        "ep", "bp", "dy", "rev_yoy", "rev_yoy3", "rev_acc", "rev_high", "fi5", "fi20", "it5", "it20"]
P = pn.build(20060101, 20171231)
print("panel", P.c.shape, P.info["fixed_by_change"], P.info["neutralised"])
fw = pn.forward(P, (20, 60)); i50 = list(P.codes).index("0050")
sel = (P.dates >= IS0) & (P.dates <= IS1)
U = P.univ & np.isfinite(fw[20][0]); rows, ranks = [], {}
half = P.dates < 20120501
for f in CAND:
    rk = st.rank_pct(P.F[f], P.univ); ranks[f] = rk
    a = st.daily_ic(rk, fw[20][0], P.univ); b = st.daily_ic(rk, fw[60][0], P.univ)
    a[~sel] = np.nan; b[~sel] = np.nan
    m20, t20, n = st.nw_t(a, 20); m60, t60, _ = st.nw_t(b, 60)
    if f[:2] in ("fi", "it"):           # 籌碼資料 2012-05 才有，前後半用自己的期間切
        d = P.dates[np.isfinite(a)]; mid = d[len(d) // 2]; h1 = P.dates < mid
    else: h1 = half
    rows.append(dict(f=f, ic20=m20, t20=t20, ic60=m60, t60=t60, n_days=n, h1=np.nanmean(a[h1]), h2=np.nanmean(a[~h1]), p=erfc(abs(t20) / sqrt(2))))
R = pd.DataFrame(rows); R["bh5"] = st.bh(R.p.to_numpy())
R["ok"] = (R.t20.abs() >= 3) & (np.sign(R.ic20) == np.sign(R.ic60)) & (np.sign(R.h1) == np.sign(R.h2))
R = R.reindex(R.t20.abs().sort_values(ascending=False).index)
picked = []
def rc(a, b):
    ix = np.where(sel)[0][::20]; x = ranks[a][ix]; y = ranks[b][ix]; ok = np.isfinite(x) & np.isfinite(y)
    return float(np.mean([np.corrcoef(x[i][ok[i]], y[i][ok[i]])[0, 1] for i in range(len(ix)) if ok[i].sum() > 50]))
note = {}
for f in R[R.ok].f:
    cs = {g: rc(f, g) for g, _ in picked}
    if any(abs(c) > .6 for c in cs.values()): note[f] = "略過：與 " + max(cs, key=lambda k: abs(cs[k])) + f" 相關 {max(cs.values(), key=abs):.2f}"; continue
    if len(picked) >= 6: note[f] = "略過：已滿 6 個"; continue
    picked.append((f, int(np.sign(R.set_index('f').ic20[f])))); note[f] = "入選"
R["note"] = R.f.map(note).fillna("未達門檻")
pd.set_option("display.width", 200); print(R.round(4).to_string(index=False)); print(picked)
# 風險：用樣本內估計 60 日最深跌幅 ~ vol60
mae = fw[60][1]; s2 = np.where((P.dates >= IS0) & (P.dates <= IS1))[0][::5]
v = P.vol60[s2]; y = mae[s2]; ok = P.univ[s2] & np.isfinite(v) & np.isfinite(y) & (v > 0)
q = {}
for tau in (.5, .1):      # 中位數與最差一成：分位數迴歸 |MAE| = a + b*vol60
    import statsmodels.api as sm
    x = v[ok]; z = -y[ok]; rng = np.random.default_rng(1); ix = rng.choice(len(x), min(60000, len(x)), False)
    m = sm.QuantReg(z[ix], sm.add_constant(x[ix])).fit(q=1 - tau if tau < .5 else .5); q[str(tau)] = [float(m.params[0]), float(m.params[1])]
terc = [float(a) for a in np.quantile(v[ok], [1 / 3, 2 / 3])]
print("risk", q, terc)
spec = dict(frozen_from="2007-01~2017-09", features=[dict(f=f, sign=s) for f, s in picked], risk=dict(median=q["0.5"], worst10=q["0.1"], terciles=terc), green=7, red=3)
json.dump(spec, open(f"{OUT}/frozen_spec.json", "w"), ensure_ascii=False, indent=1)
R.to_csv(f"{OUT}/is_candidates.csv", index=False, float_format="%.5f")
