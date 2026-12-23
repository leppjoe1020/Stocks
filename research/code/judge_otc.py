"""上櫃市場重驗（不調參數）。櫃買來源過慢，只取得 2024 年起，評估期自 2024-07 起；櫃買無投信欄位，該項以中性計。"""
import json
import panel as pn, stats as st
from common import *
spec = json.load(open(f"{OUT}/frozen_spec.json")); P = pn.build(20240101, 20261222, "tpex", flows=False); fw = pn.forward(P, H)
P.F.setdefault("it5", np.full(P.c.shape, np.nan)); d = P.dates >= 20240701
A = pn.build(20240101, 20261222, "twse", flows=False); fa = pn.forward(A, H); ix = pd.Index(A.dates).get_indexer(P.dates); bm = {h: np.where(ix >= 0, fa[h][0][ix, list(A.codes).index("0050")], np.nan) for h in H}
s, _ = composite(P, spec); res = dict(info={k: v for k, v in P.info.items() if k != "neutralised_list"}, names=float(P.univ[d].sum(1).mean()), stocks=int(P.univ[d].any(0).sum()), days=int(d.sum()), cover={f["f"]: float(np.isfinite(P.F[f["f"]][P.univ & d[:, None]]).mean()) for f in spec["features"]})
for n, x, lo in (("new", s, 3), ("wscore", P.F["wscore"], 4.5)):
    rk = st.rank_pct(x, P.univ); res[n] = {}
    for h in H:
        ic = st.daily_ic(rk, fw[h][0], P.univ); ic[~d] = np.nan; m, t, k = st.nw_t(ic, h); res[n][h] = dict(ic=m, t=t, n=k, spread=spread(x, lo, 7, P, fw, h, d)[0])
res["buckets"] = bucket_table(s, [(0, 3), (3, 7), (7, 10.01)], ["紅", "黃", "綠"], P, fw, d, boot=False, bm=bm)
v = st.daily_ic(st.rank_pct(-P.vol60, P.univ), fw[60][1], P.univ); v[~d] = np.nan; res["risk_ic"] = st.nw_t(v, 60)
save("new_tpex", res); print(json.dumps(json.load(open(f"{OUT}/new_tpex.json")), ensure_ascii=False))
