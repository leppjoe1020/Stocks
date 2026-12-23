import urllib.request,time,json,gzip
B="https://www.tpex.org.tw/www/zh-tw/afterTrading/"
o=[]
for u in ["otc?date=2024%2F01%2F05&type=EW&response=json","otc?date=2024%2F01%2F05&type=EW&id=&response=json","dailyQuotes?date=2024%2F01%2F05&type=EW&response=json","dailyQuotes?date=2024%2F01%2F05&response=json","otc?date=2019%2F03%2F05&type=EW&response=json"]:
    for k in range(2):
        t=time.time()
        try:
            r=urllib.request.urlopen(urllib.request.Request(B+u,headers={"User-Agent":"Mozilla/5.0 (research; low-rate)","Accept-Encoding":"gzip"}),timeout=90); b=r.read()
            z=len(b); b=gzip.decompress(b) if r.headers.get("Content-Encoding")=="gzip" else b; j=json.loads(b)
            o.append([u,round(time.time()-t,1),z,len(b),[[x.get("title"),x.get("fields"),len(x.get("data",[])),x.get("data",[None])[:1]] for x in j.get("tables",[])]])
        except Exception as e: o.append([u,round(time.time()-t,1),repr(e)[:200]])
        time.sleep(3)
json.dump(o,open("research/fetch/probe2.json","w"),ensure_ascii=False,indent=1)
