"""把歷史每一期重新跑過 gate.py，印出每一項攔截，用來算抓到幾個、誤攔幾個。
用法：python audit/replay.py            （在 repo 根目錄，讀 git 歷史）
"""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import gate  # noqa: E402


def git(*a):
    return subprocess.run(["git", *a], capture_output=True, text=True, check=True).stdout


def versions(path, ref="origin/main"):
    out = []
    for h in git("log", "--reverse", "--format=%h", ref, "--", path).split():
        out.append((h, json.loads(git("show", f"{h}:{path}"))))
    return out


def main():
    data = {}
    for h, d in versions("data.json"):
        if d.get("status") == "close":
            data.setdefault(d["asOf"], d)   # 當天第一份收盤資料＝寫評語時看到的那份
    truth = json.loads(Path("audit/market_truth_history.json").read_text())

    def near(x):  # 台幣是全天報價，和台北收盤不同口徑，不拿來比
        out = {}
        for k, v in x["markets"].items():
            iso = f"{x['date'][:4]}-{int(v['date'].split('/')[0]):02d}-{int(v['date'].split('/')[1]):02d}"
            if k != "twd" and iso in truth[k]:
                out[k] = {"date": iso, **truth[k][iso]}
        return out
    rows, hist, last = [], [], None
    for day in sorted(data):
        if last:
            rows += [("資料", day, i) for i in gate.check_data(data[day], data[last]).items]
        last = day
    for h, d in versions("data.json"):  # 遲到的排程寫進去的版本：個股日期不能比大盤新
        mix = [c for c, s in d["stocks"].items() if s.get("date", "") > (d.get("asOf") or "9")]
        if mix:
            rows.append(("資料", d["asOf"], {"level": "block", "rule": "日期混在一起", "where": h, "msg": f"{d['generated']} 寫入：大盤 {d['asOf']}，但 {len(mix)} 檔個股是隔天的價格"}))
    for h, x in versions("insights.json"):
        d = next(v for k, v in data.items() if k == x["date"])
        rep = gate.check_evening(x, d, hist[::-1])
        rows += [("晚報", x["date"], i) for i in rep.items]
        hist.append(x)
    prev = None
    for h, x in versions("morning.json"):
        rep = gate.check_morning(x, prev, near(x))
        rows += [("晨報", x["date"], i) for i in rep.items]
        prev = x
    for k, day, i in rows:
        print(f"{k}\t{day[5:]}\t{i['level']}\t{i['rule']}\t{i['where']}\t{i['msg']}")


if __name__ == "__main__":
    main()
