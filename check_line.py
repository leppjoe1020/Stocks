"""LINE 連線檢查：只讀取額度與好友數，不發送任何訊息。"""
import json, os, sys, urllib.request
from datetime import datetime, timedelta, timezone
from line_common import _get, load_cfg

if not os.environ.get("LINE_CHANNEL_ACCESS_TOKEN"):
    print("❌ 找不到 LINE_CHANNEL_ACCESS_TOKEN（GitHub Secrets 未設定）"); sys.exit(1)
try:
    info = _get("/info")
    print(f"✅ Token 有效，官方帳號：{info.get('displayName')}（{info.get('basicId')}）")
except Exception as e:
    print("❌ Token 無效或已過期：", e); sys.exit(1)

q = _get("/message/quota"); used = _get("/message/quota/consumption").get("totalUsage", 0)
limit = q.get("value") if q.get("type") == "limited" else None
print(f"本月額度：{limit if limit is not None else '無上限'}，已用 {used}" + (f"，剩 {limit - used}" if limit else ""))

day = (datetime.now(timezone(timedelta(hours=8))) - timedelta(days=2)).strftime("%Y%m%d")
try:
    f = _get(f"/insight/followers?date={day}")
    n = f.get("targetedReaches") or f.get("followers")
    print(f"好友數（{day}）：{f.get('followers')}，可觸及：{f.get('targetedReaches')}")
    if n and limit:
        est = n * (22 + 30)
        print(f"每月預估用量：{n} 人 ×（晚間 22 ＋ 晨報 30）＝ {est} 則 → {'夠用' if est <= limit else '不夠，月底晨報會自動停推'}")
except Exception as e:
    print("好友數查詢失敗（帳號人數太少時 LINE 不提供）：", e)

cfg = load_cfg()
print("晨報推播：", "開啟" if cfg["quota"].get("morning_enabled", True) else "關閉",
      "，週末", "開啟" if cfg["quota"].get("morning_weekend", True) else "關閉")
print("連線檢查完成，未發送任何訊息。")
