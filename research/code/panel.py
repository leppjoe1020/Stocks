"""把逐年 parquet 組成「日期 × 股票」矩陣，做官方參考價還原，並算好所有特徵。

build(start, end)：只讀到 end 為止的資料——樣本內階段傳 20171231，程式就碰不到之後的任何數字。
"""
import glob, json, os
import numpy as np, pandas as pd

DATA = os.environ.get("SC_DATA", "/home/claude/work01/repo/research/data")
rd = lambda n: pd.read_parquet(f"{DATA}/{n}.parquet")


def _years(prefix, y0, y1):
    fs = [f"{DATA}/{prefix}_{y}.parquet" for y in range(y0, y1 + 1)]
    fs = [f for f in fs if os.path.exists(f)]
    return pd.concat([pd.read_parquet(f) for f in fs], ignore_index=True) if fs else None


def load(start, end, market="twse"):
    y0, y1 = start // 10000, end // 10000
    px = _years("px" if market == "twse" else "otc", y0, y1)
    px = px[(px.d >= start) & (px.d <= end)]
    if market == "twse":
        etf = px.c.str.startswith("00")
        nm = {}
        for y in range(y0, y1 + 1):
            f = f"{DATA}/names_{y}.json"
            if os.path.exists(f): nm.update(json.load(open(f)))
        dr = {c for c, n in nm.items() if "DR" in n.upper()}
        px = px[~px.c.isin(dr)]
    px = px.drop_duplicates(["d", "c"])
    dates = np.sort(px.d.unique()); codes = np.sort(px.c.unique())
    di = pd.Index(dates).get_indexer(px.d); ci = pd.Index(codes).get_indexer(px.c)
    M = {}
    for k in [c for c in ["o", "h", "l", "p", "vol", "value", "pe", "chg"] if c in px]:
        a = np.full((len(dates), len(codes)), np.nan, "float32"); a[di, ci] = px[k].to_numpy("float32"); M[k] = a
    if market == "twse":
        s = np.zeros((len(dates), len(codes)), "int8"); s[di, ci] = px.sg.map({"+": 1, "-": -1, "X": 9}).fillna(0).to_numpy("int8"); M["sg"] = s
    L = np.zeros((len(dates), len(codes)), bool); L[di, ci] = True
    M["listed"] = L
    for k in "ohlp":
        M[k][~(M[k] > 0)] = np.nan
    return dates, codes, M


