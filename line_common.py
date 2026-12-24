"""LINE 推播共用函式：讀設定、查額度、廣播。"""
import calendar
import datetime as dt
import json
import math
import os
import subprocess
import urllib.request

API = "https://api.line.me/v2/bot"
TW = dt.timezone(dt.timedelta(hours=8))
STATE = "push_state.json"


def load_cfg():
    with open("alerts.json", encoding="utf-8") as f:
        return json.load(f)


def _get(path):
    req = urllib.request.Request(API + path, headers={
        "Authorization": "Bearer " + os.environ["LINE_CHANNEL_ACCESS_TOKEN"]})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def usage():
    """回傳（本月上限, 已用）。查不到或沒有上限時回傳 None。"""
    try:
        q = _get("/message/quota")
        if q.get("type") != "limited":
            return None
        return q["value"], _get("/message/quota/consumption").get("totalUsage", 0)
    except Exception as e:  # 查額度失敗不阻擋推播
        print("查詢額度失敗：", e)
        return None


def remaining_quota():
    u = usage()
    return None if u is None else u[0] - u[1]


def evenings_left(today):
    """今天起到月底還有幾個平日，也就是晚報最多還要發幾次。"""
    last = calendar.monthrange(today.year, today.month)[1]
    return sum(dt.date(today.year, today.month, d).weekday() < 5 for d in range(today.day, last + 1))


def morning_allowed(u, state, today):
    """晨報能不能發：發完以後，剩下的額度要夠本月每一次晚報。回傳（可不可以, 說明）。
    好友人數用「開始記錄以後的用量 ÷ 廣播次數」估計；還估不出來時，先沿用保留 40 則的舊規則。"""
    if u is None:
        return True, "查不到額度，照常推"
    limit, used = u
    left, pushes = limit - used, state.get("pushes", 0)
    if state.get("base") is None:
        state["base"] = used          # 月初是 0；月中才啟用時，先前的用量不算進來
    if not pushes:
        return left >= 40, f"剩 {left} 則，還估不出好友人數"
    people = max(1, math.ceil((used - state["base"]) / pushes))
    need = people * evenings_left(today)
    return left - people >= need, f"剩 {left} 則，約 {people} 位好友，晚報還要留 {need} 則"


def broadcast(text):
    req = urllib.request.Request(
        API + "/message/broadcast",
        data=json.dumps({"messages": [{"type": "text", "text": text[:4900]}]}).encode(),
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer " + os.environ["LINE_CHANNEL_ACCESS_TOKEN"]})
    with urllib.request.urlopen(req, timeout=30) as r:
        print("LINE 廣播狀態：", r.status)


def load_state(today):
    """推播紀錄：避免同一天推兩次，也用來估好友人數。每月歸零。"""
    try:
        with open(STATE, encoding="utf-8") as f:
            s = json.load(f)
    except Exception:  # noqa: BLE001
        s = {}
    if s.get("month") != f"{today:%Y-%m}":
        s = {"month": f"{today:%Y-%m}", "pushes": 0, "evening": s.get("evening"), "morning": s.get("morning")}
    return s


def save_state(s, kind, day):
    s[kind], s["pushes"] = day, s.get("pushes", 0) + 1
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False)


def older(path, same):
    """git 歷史裡最近一份「和這次不同天」的檔案。same(內容) 回傳 True 代表同一天，要再往前找。"""
    try:
        hs = subprocess.run(["git", "log", "-12", "--format=%h", "--", path], capture_output=True, text=True, check=True).stdout.split()
        for h in hs:
            d = json.loads(subprocess.run(["git", "show", f"{h}:{path}"], capture_output=True, text=True, check=True).stdout)
            if not same(d):
                return d
    except Exception as e:  # noqa: BLE001
        print("讀不到前一份", path, repr(e)[:80])
    return None


def fmt_pct(v):
    return "—" if v is None else f"{v:+.2f}%"
