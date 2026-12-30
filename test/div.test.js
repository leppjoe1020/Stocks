/* 股利計算核心的測試：每個期望值都是手算的。node test/div.test.js */
const D=require("../div.js"),A=require("assert"),near=(a,b,e=1e-6)=>A(Math.abs(a-b)<e,`${a} != ${b}`);
const T=20261229;
// [除息日, 現金, 配股率, 發放日, 除息前收盤, 填息天數, 旗標]
const V={asOf:20261228,from:20241001,cal:{closed:[20270101,20270202,20270203,20270204,20270205,20270208,20270209,20270210],extra:[20260207]},
 splits:{"0050":[[20250618,4]]},
 plan:{"2330":[[20261110,9,0,202609]],"8888":[[20260301,0,0,202512]],"1102":[[20260513,0,0,202603],[20261111,0,0,202609]],"7777":[[20261201,1.5,0,202612]]},
 rows:{
  "0050":[[20260721,.6,0,20260810,99.2,1,0],[20260122,1,0,20260211,71.85,2,0],[20250721,.36,0,20250808,51.45,9,0],[20250117,2.7,0,20250220,198.05,2,0]],
  "2330":[[20261210,7,0,20270107,2120,7,0],[20260916,7,0,20261008,2385,2,0],[20260611,6,0,20260709,2255,2,0],[20260317,6,0,20260409,1845,1,0,202509],[20251211,5,0,20260108,1505,11,0]],
  "0056":[[20270121,null,0,null,null,null,1],[20261022,1.72,0,20261111,58.75,null,0],[20260721,1.35,0,20260810,49.95,2,0],[20260423,1,0,20260514,42.61,8,0],[20260122,.866,0,20260211,38.21,1,0]],
  "2454":[[20270105,24.5,0,20270129,null,null,0],[20260707,24.5,0,20260731,1400,5,0]],
  "8888":[[20260701,2,0,20260801,50,3,0,202412]],
  "1102":[[20260716,2.3,0,20260814,40,5,0,202512]],
  "1111":[[20260810,0,.05,null,40,4,0],[20260701,1,0,20260801,41,6,0]]}};
