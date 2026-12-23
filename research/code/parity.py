"""重播程式 vs 線上當時顯示的分數（git 歷史 data.json，晚間第一次收盤更新那版）。"""
import json, pandas as pd, numpy as np, panel as pn
from common import *
L = pd.DataFrame(json.load(open("/home/claude/work01/live_scores.json"))); L = L[L.c.isin(["2330", "6770", "2303", "2344", "1711", "6155", "1503", "1802", "3037"])]
P = pn.build(20250101, 20261222, flows=False); W = P.F["wscore"]; ci = {c: i for i, c in enumerate(P.codes)}; di = {d: i for i, d in enumerate(P.dates)}
rows = []
for r in L.sort_values("gen").itertuples():
    t, i = di.get(int(r.asOf.replace("-", ""))), ci[r.c]
    if t is None: continue
    rows.append(dict(asOf=r.asOf, gen=r.gen, c=r.c, live=r.score, mine=W[t, i], price_ok=abs(r.price - P.M["p"][t, i]) < .011, ma60d=abs(r.ma60 / P.ma[60][t, i] - 1), volr=r.volr, vr=P.F["volr"][t, i], eps=r.eps, pe=r.pe, tpe=P.pe[t, i]))
R = pd.DataFrame(rows); F = R[R.volr.notna()].groupby(["asOf", "c"]).first().reset_index(); F["d"] = (F.live - F.mine).round(2)
A = R.copy(); A["d"] = (A.live - A.mine).round(2)
o = dict(days=int(F.asOf.nunique()), n=len(F), exact=float((F.d.abs() < .05).mean()), within_half=float((F.d.abs() <= .5).mean()), price_ok=float(F.price_ok.mean()), ma60_maxdiff=float(F.ma60d.max()),
         all_runs=dict(n=len(A), exact=float((A.d.abs() < .05).mean()), within_half=float((A.d.abs() <= .5).mean())))
print(o); print(F[F.d.abs() >= .05].to_string()); save("parity", o)
