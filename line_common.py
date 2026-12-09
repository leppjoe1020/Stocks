"""LINE 推播共用函式：讀設定、查額度、廣播。"""
import json, os, urllib.request

API = "https://api.line.me/v2/bot"


def load_cfg():
    with open("alerts.json", encoding="utf-8") as f:
        return json.load(f)


def _get(path):
    req = urllib.request.Request(API + path, headers={
        "Authorization": "Bearer " + os.environ["LINE_CHANNEL_ACCESS_TOKEN"]})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def remaining_quota():
    """回傳本月剩餘則數；查不到或無上限時回傳 None。"""
    try:
        q = _get("/message/quota")
        if q.get("type") != "limited":
            return None
        used = _get("/message/quota/consumption").get("totalUsage", 0)
        return q["value"] - used
    except Exception as e:  # 查額度失敗不阻擋推播
        print("查詢額度失敗：", e)
        return None


def broadcast(text):
    text = text[:4900]
    req = urllib.request.Request(
        API + "/message/broadcast",
        data=json.dumps({"messages": [{"type": "text", "text": text}]}).encode(),
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer " + os.environ["LINE_CHANNEL_ACCESS_TOKEN"]})
    with urllib.request.urlopen(req, timeout=30) as r:
        print("LINE 廣播狀態：", r.status)


def fmt_pct(v):
    return "—" if v is None else f"{v:+.2f}%"
