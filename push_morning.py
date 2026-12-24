"""World晨報：Claude 每天早上把 morning.json 推到 repo 後，由 GitHub Actions 檢查、補數字、廣播。
需要環境變數：LINE_CHANNEL_ACCESS_TOKEN。格式見 README。

  python push_morning.py                今天的晨報還沒推過才推
  python push_morning.py --none 原因     今天沒有晨報時，明白說沒有
  加 --dry-run 只印出訊息，不推播、不改紀錄
"""
import datetime as dt
import json
import sys

from line_common import TW, broadcast, fmt_pct, load_cfg, load_state, morning_allowed, older, save_state, usage


def threshold_alerts(d, prev, cfg):
    """國際盤門檻警示。只看「上次推播之後才出現的收盤」：週末兩天不會再推一次週五的漲跌。"""
    M, mk, pm = cfg["morning"], d.get("markets", {}), (prev or {}).get("markets", {})
    red, yellow, green = [], [], []
    fresh = lambda k: mk.get(k, {}).get("chgPct") is not None and mk[k].get("date") != pm.get(k, {}).get("date")
    for k, label in (("spx", "S&P 500"), ("ndx", "Nasdaq"), ("dji", "Dow")):
        if fresh(k):
            v = mk[k]["chgPct"]
            if v <= M["us_index_drop_pct"]:
                (red if v <= M["us_index_drop_pct"] * 1.5 else yellow).append(f"{label} {fmt_pct(v)}")
            elif v >= M["us_index_jump_pct"]:
                green.append(f"{label} {fmt_pct(v)}")
    for k, label, th in (("sox", "費半", M["sox_move_pct"]), ("tsm", "台積電 ADR", M["tsm_adr_move_pct"]), ("brent", "Brent", M["brent_move_pct"])):
        if fresh(k) and abs(mk[k]["chgPct"]) >= th:
            v = mk[k]["chgPct"]
            # 油價漲跌對家人都是「要留意」，不分好壞
            (yellow if k == "brent" else green if v > 0 else red if v <= -th * 1.5 else yellow).append(f"{label} {fmt_pct(v)}")
    twd, was = mk.get("twd", {}).get("close"), pm.get("twd", {}).get("close")
    if twd is not None and twd >= M["twd_weak_level"] and (was is None or was < M["twd_weak_level"]):
        yellow.append(f"新台幣 {twd:.3f}，弱於 {M['twd_weak_level']}")
    return red, yellow, ["、".join(green)] if green else []      # 上漲合成一行，不擠掉要留意的


def message(d, prev, cfg):
    red, yellow, green = threshold_alerts(d, prev, cfg)
    old = {a.get("text") for a in (prev or {}).get("alerts", [])}
    for a in d.get("alerts", []):   # Claude 依新聞判斷的事件警示；和昨天一字不差就不再推
        if a.get("text") not in old:
            (red if a.get("level") == "red" else yellow).append(a.get("text", ""))
    lines = ([f"🔴 {t}" for t in red] + [f"🟡 {t}" for t in yellow] + [f"🟢 {t}" for t in green])[:cfg["morning"]["max_lines"]]
    mk = d.get("markets", {})
    rows = [f"{lab} {mk[k]['close']:,.2f}（{fmt_pct(mk[k].get('chgPct'))}，{mk[k].get('date', '')}）"
            for k, lab in (("twse", "台股加權"), ("spx", "S&P 500"), ("ndx", "Nasdaq"), ("tsm", "台積電ADR")) if mk.get(k, {}).get("close") is not None]
    new = dt.date.fromisoformat(d["date"]).weekday() < 5 or any(   # 週末第二天起不重貼同一組收盤
        mk.get(k, {}).get("date") != (prev or {}).get("markets", {}).get(k, {}).get("date") for k in ("twse", "spx"))
    text = f"World晨報｜{d['date']}\n\n今日大事\n" + "".join(f"・{b.get('tag', '')}｜{b.get('title', '')}\n" for b in d.get("big3", [])[:3])
    if rows:
        text += "\n市場\n" + "\n".join(rows) + "\n" if new else "\n市場：休市，沒有新的收盤\n"
    text += "\n警示\n" + "\n".join(lines) + "\n" if lines else "\n警示：今晨無觸發\n"
    if d.get("today"):
        text += "\n今日行程\n" + "\n".join(f"・{t}" for t in d["today"][:4]) + "\n"
    return text + f"\n全文：{d.get('url', '')}"


def main():
    dry, now, cfg = "--dry-run" in sys.argv, dt.datetime.now(TW), load_cfg()
    today, state = f"{now:%Y-%m-%d}", load_state(now.date())
    d = json.load(open("morning.json", encoding="utf-8"))
    if not cfg["quota"].get("morning_enabled", True):
        return print("晨報推播已關閉（alerts.json quota.morning_enabled=false）")
    if now.weekday() >= 5 and not cfg["quota"].get("morning_weekend", True):
        return print("週末不推晨報（alerts.json quota.morning_weekend=false），網頁照常更新")
    if state.get("morning") == today and not dry:
        return print("今天的晨報已經推過")
    if "--none" in sys.argv:
        if d.get("date") == today:
            return print("今天的晨報其實已經產生，不用說明")
        text = f"World晨報｜{today}\n今天沒有晨報：{sys.argv[sys.argv.index('--none') + 1]}"
    elif d.get("date") != today and not dry:
        return print(f"morning.json 日期 {d.get('date')} 不是今天 {today}，略過")
    elif not d.get("big3"):
        text = f"World晨報｜{today}\n今天的晨報沒有通過發布前檢查，先不推內容。"
    else:
        text = message(d, older("morning.json", lambda x: x.get("date") >= d["date"]), cfg)
    try:   # 昨晚的晚報沒推出去：早上補一句，不在半夜吵家人
        asof = json.load(open("data.json", encoding="utf-8")).get("asOf", "")
        if state.get("evening") and state["evening"] < asof < today:
            text += f"\n\n昨晚的戰情室沒有準時更新，{asof[5:].replace('-', '/')} 收盤資料已補上網頁。"
    except Exception as e:  # noqa: BLE001
        print("讀不到 data.json：", repr(e)[:80])
    print(text)
    if dry:
        return
    ok, info = morning_allowed(usage(), state.get("pushes"), now.date())
    print("額度：", info)
    if not ok:
        return print("::warning::本月額度要留給晚報，晨報不推")
    broadcast(text)
    save_state(state, "morning", today)


if __name__ == "__main__":
    main()
