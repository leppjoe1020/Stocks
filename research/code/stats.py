import numpy as np, pandas as pd

def rank_pct(a, mask):
    """每日橫斷面百分位（0–1），只在股票池內。"""
    x = np.where(mask & np.isfinite(a), a, np.nan)
    df = pd.DataFrame(x); n = df.count(axis=1).to_numpy()[:, None]
    return (df.rank(axis=1).to_numpy() - 0.5) / np.where(n > 0, n, np.nan)

def daily_ic(rk, y, mask, min_n=50):
    """rk 已是百分位；y 為報酬。回傳每日 Spearman。"""
    ok = mask & np.isfinite(rk) & np.isfinite(y)
    a = np.where(ok, rk, np.nan); b = pd.DataFrame(np.where(ok, y, np.nan)).rank(axis=1).to_numpy()
    a = pd.DataFrame(a).rank(axis=1).to_numpy()
    n = ok.sum(1).astype(float); 
    with np.errstate(all="ignore"):
        am, bm = np.nansum(a, 1) / n, np.nansum(b, 1) / n
        A, B = np.nan_to_num(a - am[:, None]), np.nan_to_num(b - bm[:, None])
        ic = (A * B).sum(1) / np.sqrt((A ** 2).sum(1) * (B ** 2).sum(1))
    ic[n < min_n] = np.nan
    return ic

def nw_t(x, lag):
    x = np.asarray(x, float); x = x[np.isfinite(x)]; n = len(x)
    if n < lag * 3: return np.nan, np.nan, n
    m = x.mean(); e = x - m; s = (e @ e) / n
    for k in range(1, lag + 1): s += 2 * (1 - k / (lag + 1)) * (e[k:] @ e[:-k]) / n
    return m, m / np.sqrt(s / n), n

def block_boot(series, block=60, n=2000, seed=7, stat=None):
    """以日期為單位的移動區塊拔靴。series: (T,) 或 (T,K)；缺值日略過。"""
    x = np.asarray(series, float); x = x[:, None] if x.ndim == 1 else x
    T = len(x); rng = np.random.default_rng(seed); k = int(np.ceil(T / block))
    out = np.empty((n, x.shape[1] if stat is None else len(np.atleast_1d(stat(x)))))
    for i in range(n):
        st = rng.integers(0, max(T - block, 1), k); ix = (st[:, None] + np.arange(block)).ravel()[:T]
        out[i] = np.nanmean(x[ix], 0) if stat is None else stat(x[ix])
    return np.nanpercentile(out, [2.5, 97.5], axis=0)

def bh(p, q=0.05):
    p = np.asarray(p); o = np.argsort(p); m = len(p); th = q * (np.arange(1, m + 1)) / m
    k = np.where(p[o] <= th)[0]; r = np.zeros(m, bool)
    if len(k): r[o[:k.max() + 1]] = True
    return r
