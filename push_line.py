"""資料更新後，廣播給所有加入官方帳號的好友。需要環境變數：
LINE_CHANNEL_ACCESS_TOKEN（Messaging API 的長期 channel access token）、PAGE_URL（你的 GitHub Pages 網址）
只有在 data.json 是「今日收盤資料」時才推播，休市或資料異常時略過，省額度（輕用量每月 200 則）。
"""
import json, os, sys, urllib.request

data = json.load(open("data.json", encoding="utf-8"))
if data.get("status") != "close":
    print(f"資料狀態為「{data.get('statusText', data.get('status'))}」（資料日 {data.get('asOf')}），略過推播")
    sys.exit(0)

m = data["market"]
bias = m.get("bias")
if bias is None:
    bias = (m["idx"] / m["ma60"] - 1) * 100
state = "空頭" if m["idx"] < m["ma60"] and m["dir"] == "down" else "多頭" if m["idx"] > m["ma60"] and m["dir"] == "up" else "盤整"
chg = f"（{m['chg']:+.2f}%）" if m.get("chg") is not None else ""
text = (f"掌聲股利戰情室｜{data['asOf']} 收盤\n"
        f"大盤：{state}\n加權 {m['idx']:,.2f}{chg}\nMA60 {m['ma60']:,.2f}，乖離 {bias:+.2f}%，MA60{'下彎' if m['dir'] == 'down' else '上彎'}\n\n"
        f"持股健檢、觀察名單與今日新聞：{os.environ['PAGE_URL']}")
if data.get("summary", {}).get("stale"):
    text += f"\n（{data['summary']['stale']} 檔非最新收盤，詳見網頁）"

req = urllib.request.Request(
    "https://api.line.me/v2/bot/message/broadcast",
    data=json.dumps({"messages": [{"type": "text", "text": text}]}).encode(),
    headers={"Content-Type": "application/json",
             "Authorization": "Bearer " + os.environ["LINE_CHANNEL_ACCESS_TOKEN"]})
print(urllib.request.urlopen(req, timeout=30).status)
