import numpy as np, pandas as pd, json
import panel as pn, stats as st
OUT = "/home/claude/work01/v2/research/results"
H = (5, 20, 60)
BUY, SELL, SELL_ETF = 0.001425 + 0.001, 0.001425 + 0.003 + 0.001, 0.001425 + 0.001 + 0.001

def save(name, obj):
    def cv(o):
        if isinstance(o, dict): return {str(k): cv(v) for k, v in o.items()}
        if isinstance(o, (list, tuple, np.ndarray)): return [cv(v) for v in o]
        if isinstance(o, (np.floating, float)): return None if not np.isfinite(o) else round(float(o), 5)
        if isinstance(o, (np.integer,)): return int(o)
        if isinstance(o, (np.bool_,)): return bool(o)
        return o
    json.dump(cv(obj), open(f"{OUT}/{name}.json", "w"), ensure_ascii=False, indent=1)

def bench(P, fw):
    i = list(P.codes).index("0050"); return {h: fw[h][0][:, i] for h in fw}

def bucket_table(score, edges, labels, P, fw, dsel, mask=None, boot=True, bm=None):
    """每個分數區間 × 持有天數：報酬分布、相對 0050 超額、期間最深跌幅、樣本數、區塊拔靴區間。"""
    mask = P.univ if mask is None else mask
    b0 = bm or bench(P, fw); res = {}
    for h in fw:
        r, m = fw[h]; ex = r - b0[h][:, None]; out = []
        base = mask & dsel[:, None] & np.isfinite(score) & np.isfinite(r) & np.isfinite(ex)
        for (a, b), lab in zip(edges, labels):
            k = base & (score >= a) & (score < b); n = int(k.sum())
            if n < 30: out.append(dict(b=lab, n=n)); continue
            R, E, Mx = r[k], ex[k], m[k]
            S = np.where(k, ex, 0).sum(1); C = k.sum(1).astype(float); Rr = np.where(k, r, 0).sum(1)
            q = np.quantile(R, [.1, .25, .5, .75, .9])
            d = dict(b=lab, n=n, days=int((C > 0).sum()), mean=R.mean(), med=q[2], p10=q[0], p25=q[1], p75=q[3], p90=q[4], win=(R > 0).mean(),
                     ex=E.mean(), exmed=np.median(E), beat=(E > 0).mean(), mae=np.nanmedian(Mx), mae10=np.nanquantile(Mx, .1))
            if boot:
                w = np.where(dsel)[0]; X = np.c_[S, C, Rr][w[0]:w[-1] + 1]
                lo, hi = st.block_boot(X, stat=lambda z: np.array([z[:, 0].sum() / z[:, 1].sum(), z[:, 2].sum() / z[:, 1].sum()])); d["ex_ci"] = [lo[0], hi[0]]; d["mean_ci"] = [lo[1], hi[1]]
            out.append(d)
        res[h] = out
    return res

def spread(score, lo, hi, P, fw, h, dsel, mask=None, dmin=1):
    """同一天綠燈平均 − 紅燈平均，再對日期平均；附區塊拔靴區間。"""
    mask = P.univ if mask is None else mask; r = fw[h][0]
    ok = mask & np.isfinite(r) & np.isfinite(score); g, d = ok & (score >= hi), ok & (score < lo)
    with np.errstate(all="ignore"):
        x = np.where(g, r, 0).sum(1) / g.sum(1) - np.where(d, r, 0).sum(1) / d.sum(1)
    x[(g.sum(1) < dmin) | (d.sum(1) < dmin) | ~dsel] = np.nan
    w = np.where(dsel)[0]; y = x[w[0]:w[-1] + 1]
    a = st.block_boot(y); m, t, n = st.nw_t(y, h)
    return dict(mean=m, t=t, n=n, ci=[a[0][0], a[1][0]]), x