def event_factors(dates, codes, M, market="twse"):
    """回傳 (含息還原, 只還原非現金事件) 兩組每日事件係數：ref / 前收。"""
    T, N = M["p"].shape
    ft = np.ones((T, N)); fp = np.ones((T, N))
    pf = pd.DataFrame(M["p"]).ffill().to_numpy()
    prev = np.vstack([np.full(N, np.nan), pf[:-1]])
    info = {}
    if market == "twse":
        ci = {c: i for i, c in enumerate(codes)}
        ex = rd("exright"); ev = rd("events")
        ex = ex[(ex.d >= dates[0]) & (ex.d <= dates[-1])]; ev = ev[(ev.d >= dates[0]) & (ev.d <= dates[-1])]
        # 用「減除股利參考價」：只扣現金與股票股利，不把現金增資認股權當成白拿的報酬；
        # 除權息日遇颱風休市就順延到下一個交易日
        for d, c, b, r, kind, cash in ex[["d", "c", "before", "ref_div", "kind", "cash"]].itertuples(index=False):
            i = ci.get(c); t = np.searchsorted(dates, d)
            if i is None or t >= T or not (b > 0 and r > 0): continue
            ft[t, i] *= r / b
            if kind == "權": fp[t, i] *= r / b
            elif kind == "權息": fp[t, i] *= (r / (b - cash)) if cash == cash and b > cash else r / b
        for kind, d, c, b, r in ev[["kind", "d", "c", "before", "ref"]].itertuples(index=False):
            i = ci.get(c); t = np.searchsorted(dates, d)
            if i is None or t >= T or not (b > 0 and r > 0): continue
            ft[t, i] *= r / b; fp[t, i] *= r / b
    else:
        # 櫃買：除權息表的「減除股利參考價」；減資等其他事件由下方殘餘檢查處理
        ci = {c: i for i, c in enumerate(codes)}
        ex = _years("otcex", dates[0] // 10000, dates[-1] // 10000)
        for d, c, b, r in ex[["d", "c", "before", "ref_div"]].itertuples(index=False):
            i = ci.get(c); t = np.searchsorted(dates, d)
            if i is None or t >= T or not (b > 0 and r > 0): continue
            ft[t, i] *= r / b
            if r / b < .9: fp[t, i] *= r / b
    # 殘餘檢查：還原後單日漲跌仍超過漲跌幅限制 → 沒有官方參考價的事件（多為 2011 年前減資）或新上市前五日
    r = M["p"] / (prev * ft) - 1
    lim = np.where(dates < 20150601, 0.0715, 0.1015)[:, None]
    dom = np.array([not c.startswith("00") or c in ("0050", "0056", "006208") for c in codes])  # 槓桿／海外 ETF 漲跌幅較寬，不套用
    bad = np.isfinite(r) & (np.abs(r) > lim + 0.01) & dom[None, :]
    if "chg" in M and market != "twse":       # 櫃買：用當日漲跌回推參考價
        ref = M["p"] - M["chg"]; ok = bad & np.isfinite(ref) & (ref > 0) & (np.abs(M["p"] / ref - 1) <= lim + 0.01)
    else:
        ref = np.where(np.isin(M["sg"], [1, -1]), M["p"] - M["sg"] * M["chg"], np.nan)
        ok = bad & np.isfinite(ref) & (ref > 0) & (np.abs(M["p"] / ref - 1) <= lim + 0.01) & (np.abs(ref / prev - 1) > 0.05)
    ft[ok] = (ref / prev)[ok]; fp[ok] = (ref / prev)[ok]
    seen = np.cumsum(M["listed"], 0)
    rest = bad & ~ok & (seen > 10)
    ft[rest] = (M["p"] / prev)[rest]; fp[rest] = (M["p"] / prev)[rest]   # 無法判定：當日報酬視為 0
    info["fixed_by_change"] = int((ok & (seen > 10)).sum()); info["neutralised"] = int(rest.sum())
    info["neutralised_list"] = [(int(dates[t]), codes[i], float(prev[t, i]), float(M["p"][t, i])) for t, i in zip(*np.where(rest))]
    return ft, fp, info


def back_adjust(f):
    """事件係數 → 往回還原乘數（最後一天＝1）。"""
    g = np.cumprod(f[::-1], 0)[::-1]
    return np.vstack([g[1:], np.ones(f.shape[1])])


def roll(a, n, fn="mean", minp=None):
    r = pd.DataFrame(a).rolling(n, min_periods=minp or n)
    return getattr(r, fn)().to_numpy()


def lag(a, n):
    out = np.full_like(a, np.nan, dtype="float64"); out[n:] = a[:-n]; return out


class Panel: pass


def build(start, end, market="twse", flows=True):
    P = Panel(); dates, codes, M = load(start, end, market)
    ft, fp, info = event_factors(dates, codes, M, market)
    P.dates, P.codes, P.M, P.info = dates, codes, M, info
    at, ap = back_adjust(ft), back_adjust(fp)
    P.p = M["p"] * ap                                   # 線上用的「只還原分割」價
    P.c, P.o, P.l, P.h = [np.where(M[k] > 0, M[k] * at, np.nan) for k in "polh"][0], M["o"] * at, M["l"] * at, M["h"] * at
    P.cf = pd.DataFrame(P.c).ffill().to_numpy()          # 停牌、下市後沿用最後成交價
    pf = pd.DataFrame(P.p).ffill().to_numpy()
    P.listed = M["listed"]; T, N = P.c.shape
    idx = pd.concat([rd(f"idx_{y}") for y in range(start // 10000, end // 10000 + 1)], ignore_index=True)
    idx["d"] = idx.date.str.replace("-", "").astype(int); idx = idx.set_index("d").reindex(dates)
    P.taiex = idx.taiex.to_numpy("float64"); P.taiex_tr = pd.to_numeric(idx.taiex_tr).to_numpy("float64")
    P.is_etf = np.array([c.startswith("00") for c in codes]); P.stock = ~P.is_etf
    val20 = roll(np.nan_to_num(M["value"]), 20); age = np.cumsum(P.listed, 0)
    P.val20 = val20
    P.univ = P.listed & P.stock[None, :] & (age >= 120) & (val20 >= 2e7) & np.isfinite(M["p"])
    # ---- 特徵（全部只用第 t 日收盤以前的資料）----
    F = {}
    ma = {n: roll(pf, n) for n in (5, 20, 60, 120, 240)}
    P.ma = ma; P.pf = pf
    for n in ma: F[f"p_ma{n}"] = pf / ma[n] - 1
    for n in (5, 20, 60): F[f"ret{n}"] = P.cf / lag(P.cf, n) - 1
    F["mom120_20"] = lag(P.cf, 20) / lag(P.cf, 120) - 1; F["mom240_20"] = lag(P.cf, 20) / lag(P.cf, 240) - 1
    F["high52"] = P.cf / roll(P.cf, 240, "max", 120) - 1
    v = np.nan_to_num(M["vol"].astype("float64")); F["volr"] = v / np.where(roll(v, 20) > 0, roll(v, 20), np.nan)
    F["above60"] = np.where(np.isfinite(ma[60]), (pf > ma[60]).astype(float), np.nan)
    if market == "twse":
        pe = pd.DataFrame(M["pe"]).ffill(limit=5).to_numpy(); P.pe = pe
        P.eps_pos = pe > 0
        F["ep"] = np.where(np.isfinite(pe), np.where(pe > 0, 1 / np.where(pe > 0, pe, 1), 0), np.nan)
    pb = _years("pb" if market == "twse" else "otcpb", start // 10000, end // 10000)
    ci = pd.Index(codes)
    def snap(col):
        a = np.full((T, N), np.nan)
        q = pb[pb.c.isin(codes) & pb.d.isin(dates)]
        a[pd.Index(dates).get_indexer(q.d), ci.get_indexer(q.c)] = q[col].to_numpy("float64")
        return a
    snp = np.where(np.isfinite(snap("pb")), pf, np.nan); snp = pd.DataFrame(snp).ffill(limit=45).to_numpy()
    s = pd.DataFrame(snap("pb")).ffill(limit=45).to_numpy(); F["bp"] = np.where(s > 0, 1 / s, np.nan) * snp / pf
    s = pd.DataFrame(snap("dy")).ffill(limit=45).to_numpy(); F["dy"] = s * snp / pf
    if market != "twse":
        s = pd.DataFrame(snap("pe")).ffill(limit=45).to_numpy(); P.pe = np.where(s > 0, s * pf / snp, np.nan)
        P.pe = np.where(np.isfinite(snp) & ~(s > 0), 0, P.pe); F["ep"] = np.where(P.pe > 0, 1 / np.where(P.pe > 0, P.pe, 1), np.where(P.pe == 0, 0, np.nan))
    # 月營收：次月 12 日起可用
    rv = _years("rev", start // 10000, end // 10000)
    if rv is not None:
        rv = rv.drop_duplicates(["ym", "c"], keep="first"); yms = np.sort(rv.ym.unique())
        R = rv.pivot(index="ym", columns="c", values="rev").reindex(index=yms, columns=codes).to_numpy("float64")
        L_ = rv.pivot(index="ym", columns="c", values="rev_ly").reindex(index=yms, columns=codes).to_numpy("float64")
        R[~(R > 0)] = np.nan; L_[~(L_ > 0)] = np.nan
        s3 = lambda a, n: roll(a, n)
        y1 = R / L_ - 1; y3 = s3(R, 3) / s3(L_, 3) - 1; y12 = s3(R, 12) / s3(L_, 12) - 1
        nh = np.where(np.isfinite(roll(R, 12)), (R >= roll(R, 12, "max") - 1e-9).astype(float), np.nan)
        avail = []
        for ym in yms:
            y, m = divmod(int(ym), 100); y, m = (y + 1, 1) if m == 12 else (y, m + 1); avail.append(y * 10000 + m * 100 + 12)
        k = np.searchsorted(np.array(avail), dates, side="right") - 1
        age_ok = np.array([kk >= 0 and dates[t] - avail[kk] < 200 for t, kk in enumerate(k)])  # 過舊就不用
        for nme, a in {"rev_yoy": y1, "rev_yoy3": y3, "rev_acc": y3 - y12, "rev_high": nh}.items():
            F[nme] = np.where(age_ok[:, None], a[np.maximum(k, 0)], np.nan)
        ind = rv.sort_values("ym").drop_duplicates("c", keep="last").set_index("c").ind; P.industry = ind.reindex(codes).to_numpy()
    if flows and market == "twse":
        t8 = _years("t86", max(2012, start // 10000), end // 10000)
        if t8 is not None:
            t8 = t8[t8.c.isin(codes) & t8.d.isin(dates)].drop_duplicates(["d", "c"])
            has = np.isin(dates, t8.d.unique())
            for k_, nm in (("fi", "fi"), ("it", "it")):
                a = np.zeros((T, N)); a[pd.Index(dates).get_indexer(t8.d), ci.get_indexer(t8.c)] = t8[k_].to_numpy("float64")
                a[~has] = np.nan; a[(dates < 20120502)] = np.nan
                for n in (5, 20):
                    sv = roll(v, n); F[f"{nm}{n}"] = roll(a, n) / np.where(sv > 0, sv, np.nan)
    # 現行觀察名單分數，照 index.html 的 wscore() 逐項重算（四捨五入到小數兩位的輸入）
    F["wscore"] = wscore(pf, ma, v, P.pe if hasattr(P, "pe") else None)
    P.F = F
    lr = np.log(P.cf / lag(P.cf, 1)); lr[~P.listed] = np.nan
    P.vol60 = roll(lr, 60, "std", 40) * np.sqrt(245); P.vol240 = roll(lr, 240, "std", 120) * np.sqrt(245)
    return P


def wscore(pf, ma, vol, pe):
    r2 = lambda x: np.floor(x * 100 + 0.5) / 100
    p = r2(pf); m5, m20, m60 = r2(ma[5]), r2(ma[20]), r2(ma[60]); ret5 = r2((pf / lag(pf, 5) - 1) * 100)
    s = np.full(pf.shape, 3.0)
    s += (p > m5) * 1.0 + (p > m20) * 1.5 + (np.isfinite(m60) & (p > m60)) * 1.5
    s += (np.isfinite(m60) & (m5 > m20) & (m20 > m60)) * 1.0
    s += np.nan_to_num(np.clip(ret5 / 5, -1, 1))
    v20 = roll(vol, 20); vr = r2(vol / np.where(v20 > 0, v20, np.nan)); s += (np.nan_to_num(vr) > 1.2) * (np.nan_to_num(ret5) > 0) * 0.5
    if pe is not None:
        s -= np.where(np.isfinite(pe) & (pe <= 0), 1.0, 0); s -= np.where(np.isfinite(pe) & (pe > 40), 0.5, 0)
    s = np.floor(np.clip(s, 0, 10) * 10 + 0.5) / 10
    s[~np.isfinite(m20)] = np.nan
    return s


def forward(P, H=(5, 20, 60)):
    """第 t 日收盤後看到分數 → t+1 開盤買 → t+h 收盤。回傳報酬與期間最深跌幅（對買進價）。"""
    T, N = P.c.shape
    ent = np.where(np.isfinite(P.o), P.o, P.c); ent = np.vstack([ent[1:], np.full(N, np.nan)])
    low = pd.DataFrame(np.where(np.isfinite(P.l), P.l, P.cf)).to_numpy()
    out = {}
    for h in H:
        ex = np.full((T, N), np.nan); ex[:-h] = P.cf[h:]
        r = ex / ent - 1
        m = pd.DataFrame(low[::-1]).rolling(h, min_periods=h).min().to_numpy()[::-1]  # min over t..t+h-1
        mm = np.full((T, N), np.nan); mm[:-1] = m[1:]; mm[T - h:] = np.nan
        out[h] = (r, np.minimum(mm / ent - 1, 0))
    return out
