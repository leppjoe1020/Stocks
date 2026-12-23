const C=require("../core.js"),A=require("assert"),near=(a,b,e=1e-6)=>A(Math.abs(a-b)<e,`${a} != ${b}`);
let s=7;const rnd=()=>{s=(s*16807)%2147483647;return s/2147483647-.5};
const m=Array.from({length:60},()=>rnd()*.04),n=Array.from({length:60},()=>rnd()*.04);
const W={asOf:"2026-12-22",market:{r:m},stocks:{
 "0050":{price:90,chg:-2.9,date:"2026-12-22",r:m.slice()},
 "6770":{price:47.8,chg:-2.75,date:"2026-12-22",r:m.map(x=>2*x),state:6,risk:{lv:"高",w10:-35}},
 "1711":{price:31.5,chg:-1.1,date:"2026-12-22",r:n},
 "006208":{price:200,chg:-3,date:"2026-12-22",r:m.slice()}}};
const X={look:{"2330":{"0050":[60,"x"],"006208":[57,"x"]}},bench:{d:["2026-11-05","2026-12-01","2026-12-22"],p:[100,95,90]},events:[{type:"split",code:"006208",from:"2027-02-23",ratio:6}]};
const p={h:[{c:"0050",n:"A",t:"etf",q:1000,cost:100},{c:"6770",n:"B",t:"stock",q:1000,cost:50,bd:"2026-11-10",lo:48,hi:60,why:"漲價"}],cash:62200,cap:20,cashMin:40};
let a=C.analyse(p,W,X);
near(a.total,200000);near(a.rows[0].w,.45);near(a.rows[1].w,.239);near(a.cashW,.311);
near(a.rows[0].beta,1);near(a.rows[1].beta,2);near(a.pbeta,.45+.478);
near(a.stress[1].loss,-(90000*.2+47800*.4),1e-3);near(a.tsmc,.27);
near(a.rows.reduce((x,r)=>x+r.rc,0),1);near(a.rows[1].vs.bench,-.1);near(a.rows[1].vs.diff,47.8/50-1+.1);
near(a.pnl,-10000-2200);near(a.day,90000-90000/.971+47800-47800/.9725,1e-3);
A.deepStrictEqual(C.todo(p,a,W).map(x=>x.k).sort(),["cap","cash","lo","rc"]);
A.strictEqual(C.todo({h:[p.h[0]]},C.analyse({h:[p.h[0]]},W,X),W).length,0);
// 組合波動＝逐日加權報酬的波動（獨立重算）
const port=m.map(x=>x*.45+2*x*.239),mu=port.reduce((x,y)=>x+y)/60;near(a.vol,Math.sqrt(port.reduce((x,y)=>x+(y-mu)**2,0)/59*245));
// 試算
let w=C.whatIf(p,W,X,"0050",-45000);A.strictEqual(w.shares,-500);near(w.after.total,200000);near(w.after.rows[0].w,.225);
w=C.whatIf(p,W,X,"1711",31500);A.strictEqual(w.shares,1000);near(w.after.cash,30700);A(!w.short);
A(C.whatIf(p,W,X,"1711",99999999).short);A.strictEqual(C.whatIf(p,W,X,"6770",-9e9),null);A.strictEqual(C.whatIf(p,W,X,"9999",100),null);
w=C.whatIf(p,W,X,"6770",47800);near(w.p.h[1].cost,48.9);
// 分割：生效後未換算不可誤報暴跌，市值不變；換算後提示消失
const h={h:[{c:"006208",n:"富",t:"etf",q:5300,cost:180,lo:150}]},b=C.analyse(h,W,X);A.strictEqual(b.rows[0].split,null);
const W2=JSON.parse(JSON.stringify(W));W2.asOf="2027-02-23";W2.stocks["006208"].price=200/6;W2.stocks["006208"].date=W2.asOf;
const c=C.analyse(h,W2,X);near(c.total,b.total,1e-3);near(c.pnl,b.pnl,1e-3);A.strictEqual(C.todo(h,c,W2)[0].k,"split");A.strictEqual(C.todo(h,c,W2).length,1);
const w3=C.whatIf(h,W2,X,"006208",-100000);near(w3.after.total,b.total+w3.shares*w3.px,1);
const h2={h:[C.applySplit(h.h[0],X.events[0])]};A.strictEqual(h2.h[0].q,31800);near(h2.h[0].cost,30);const e=C.analyse(h2,W2,X);near(e.total,b.total,1e-3);A.strictEqual(C.todo(h2,e,W2).length,0);
// 邊界
const z=C.analyse({h:[]},W,X);A.strictEqual(z.total,0);A.strictEqual(z.vol,null);C.analyse(p,null,{});C.analyse({h:[{c:"X",q:1}]},W,X);
A.strictEqual(C.beta({r:[1,2]},W),null);A.strictEqual(C.benchPx(X.bench,"2026-01-01"),null);
// 全市場清單：只有 beta／個別波動的標的也能算；沒填現金視為新投入
const U=C.parseUni({asOf:"2026-12-22",rows:[["2412","中華電","T",130,-.5,.3,.8,-12.6,"低",900],["7777","新股","O",50,1,null,null,null,null,2]]}),XU={...X,uni:U};
const np={h:[{c:"0050",n:"A",t:"etf",q:1000,cost:100}]};
let y=C.whatIf(np,W,XU,"2412",90000);A.strictEqual(y.shares,692);near(y.after.total,90000+692*130);A(!y.short&&!y.known);near(y.after.rows[1].w,89960/179960);
const mv=m.reduce((x,v,_,a)=>x+(v-a.reduce((p,q)=>p+q)/60)**2,0)/59,w1=90000/179960,w2=89960/179960;
near(y.after.vol,Math.sqrt((w1*w1*mv+2*w1*w2*.3*mv+w2*w2*(.09*mv+.008**2))*245));near(y.after.rows.reduce((x,r)=>x+r.rc,0),1);A(y.after.vol<y.before.vol);
near(y.adv,89960/9e8);A.strictEqual(y.after.rows[1].h.n,"中華電");
y=C.whatIf(np,W,XU,"7777",5000);A.deepStrictEqual(y.after.noRisk,["新股"]);A.deepStrictEqual(y.after.noBeta,["新股"]);
near(C.analyse({h:[{c:"2412",q:1000,t:"stock"}]},W,XU).total,130000);
console.log("core ok");