const ev=(p,t=T)=>D.plan(p,V,t);
// 交易日：元旦休市、農曆年前最後交易日 2/1、補行交易的週六
A.strictEqual(D.prevTrading(20270104,V),20261231);A.strictEqual(D.prevTrading(20270211,V),20270201);A(D.isTrading(20260207,V));A(!D.isTrading(20270103,V));
A.strictEqual(D.countTrading(20261228,20270104,V),5);
// 台積電 200 股：12/10 已除息、1/7 入帳 1,400；今年入帳 1/8、4/9、7/9、10/8 四次＝(5+6+6+7)*200
let r=ev({h:[{c:"2330",n:"台積電",q:200}]});
A.strictEqual(r.first.payD,20270107);A.strictEqual(r.first.amt,1400);A.strictEqual(r.first.st,"done");A.strictEqual(r.gotSum,4800);A.strictEqual(r.waitYear,0);
// 未來一年：1/7 的 7＋董事會已決議 9（3 月）＋去年 6 月的 6＋去年 9 月的 7；去年 12 月那筆往後推要到 2028/1 才入帳，不算
A.strictEqual(r.sum12,(7+9+6+7)*200);A.strictEqual(r.ann12,(7+9)*200);A.strictEqual(r.est12,(6+7)*200);
A.deepStrictEqual(r.ahead.map(e=>[e.ex,e.cash,e.st]),[[20270317,9,"plan"],[20270611,6,"est"],[20270916,7,"est"],[20271210,7,"est"]]);
A.strictEqual(r.months.reduce((s,m)=>s+m.sure+m.est,0),r.sum12);A(r.months.length<=13);
// 零股一樣領，不足 1 元捨去：37 股 × 7 = 259
A.strictEqual(ev({h:[{c:"2330",n:"台積電",q:37}]}).first.amt,259);A.strictEqual(D.money({cash:.36,ratio:0},7).amt,2);
// 買進日：除息日當天才買，領不到；前一天買，領得到
A.strictEqual(ev({h:[{c:"2330",q:200,bd:"2026-12-10"}]}).wait.length,0);A.strictEqual(ev({h:[{c:"2330",q:200,bd:"2026-12-09"}]}).wait[0].amt,1400);
A.strictEqual(ev({h:[{c:"2330",q:200,bd:"2026-06-11"}]}).gotSum,1400);
// 分割：0050 現在 4000 股＝分割前 1000 股。2025/1 每股 2.7 配在 1000 股上；預估用換算後的每股金額
A.strictEqual(D.heldAt({h:[]},{c:"0050",q:4000},{c:"0050",ex:20250117},V,T).q,1000);
r=ev({h:[{c:"0050",n:"元大台灣50",q:4000}]});A.strictEqual(r.gotSum,4000+2400);A.strictEqual(r.lastSum,2700+1440);A.strictEqual(r.sum12,6400);A.strictEqual(r.first.st,"est");
// 尚未按換算的 006208：官方分割表出現後，股數與歷史金額要同一個基準，預估總額不變
const V6={...V,rows:{"006208":[[20261117,3.88,0,20261210,220.85,13,0],[20260716,4.75,0,20260810,246.6,34,0]]},splits:{}},p6={h:[{c:"006208",n:"富",q:1000}]};
const b6=D.plan(p6,V6,20270222).sum12,ev6=[{type:"split",code:"006208",from:"2027-02-23",ratio:6}];
A.strictEqual(b6,4750+3880);
const W6=D.withEvents(V6,ev6,20270223);A.deepStrictEqual(W6.splits["006208"],[[20270223,6]]);A.deepStrictEqual(D.withEvents(V6,ev6,20270222).splits,{});
A.strictEqual(D.plan({h:[{...p6.h[0],pend:20270223}]},W6,20270223).sum12,8630);              // 還沒按換算
A.strictEqual(D.plan({h:[{...p6.h[0],q:6000,sp:"2027-02-23"}]},W6,20270223).sum12,8630);     // 已經換算
A.strictEqual(D.withEvents({...V6,splits:{"006208":[[20270224,6]]}},ev6,20270301).splits["006208"].length,1); // 官方日期差一天，不會重複換算
// 0056：日期已定、金額待公告 → 沿用去年同期 0.866；其餘三次照去年
r=ev({h:[{c:"0056",n:"元大高股息",q:10000}]});
A.strictEqual(r.ahead[0].st,"amt");A.strictEqual(r.ahead[0].amt,8660);A.strictEqual(r.ahead.length,4);A.strictEqual(r.first.ex,20270121);A.strictEqual(r.first.payD,20270210);
near(r.sum12,8660+10000+13500+17200);A.strictEqual(r.ann12,0);
// 已公告的下一次會取代推估，不會兩筆都算；間隔不同的兩次也不會互相吃掉
r=ev({h:[{c:"2454",n:"聯發科",q:1000}]});A.deepStrictEqual(r.ahead.map(e=>[e.ex,e.st]),[[20270105,"ann"],[20270707,"est"]]);
A.strictEqual(r.first.ex,20270105);A.strictEqual(r.second.ex,20270707);
// 二代健保：達 2 萬才扣、按全額；19,999 不扣；單筆超過 1,000 萬只算到 1,000 萬
A.strictEqual(D.nhi(19999),0);A.strictEqual(D.nhi(20000),422);A.strictEqual(D.nhi(24500),517);A.strictEqual(D.nhi(30000),633); // 3 萬扣 633 是健保署自己舉的例子
A.strictEqual(D.money({c:"9105",cash:1,ratio:0},50000).nhi,0);A.strictEqual(D.nhi(2e7),211000);A.strictEqual(r.ahead[0].nhi,517);
// 同一次有配股時，配股按面額 10 元併計
A.strictEqual(D.money({cash:1,ratio:.1},15000).nhi,Math.round((15000+15000)*.0211));A.strictEqual(D.money({cash:0,ratio:.05},1000).stk,50);
// 董事會決議不配發：拿掉推估那一筆；沒有前例但決議要發：列出來、沒有日期
A.strictEqual(ev({h:[{c:"8888",q:1000}]}).ahead.length,0);
r=ev({h:[{c:"7777",q:1000}]});A.strictEqual(r.ahead[0].st,"plan");A.strictEqual(r.noDate,1500);A.strictEqual(r.sum12,1500);A.strictEqual(r.noData.length,0);
// 每季都決議、但前三季決議 0 元的公司：只有同一期才互相取代，不能把年度那筆誤刪
A.deepStrictEqual(ev({h:[{c:"1102",q:1000}]}).ahead.map(e=>[e.ex,e.amt,e.st]),[[20270716,2300,"est"]]);
// 公司先講了日期（還沒上觀測站）：用那個日期，標明來源；日期過了就不再用
r=D.plan({h:[{c:"2330",q:200}]},{...V,plan:{"2330":[[20261110,9,0,202609,20270311,20270408]]}},T);
A.deepStrictEqual([r.ahead[0].ex,r.ahead[0].pay,r.ahead[0].st,r.ahead[0].via,r.ahead[0].amt],[20270311,20270408,"ann","y",1800]);A.strictEqual(r.ahead.length,4);
// 去年的公告沒寫所屬期間：決議那筆要取代它，不能兩筆都算
r=D.plan({h:[{c:"6271",n:"同",q:1000}]},{rows:{"6271":[[20260610,3,0,20260703,100,null,0]]},plan:{"6271":[[20270224,3.5,0,202612]]}},20270301);A.deepStrictEqual(r.ahead.map(e=>[e.ex,e.amt,e.st]),[[20270610,3500,"plan"]]);
// 剛開始配息的 ETF：標明推估會偏低；配滿一年就不標
A.deepStrictEqual(D.plan({h:[{c:"00404A",q:1000}]},{rows:{"00404A":[[20261216,.3,0,20270111,20,null,0],[20260916,.36,0,20261013,20,null,0]]}},T).young,["00404A"]);A.deepStrictEqual(ev({h:[{c:"0056",q:1}]}).young,["0056"]);A.deepStrictEqual(ev({h:[{c:"0050",q:1}]}).young,[]);
// 純配股不會被當成現金，現金也不會被配股那筆配對掉
r=ev({h:[{c:"1111",q:1000}]});A.strictEqual(r.gotSum,1000);A.deepStrictEqual(r.ahead.map(e=>[e.ex,e.amt,e.stk]),[[20270701,1000,0],[20270810,0,50]]);
// 沒有資料的：說沒有，不猜
r=ev({h:[{c:"9999",n:"甲",q:1000}]});A.deepStrictEqual(r.noData,["9999"]);A.strictEqual(r.first,null);A.strictEqual(r.sum12,0);
r=ev({h:[]});A.strictEqual(r.any,false);A.strictEqual(r.first,null);D.plan({h:[{c:"2330",q:1}]},null,T);
// 加減碼：未來的立刻變，已經除息的不變
const old={h:[{c:"2330",n:"台積電",q:200},{c:"0050",n:"元大台灣50",q:4000}]};
let nw=D.lock(old,{h:[{c:"2330",n:"台積電",q:1000},{c:"0050",n:"元大台灣50",q:4000}]},V,T);
A.deepStrictEqual(nw.dv["2330|20261210"],[200,"a"]);A(!Object.keys(nw.dv).some(k=>k.startsWith("0050")));
r=ev(nw);A.strictEqual(r.wait[0].amt,1400);A.strictEqual(r.got.filter(e=>e.c==="2330").reduce((s,e)=>s+e.amt,0),4800);A.strictEqual(r.ahead.find(e=>e.c==="2330").amt,9000);A.strictEqual(r.locked,5);
// 全部賣掉：已除息等入帳的還在，未來的沒了，名稱也留著
nw=D.lock(old,{h:[]},V,T);r=ev(nw);A.strictEqual(r.wait[0].n,"台積電");A.strictEqual(r.wait[0].amt,1400);A.strictEqual(r.ahead.length,0);A.strictEqual(r.gotSum,4800+6400);
// 再買回來也不會重算舊的；沒有改股數就什麼都不記
A.strictEqual(ev(D.lock(nw,{...nw,h:[{c:"2330",n:"台積電",q:50}]},V,T)).wait[0].amt,1400);A.strictEqual(D.lock(old,JSON.parse(JSON.stringify(old)),V,T).dv,undefined);
// 除息日之後才買的，賣掉時不會被記成有領
nw=D.lock({h:[{c:"2330",q:200,bd:"2026-12-15"}]},{h:[]},V,T);A.strictEqual(nw.dv["2330|20261210"][0],0);A.strictEqual(ev(nw).wait.length,0);
// 自己改當時股數
A.strictEqual(ev({h:[{c:"2330",q:200}],dv:{"2330|20260317":[50,"u"]}}).gotSum,4800-900);
// 同一檔分兩筆、買進日不同：各自判斷再加總
A.strictEqual(ev({h:[{c:"2330",q:100,bd:"2026-01-02"},{c:"2330",q:300,bd:"2026-12-20"}]}).wait[0].amt,700);
A.strictEqual(ev({h:[{c:"2330",q:100,bd:"2026-01-02"},{c:"2330",q:300,bd:"2026-12-20"}]}).ahead[0].amt,3600);
// 除息日當天：昨天持有就算領到，移到「等入帳」；入帳日當天還在「等入帳」，隔天變成已領
r=ev({h:[{c:"2454",q:1000}]},20270105);A.strictEqual(r.wait[0].amt,24500);A(!r.ahead.some(e=>e.ex===20270105));
r=ev({h:[{c:"2454",q:1000}]},20270129);A.deepStrictEqual([r.wait.length,r.got.length,r.gotSum,r.waitYear],[1,0,0,24500]);
r=ev({h:[{c:"2454",q:1000}]},20270130);A.deepStrictEqual([r.wait.length,r.got.length,r.gotSum,r.waitYear],[0,1,24500,0]);
// 歷史：0050 分割前的 2.70 換算成 0.675；殖利率用當時股價，不受分割影響
let h=D.history("0050",V,null);near(h.years.find(y=>y.y===2025).cash,.675+.36);near(h.years.find(y=>y.y===2025).yld,2.7/198.05+.36/51.45);A.strictEqual(h.filled,4);A.strictEqual(h.mid,2);
// 近期檔案只到 2024/10：2024 不完整，不能當一年列出來
A.deepStrictEqual(D.history("2330",{from:20241001,rows:{"2330":[[20250318,4.5,0,1,970,1,0],[20241212,4,0,1,1045,1,0]]}},null).years.map(y=>y.y),[2025]);
// 殖利率變高是股價跌：發的一樣、股價腰斬
const Vy={rows:{"3333":[[20260701,2,0,20260801,20,null,0],[20250701,2,0,20250801,40,3,0]]}};
const w=D.whyYield(D.history("3333",Vy,null),2026);near(w.dCash,0);near(w.dPx,-.5);near(w.dYld,.05);
// 今年提早除息：已經發生的那次要抵掉去年那筆，不能同一季算兩次（除息當天、隔天、去年日期當天都要對）
const Q={rows:{"0056":[[20270119,1.8,0,20270205,50,null,0],[20261022,1.72,0,20261111,58.75,null,0],[20260721,1.35,0,20260810,49.95,2,0],[20260423,1,0,20260514,42.61,8,0],[20260122,.866,0,20260211,38.21,1,0]]}},qp={h:[{c:"0056",n:"高",q:1000}]};
[20270119,20270120,20270122,20270123].forEach(t=>{const x=D.plan(qp,Q,t);A.deepStrictEqual(x.ahead.map(e=>e.ex).filter(d=>d<20280101),[20270423,20270721,20271022],String(t));A.strictEqual(x.sum12,1800+1000+1350+1720,String(t))});
// 今年比去年晚、還沒公告：推估不能在去年那天一過就消失；60 天後才放棄。這段期間總額不變
const L={rows:{"4444":[[20260701,3,0,20260728,60,4,0],[20250703,2.8,0,20250730,55,4,0]]}},lp={h:[{c:"4444",n:"甲",q:1000}]};
let y1=D.plan(lp,L,20270630),y2=D.plan(lp,L,20270720),y3=D.plan(lp,L,20270905);
A.strictEqual(y1.sum12,3000);A.strictEqual(y1.ahead[0].ex,20270701);A.strictEqual(y2.sum12,3000);A.strictEqual(y2.ahead[0].late,true);A.strictEqual(y2.ahead[0].ex,20270727);A.strictEqual(y3.ahead.length,0);
y2=D.plan(lp,{rows:{"4444":[[20270812,3.2,0,20270910,null,null,0],...L.rows["4444"]]}},20270720);A.deepStrictEqual(y2.ahead.map(e=>[e.ex,e.st]),[[20270812,"ann"]]); // 公告一出來就取代
y2=D.plan(lp,{...L,plan:{"4444":[[20270310,0,0,202612]]},rows:{"4444":[[20260701,3,0,20260728,60,4,0,202512]]}},20270720);A.strictEqual(y2.ahead.length,0); // 決議不配發
// 第一筆照入帳先後，推估的也算；同一天的放一起；推估在前時，另外附上最近一筆已經確定的
const F={rows:{"0050":[[20260721,.6,0,20260810,99.2,1,0],[20260122,1,0,20260211,71.85,2,0]],"0056":Q.rows["0056"].slice(1),"2330":[[20270311,9,0,20270408,null,null,0],[20261210,7,0,20270107,2120,7,0]]}},fp={h:[{c:"0050",n:"五",q:3000},{c:"0056",n:"高",q:5000},{c:"2330",n:"台",q:200}]};
r=D.plan(fp,F,20261229);A.deepStrictEqual([r.first.c,r.first.payD,r.second.c,r.second.ex,r.second.st],["2330",20270107,"0056",20270122,"est"]);A.strictEqual(r.same.length,0);
r=D.plan(fp,F,20270108);A.deepStrictEqual([r.first.c,r.first.st,r.same.map(e=>e.c).join(),r.second.c,r.second.st],["0056","est","0050","2330","ann"]);
// 已經把分割後的新股數填進來：不是買賣，不能把舊股數鎖成錯的；真的加碼才鎖
const S={rows:{"5904":[[20260722,20,0,20260814,700,null,0]]},splits:{"5904":[[20260810,10]]}},so={h:[{c:"5904",n:"寶",q:100}]};
A.strictEqual(D.lock(so,{h:[{c:"5904",n:"寶",q:1000}]},S,T).dv,undefined);A.strictEqual(D.plan({h:[{c:"5904",n:"寶",q:1000}]},S,T).gotSum,2000);
A.deepStrictEqual(D.lock({h:[{c:"5904",n:"寶",q:1000}]},{h:[{c:"5904",n:"寶",q:1500}]},S,T).dv,{"5904|20260722":[100,"a"]});
// 特別股、REITs 不在資料範圍，要說「沒有收」，不能說成「沒有配息紀錄」
r=ev({h:[{c:"2881A",q:1000},{c:"01004T",q:1000},{c:"9999",q:1}]});A.deepStrictEqual([r.other,r.noData],[["2881A","01004T"],["9999"]]);
// 同一筆同時在交易所預告表和董事會決議裡（公司公告那晚沒抓到就會這樣）：只能算一次，缺的金額與發放日用公司說的補上
const tw=(row,q)=>({...V,rows:{...V.rows,"2330":(row?[row]:[]).concat(V.rows["2330"])},plan:{"2330":[q||[20261110,9,0,202609,20270311,20270408]]}});
const nine=(v,t)=>{const x=D.plan({h:[{c:"2330",n:"台",q:200}]},v,t);return[x.ahead.concat(x.wait).filter(e=>e.cash===9&&e.payD<20280101).map(e=>[e.ex,e.st,e.payD,e.amt]),x.sum12]};
const one=nine(tw(null),20270301);A.deepStrictEqual(one[0],[[20270311,"ann",20270408,1800]]);
[[20270311,9,0,null,null,null,0],[20270311,null,0,null,null,null,1],[20270311,9,0,20270408,null,null,0,202609]].forEach(r=>A.deepStrictEqual(nine(tw(r),20270301),one,JSON.stringify(r)));
A.deepStrictEqual(nine(tw([20270312,9,0,null,null,null,0]),20270301)[0],[[20270312,"ann",20270408,1800]]);                       // 日期不同時，以交易所為準
[20270311,20270312].forEach(t=>[null,[20270311,9,0,null,2300,null,0]].forEach(r=>A.deepStrictEqual(nine(tw(r),t)[0],[[20270311,"done",20270408,1800]],t+" "+r))); // 除息日當天與隔天：變成等入帳，不會消失
A.deepStrictEqual(nine(tw([20270311,9,0,20270408,null,null,0],[20261110,9,0,202609]),20270301),one);                               // 決議還沒有日期，預告表先列出
A.deepStrictEqual(D.plan({h:[{c:"2330",q:200}]},tw([20261220,7,0,null,null,null,0]),20261221).ahead[0].ex,20270311);               // 上一季的不能拿來抵這一季
A.strictEqual(D.history("2330",tw(null),null).years.some(y=>y.y===2027),false);                                                  // 還沒除息、交易所沒列的，不進歷年表
// 去年的股利拖到年底才發、今年的已經發了：不能再推估一次。同一年度本來就分兩次發的要留著
const lt=r=>D.plan({h:[{c:"5555",q:1000}]},{rows:{"5555":r}},T).ahead.map(e=>e.ex);
A.deepStrictEqual(lt([[20260901,3.2,0,20260923,182,null,0,202512],[20251203,1.3,0,20251226,59,1,0,202412]]),[20270901]);
A.deepStrictEqual(lt([[20260901,1,0,20260923,50,null,0,202512],[20260115,1,0,20260210,50,1,0,202412],[20250901,1,0,20250923,50,1,0,202412]]),[20270115,20270901]);
console.log("div ok");
