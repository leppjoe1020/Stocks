"""給網頁用的描述性數字：波動分箱的歷史回檔（2007–2026 全期）、新分數在多空環境的表現、最新對照表檔。"""
import json
import panel as pn, stats as st
from common import *
spec = json.load(open(f"{OUT}/frozen_spec.json"))
P = pn.build(20060101, 20261222); fw = pn.forward(P, H); D = P.dates; d = D >= 20070101; oos = D >= 20180101; U = P.univ; bm = bench(P, fw); res = {}
v, m = P.vol60, fw[60][1]; k = U & d[:, None] & np.isfinite(v) & np.isfinite(m); ed = [0, .15, .20, .25, .30, .35, .40, .45, .50, .60, 9]
res["vol_bins"] = [dict(lo=a, hi=b, n=int((j := k & (v >= a) & (v < b)).sum()), med=float(np.median(m[j])), w10=float(np.quantile(m[j], .1)), p20=float((m[j] <= -.2).mean())) for a, b in zip(ed[:-1], ed[1:])]
i = list(P.codes).index("0050"); x = m[d, i]; res["etf0050"] = dict(med=float(np.nanmedian(x)), w10=float(np.nanquantile(x, .1)), p20=float(np.nanmean(x[np.isfinite(x)] <= -.2)))
s, comp = composite(P, spec); m60 = pd.Series(P.taiex).rolling(60).mean().to_numpy(); dn = m60 < pn.lag(m60[:, None], 5)[:, 0]; bear = (P.taiex < m60) & dn; bull = (P.taiex > m60) & ~dn
res["new_regime"] = {n: {h: dict(ic=st.nw_t(np.where(q & oos, st.daily_ic(st.rank_pct(s, U), fw[h][0], U), np.nan), h)[:2], b=[(b["b"], b.get("mean"), b.get("ex"), b.get("beat")) for b in bucket_table(s, [(0, 3), (3, 7), (7, 10.01)], ["紅", "黃", "綠"], P, {h: fw[h]}, q & oos, boot=False, bm=bm)[h]]) for h in (20, 60)} for n, q in (("多頭", bull), ("盤整", ~bull & ~bear), ("空頭", bear))}
WL = ["2330", "6770", "2303", "2344", "1711", "6155", "1503", "1802", "3037"]; T = table_from(P, spec, D > 20251222); a = apply_table(P, spec, T, True); a2 = apply_table(P, spec, T)
res["today"] = {c: dict(xs=s[-1, j], table=a[-1, j], comp=a2[-1, j], old=P.F["wscore"][-1, j], vol60=v[-1, j], **{f["f"]: P.F[f["f"]][-1, j] for f in spec["features"]}) for c in WL for j in [list(P.codes).index(c)]}
save("extras", res)
R = json.load(open(f"{OUT}/extras.json"))
g = lambda x: float(f"{x:.5g}")
json.dump(dict(built="2026-12-22", window="2025-12-23～2026-12-22", features=spec["features"], tables={k: [g(x) for x in v] for k, v in T.items()}, risk=dict(low=round(spec["risk"]["terciles"][0], 3), high=round(spec["risk"]["terciles"][1], 3), bins=[dict(hi=b["hi"], n=b["n"], med=round(b["med"], 3), w10=round(b["w10"], 3), p20=round(b["p20"], 3)) for b in R["vol_bins"]], etf={k: round(v, 3) for k, v in R["etf0050"].items()})), open("/home/claude/work01/v2/score_table.json", "w"), ensure_ascii=False, separators=(",", ":"))
print(json.dumps(R, ensure_ascii=False))
