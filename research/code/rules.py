"""Joe 的兩條規則：0050／006208 逢跌加碼；不攤平虧損個股。2007-01～2026-12。"""
import numpy as np, pandas as pd
import panel as pn, stats as st
from common import *
P = pn.build(20060101, 20261222, flows=False); ci = {c: i for i, c in enumerate(P.codes)}; res = {}; D = P.dates; ym = D // 100
first = np.where(np.r_[True, ym[1:] != ym[:-1]] & (D >= 20070101))[0]
def dip(code, start, win=60, rate=.01):
    c = P.cf[:, ci[code]]; p = P.pf[:, ci[code]]; hi = pd.Series(p).rolling(240, min_periods=60).max().to_numpy(); dd = p / hi - 1; m60 = pd.Series(p).rolling(60).mean().to_numpy()
    F = first[D[first] >= start]; T = len(D); g = (1 + rate) ** (1 / 245)
    def run(sig, base, t0, t1):           # 每月 1 萬；base 比例直接買，其餘放現金等訊號；訊號在 t 收盤、t+1 開盤（用收盤近似）成交
        cash = sh = 0.0; V = np.empty(t1 - t0); inv = 0; wait = 0; fs = set(F.tolist())
        for t in range(t0, t1):
            cash *= g
            if t in fs: inv += 1e4; sh += 1e4 * base * (1 - BUY) / c[t]; cash += 1e4 * (1 - base)
            if cash > 0 and sig is not None and t > 0 and sig[t - 1]: sh += cash * (1 - BUY) / c[t]; cash = 0
            V[t - t0] = sh * c[t] + cash; wait += cash / max(V[t - t0], 1)
        return V, inv, wait / (t1 - t0)
    strat = {"每月定額": (None, 1.0), "跌 5% 才買": (dd <= -.05, 0), "跌 10% 才買": (dd <= -.10, 0), "跌 15% 才買": (dd <= -.15, 0), "跌 20% 才買": (dd <= -.20, 0), "跌破季線才買": (p < m60, 0),
             "7 成定額＋3 成等跌 10%": (dd <= -.10, .7), "7 成定額＋3 成等跌 20%": (dd <= -.20, .7)}
    full, roll_ = {}, {}
    for n, (s, b) in strat.items():
        V, inv, w = run(s, b, F[0], T); full[n] = dict(final=V[-1], mult=V[-1] / inv, invested=inv, cash_share=w)
    A = {n: [] for n in strat}; starts = F[:-win] if len(F) > win else []
    for k, t0 in enumerate(starts):
        t1 = F[k + win]
        for n, (s, b) in strat.items(): A[n].append(run(s, b, t0, t1)[0][-1])
    base = np.array(A["每月定額"])
    for n in strat:
        r = np.array(A[n]) / base - 1
        roll_[n] = dict(win=float((r > 0).mean()), med=np.median(r), worst=r.min(), best=r.max(), p10=np.quantile(r, .1), p90=np.quantile(r, .9), mult_med=np.median(np.array(A[n]) / (win * 1e4)), mult_min=np.min(np.array(A[n]) / (win * 1e4)), loss=float((np.array(A[n]) < win * 1e4).mean()))
    # 跌到某深度時買一筆，之後 60/240 日 vs 任一天買
    f = {}
    for h in (60, 240):
        x = np.r_[c[h + 1:] / c[1:-h] - 1, np.full(h + 1, np.nan)]; ok = np.isfinite(x) & (D >= start); f[h] = {"任一天": dict(n=int(ok.sum()), med=np.median(x[ok]), mean=x[ok].mean(), win=(x[ok] > 0).mean(), p10=np.quantile(x[ok], .1))}
        for a, b, l in ((-.05, 0.01, "離高點 0–5%"), (-.10, -.05, "跌 5–10%"), (-.15, -.10, "跌 10–15%"), (-.20, -.15, "跌 15–20%"), (-.30, -.20, "跌 20–30%"), (-1, -.30, "跌逾 30%")):
            j = ok & (dd > a) & (dd <= b); ep = int((np.diff(np.where(j)[0]) > 60).sum() + 1) if j.any() else 0
            f[h][l] = dict(n=int(j.sum()), episodes=ep, med=np.median(x[j]), mean=x[j].mean(), win=(x[j] > 0).mean(), p10=np.quantile(x[j], .1)) if j.any() else dict(n=0)
    dc = dict(max_dd=float(np.nanmin(np.where(D >= start, dd, np.nan))), now_dd=float(dd[-1]), days_dd10=float(np.mean(dd[D >= start] <= -.1)), days_dd20=float(np.mean(dd[D >= start] <= -.2)))
    return dict(start=int(D[F[0]]), months=len(F), windows=len(starts), full=full, rolling5y=roll_, after=f, dd=dc)
