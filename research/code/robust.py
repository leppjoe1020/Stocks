"""事後穩健性檢查（不在事前登記內，不影響判定）：樣本外 2018-01～2026-12。"""
import json
import panel as pn, stats as st
from common import *
spec = json.load(open(f"{OUT}/frozen_spec.json")); P = pn.build(20160101, 20261222); fw = pn.forward(P, H); d = P.dates >= 20180101; bm = bench(P, fw); res = {}
s, comp = composite(P, spec); r20 = fw[20][0]; U = P.univ
def one(sc, mask, r=r20, h=20, lo=3, hi=7):
    ic = st.daily_ic(st.rank_pct(sc, mask), r, mask); ic[~d] = np.nan; m, t, n = st.nw_t(ic, h)
    ok = mask & np.isfinite(r) & np.isfinite(sc); g, b = ok & (sc >= hi), ok & (sc < lo); x = np.where(g, r, 0).sum(1) / np.maximum(g.sum(1), 1) - np.where(b, r, 0).sum(1) / np.maximum(b.sum(1), 1); x[~d | (g.sum(1) == 0) | (b.sum(1) == 0)] = np.nan
    sm, st_, _ = st.nw_t(x, h); return dict(ic=m, t=t, spread=sm, spread_t=st_)
W = P.F["wscore"]
res["base"] = one(s, U)
res["features"] = {f["f"]: one(st.rank_pct(P.F[f["f"]], U) * 10, U) for f in spec["features"]}
res["drop_one"] = {f["f"]: one(composite(P, dict(features=[g for g in spec["features"] if g is not f]))[0], U) for f in spec["features"]}
big = U & (P.val20 >= 3e8); res["liquid_3e8"] = dict(names=float(big[d].sum(1).mean()), **one(np.where(big, st.rank_pct(comp, big) * 10, np.nan), big)); res["old_liquid_3e8"] = one(W, big, lo=4.5)
v = st.rank_pct(P.vol60, U); rk = s / 10       # 扣掉波動率的影響：在每日波動五分位內重新排名
q = np.floor(v * 5); z = np.full(v.shape, np.nan)
for k in range(5): m = U & (q == k); z = np.where(m, st.rank_pct(comp, m) * 10, z)
res["within_vol_quintile"] = one(z, U)
lim = P.o / pn.lag(P.cf, 1) - 1 >= .095; lk = np.vstack([lim[1:], np.zeros((1, lim.shape[1]), bool)]); res["skip_limit_up_open"] = one(s, U & ~lk)
last = np.where(P.listed.any(0), len(P.dates) - 1 - P.listed[::-1].argmax(0), 0); gone = last < len(P.dates) - 1; r = r20.copy()
for i in np.where(gone)[0]: r[max(last[i] - 20, 0):last[i], i] = (1 + r[max(last[i] - 20, 0):last[i], i]) * .5 - 1
res["delist_minus50"] = one(s, U, r)
ci = {c: i for i, c in enumerate(P.codes)}
# 新舊綠燈投組的成對比較（扣成本）
z = np.load("/home/claude/work01/curves_twse.npz")
def pair(a, b): x = np.log1p(z[a]) - np.log1p(z[b]); lo, hi = st.block_boot(x); return dict(ex=x.mean() * 245, ci=[lo[0] * 245, hi[0] * 245])
res["pairs"] = {f"{a} − {b}": pair(a, b) for a, b in (("new_green", "old_green"), ("new_green", "above60"), ("new_green", "universe"), ("old_green", "above60"), ("old_green", "universe"))}
# 新分數多久換一次燈
c = lambda x, lo: np.where(x >= 7, 2, np.where(x >= lo, 1, 0)); fl = {}
for n, x, lo in (("new", s, 3), ("old", W, 4.5)):
    ok = U & np.isfinite(x) & d[:, None]; fl[n] = {h: float((c(x, lo)[h:] != c(x, lo)[:-h])[ok[h:] & ok[:-h]].mean()) for h in (1, 5, 20)}
res["flip"] = fl
save("robust", res); print(json.dumps(json.load(open(f"{OUT}/robust.json")), indent=None, ensure_ascii=False))
