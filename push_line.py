"""資料更新後，廣播給所有加入官方帳號的好友。需要環境變數：
LINE_CHANNEL_ACCESS_TOKEN（Messaging API 的長期 channel access token）、PAGE_URL（你的 GitHub Pages 網址）
"""
import json, os, sys, urllib.request, datetime as dt

data = json.load(open("data.json", encoding="utf-8"))
today = (dt.datetime.utcnow() + dt.timedelta(hours=8)).date().isoformat()
if data["asOf"] != today:  # 休市日不推，省額度（輕用量每月只有 200 則）
    print(f"今天 {today} 沒有新資料（資料日 {data['asOf']}），略過推播")
    sys.exit(0)  # 正常略過，不要讓 Actions 標成失敗

m = data["market"]
bias = (m["idx"] / m["ma60"] - 1) * 100
state = "空頭" if m["idx"] < m["ma60"] and m["dir"] == "down" else "多頭" if m["idx"] > m["ma60"] and m["dir"] == "up" else "盤整"
text = (f"掌聲股利戰情室 {data['asOf']}\n"
        f"大盤：{state}\n加權 {m['idx']:,.2f} vs MA60 {m['ma60']:,.2f}\n"
        f"乖離 {bias:+.2f}%，MA60{'下彎' if m['dir'] == 'down' else '上彎'}\n\n"
        f"今日健檢與觀察名單：{os.environ['PAGE_URL']}")

req = urllib.request.Request(
    "https://api.line.me/v2/bot/message/broadcast",
    data=json.dumps({"messages": [{"type": "text", "text": text}]}).encode(),
    headers={"Content-Type": "application/json",
             "Authorization": "Bearer " + os.environ["LINE_CHANNEL_ACCESS_TOKEN"]})
print(urllib.request.urlopen(req).status)