res["dip_0050"] = dip("0050", 20070101); res["dip_006208"] = dip("006208", 20130101)
# ---- 不攤平 ----
cf, p, lo_ = P.cf, P.pf, P.l; i50 = ci["0050"]; T, N = cf.shape
ent = np.where(np.isfinite(P.o), P.o, P.c); entp = np.where(np.isfinite(P.M["o"]), P.M["o"] * (P.pf / np.where(np.isfinite(P.M["p"]), P.M["p"], np.nan)), P.pf)
ev = {x: [] for x in (15, 20, 30)}; e50 = {x: [] for x in (15, 20, 30)}; nbuy = 0; hit = {15: 0, 20: 0, 30: 0}
def scan(t, idx, store, cnt=None):
    cost = entp[t + 1, idx]; pth = p[t + 1:t + 241, idx] / cost - 1
    for x in store:
        z = pth <= -x / 100; any_ = z.any(0); f = z.argmax(0)
        if cnt is not None: cnt[x] += int(any_.sum())
        for j in np.where(any_)[0]: store[x].append((t, idx[j], t + 1 + f[j], cost[j]))
for t in first:
    if t + 241 >= T: continue
    u = np.where(P.univ[t] & np.isfinite(entp[t + 1]))[0]; nbuy += len(u); scan(t, u, ev, hit); scan(t, np.array([i50]), e50)
def after(E, single=False):
    o = {}; a = np.array([(q[0], q[1], q[2]) for q in E]); cost = np.array([q[3] for q in E]); s, e = a[:, 1].astype(int), a[:, 2].astype(int)
    # 同一檔同一個觸發日只算一次（成本取平均）
    df = pd.DataFrame(dict(s=s, e=e, cost=cost)).groupby(["s", "e"], as_index=False).cost.mean(); df = df[df.e + 1 < T]; s, e, cost = df.s.to_numpy(), df.e.to_numpy(), df.cost.to_numpy()
    o["events"] = len(df); o["stocks"] = int(df.s.nunique())
    for h in (60, 120, 240):
        k = e + 1 + h < T; a0 = ent[e[k] + 1, s[k]]; r = cf[e[k] + h, s[k]] / a0 - 1; b = cf[e[k] + h, i50] / ent[e[k] + 1, i50] - 1; g = np.isfinite(r) & np.isfinite(b); r, b, ek, sk, ck = r[g], b[g], e[k][g], s[k][g], cost[k][g]
        seg = np.stack([p[ek + 1 + j, sk] for j in range(h)]); pe = p[ek, sk]; mx, mn = np.nanmax(seg, 0), np.nanmin(seg, 0)
        uni = []
        if not single:
            U = P.univ[ek]; 
        S = np.zeros(T); C = np.zeros(T); np.add.at(S, ek, r - b); np.add.at(C, ek, 1); X = np.c_[S, C]; lo, hi = st.block_boot(X[first[0]:], stat=lambda z: np.array([z[:, 0].sum() / max(z[:, 1].sum(), 1)]))
        o[h] = dict(n=len(r), stock_mean=r.mean(), stock_med=np.median(r), etf_mean=b.mean(), ex_mean=(r - b).mean(), ex_ci=[lo[0], hi[0]], ex_med=np.median(r - b), beat=(r > b).mean(), p10=np.quantile(r, .1), p90=np.quantile(r, .9), up=(r > 0).mean(),
                    back_to_cost=(mx >= ck).mean(), avgdown_breakeven=(mx >= (ck + pe) / 2).mean(), further20=(mn <= pe * .8).mean(), further30=(mn <= pe * .7).mean(), etf_p10=np.quantile(b, .1), dates=len(np.unique(ek)))
    return o
res["avgdown"] = dict(buys=nbuy, hit={x: hit[x] / nbuy for x in hit}, stock={x: after(ev[x]) for x in ev}, etf={x: after(e50[x], True) for x in e50 if e50[x]}, etf_hit={x: len(e50[x]) / len([t for t in first if t + 241 < T]) for x in e50})
sub = {}
for n, (a, b) in {"2007–2016": (20070101, 20161231), "2017–2026": (20170101, 20261231)}.items(): sub[n] = after([q for q in ev[20] if a <= D[q[0]] <= b])[240]
res["avgdown"]["sub20"] = sub
# 對照：同一批日期、任一檔股票（不論有沒有套牢）對 0050
fw = pn.forward(P, (60, 120, 240)); dsel = D >= 20070101
res["avgdown"]["any_stock"] = {h: dict(ex_mean=float(np.nanmean((fw[h][0] - fw[h][0][:, [i50]])[P.univ & dsel[:, None]])), beat=float(np.mean((lambda z: z[np.isfinite(z)] > 0)((fw[h][0] - fw[h][0][:, [i50]])[P.univ & dsel[:, None]])))) for h in (60, 120, 240)}
save("rules", res); print("ok")