def portfolio(P, pick, dsel, step=20, ret_only=False, cost=True):
    """每 step 天換股、等權、step 組錯開。第 t 日收盤出訊號 → t+1 日收盤成交。回傳每日報酬、平均換手率、平均檔數。
    pick(t, held) → 股票索引陣列。"""
    w = np.where(dsel)[0]; t0, t1 = w[0], len(P.dates) - 1; T = t1 - t0
    acc = np.zeros(T + 1); cnt = np.zeros(T + 1); to, nn = [], []
    c = P.cf
    for k in range(step):
        held = np.array([], int)
        for t in range(t0 + k, t1 - 1, step):
            s = pick(t, held); s = np.asarray(s, int); s = s[np.isfinite(c[t + 1, s])]
            e = min(t + 1 + step, t1)
            if len(s) == 0: r = np.zeros(e - t - 1); new = 0; out = len(held) and 1
            else:
                v = c[t + 1:e + 1][:, s] / c[t + 1, s]; pv = v.mean(1); r = pv[1:] / pv[:-1] - 1
                keep = np.intersect1d(s, held).size; new = 1 - keep / len(s); out = 1 - keep / len(held) if len(held) else 0
            if cost and len(r): r = r.copy(); r[0] = (1 + r[0]) * (1 - new * BUY - out * SELL) - 1
            acc[t + 2 - t0:e + 1 - t0] += r; cnt[t + 2 - t0:e + 1 - t0] += 1
            to.append(new); nn.append(len(s)); held = s
    out = np.where(cnt > 0, acc / np.maximum(cnt, 1), 0)
    return out, float(np.mean(to[step:])), float(np.mean(nn))

def perf(r, b=None):
    r = np.asarray(r); e = np.cumprod(1 + r); n = len(r) / 245
    d = dict(cagr=e[-1] ** (1 / n) - 1, vol=r.std() * np.sqrt(245), mdd=(e / np.maximum.accumulate(np.r_[1, e])[1:] - 1).min(), mult=e[-1])
    if b is not None:
        x = np.log1p(r) - np.log1p(b); lo, hi = st.block_boot(x); d["ex"] = x.mean() * 245; d["ex_ci"] = [lo[0] * 245, hi[0] * 245]
    return d

def composite(P, spec, univ=None):
    U = P.univ if univ is None else univ; acc = np.zeros(P.c.shape); n = np.zeros(P.c.shape)
    for f in spec["features"]:
        rk = st.rank_pct(P.F[f["f"]], U); rk = rk if f["sign"] > 0 else 1 - rk
        acc += np.where(np.isfinite(rk), rk, .5)
    comp = np.where(U, acc / len(spec["features"]), np.nan)
    return np.floor(st.rank_pct(comp, U) * 100 + .5) / 10, comp

GRID = np.arange(1, 100)
def table_from(P, spec, dsel):
    """可部署版：把一段期間股票池內的特徵分布濃縮成 99 個百分位門檻。"""
    k = P.univ & dsel[:, None]; T = {}; acc = np.zeros(P.c.shape)
    for f in spec["features"]:
        x = P.F[f["f"]]; T[f["f"]] = np.nanpercentile(x[k & np.isfinite(x)], GRID)
    comp = apply_table(P, spec, T)
    T["_comp"] = np.nanpercentile(comp[k], GRID); return T

def pct_of(x, g):
    lo = np.searchsorted(g, x, "left"); hi = np.searchsorted(g, x, "right"); return (lo + hi) / 2 / 100 + .005

def apply_table(P, spec, T, final=False):
    acc = np.zeros(P.c.shape)
    for f in spec["features"]:
        x = P.F[f["f"]]; q = np.where(np.isfinite(x), pct_of(np.nan_to_num(x), T[f["f"]]), .5); acc += q if f["sign"] > 0 else 1 - q
    comp = acc / len(spec["features"])
    return np.floor(pct_of(comp, T["_comp"]) * 100 + .5) / 10 if final else comp
