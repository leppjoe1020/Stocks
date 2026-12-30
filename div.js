/* 股利計算核心：純函式，不碰畫面、不連網。node test/div.test.js 可測。
   V = dividends.json；p = 一個人的 {h:[{c,n,q,bd,sp}], dv:{"代號|除息日":[股數,"a"自動|"u"自己填]}}；today = YYYYMMDD 整數。
   狀態 st：done 已除息／ann 已公告日期與金額／amt 日期已定、金額待公告／plan 董事會已決議金額、日期未公告／est 照過去一年推估 */
(function(root){
"use strict";
// 二代健保補充保費：單筆達 2 萬元，按全額扣 2.11%，單筆以 1,000 萬元計算為限（健保署，110/1/1 起的費率）
const NHI={rate:.0211,min:20000,max:1e7,par:10};
const SCOPE=/^([1-9]\d{3}|00\d{2,4}[A-Z]?)$/; // 資料涵蓋的範圍：普通股與 ETF（特別股、REITs 不在內）
const has=x=>x!=null&&x!==""&&isFinite(x);
const T=n=>Date.UTC(Math.floor(n/1e4),Math.floor(n/100)%100-1,n%100);
const N=t=>{const d=new Date(t);return d.getUTCFullYear()*1e4+(d.getUTCMonth()+1)*100+d.getUTCDate()};
const add=(n,k)=>N(T(n)+k*864e5),gap=(a,b)=>Math.round((T(b)-T(a))/864e5);
const year=n=>Math.floor(n/1e4),mon=n=>Math.floor(n/100);
const nextYear=n=>N(Date.UTC(year(n)+1,Math.floor(n/100)%100-1,n%100)); // 2/29 → 3/1
const parse=s=>s?+String(s).replace(/-/g,"")||null:null;

// 交易日：平日，扣掉休市日，加上補行交易的週六
function isTrading(n,V){const c=V&&V.cal||{},w=new Date(T(n)).getUTCDay();return w>0&&w<6?!(c.closed||[]).includes(n):(c.extra||[]).includes(n)}
function prevTrading(n,V){let d=add(n,-1);for(let i=0;i<30&&!isTrading(d,V);i++)d=add(d,-1);return d}
function countTrading(a,b,V){let k=0;for(let d=a;d<=b;d=add(d,1))if(isTrading(d,V))k++;return k}

// 分割：a 之後（不含）到 b（含）為止，1 股變成幾股
const splitK=(c,a,b,V)=>((V&&V.splits&&V.splits[c])||[]).reduce((k,s)=>a<s[0]&&s[0]<=b?k*s[1]:k,1);
/* 一檔的除息紀錄：交易所與公告的（V.rows），加上公司先宣布日期、交易所還沒列出的（V.plan 裡有日期的，via:"y"）。
   兩邊是同一筆時只留交易所那筆，缺的金額、發放日、期間用公司說的補上，不會變成兩筆。open＝還沒有日期的決議。 */
function book(c,V){
  const R=((V&&V.rows&&V.rows[c])||[]).map(r=>({c,ex:r[0],cash:r[1],ratio:r[2]||0,pay:r[3],before:r[4],fill:r[5],flag:r[6],per:r[7]||null})),open=[];
  ((V&&V.plan&&V.plan[c])||[]).forEach(q=>{
    let cash=q[1]||0,ratio=q[2]||0;
    if(!cash&&!ratio){open.push(q);return} // 決議不配發：future() 要靠它拿掉推估
    const amt=r=>q[1]>0?r.cash!=null&&Math.abs(r.cash-q[1])<.006:Math.abs(r.ratio-q[2])<1e-6;
    for(const r of R){
      if(!(cash||ratio))break;
      if(!(r.per===q[3]||(q[4]?Math.abs(gap(r.ex,q[4]))<=10:!r.per&&r.ex>q[0]&&amt(r))))continue;
      if(r.cash==null&&q[1]>0)r.cash=q[1];
      if(r.cash>0){cash=0;r.pay=r.pay||q[5]||null}
      if(r.ratio>0)ratio=0;
      r.per=r.per||q[3];
    }
    if(!(cash||ratio))return;
    if(q[4])R.push({c,ex:q[4],cash,ratio,pay:cash?q[5]||null:null,before:null,fill:null,flag:0,per:q[3],dec:q[0],via:"y"});
    else open.push([q[0],cash,ratio,q[3]]);
  });
  return{R:R.sort((a,b)=>b.ex-a.ex),open};
}
const rows=(c,V)=>book(c,V).R;

/* 一檔未來一年會發生的除息：已公告的照公告；還沒公告的，把過去一年實際發生的往後推一年。
   推估日期只用來排月份，畫面上寫「約 X 月」。 */
function future(c,V,today){
  const{R:all,open}=book(c,V),pays=r=>r.cash==null||r.cash>0||r.ratio>0,stk=r=>r.cash===0; // 現金歸現金、純配股歸配股
  const ann=all.filter(r=>r.ex>=today).sort((a,b)=>a.ex-b.ex).map(r=>({...r,st:r.cash==null?"amt":"ann"}));
  const done=all.filter(r=>r.ex<today&&pays(r)).sort((a,b)=>a.ex-b.ex),last=done.length?done[done.length-1].ex:0;
  // 一年配幾次：看最近一次往前 300 天。win＝日期差多少天內算「同一次」；late＝過了去年的日期還沒公告，再等幾天
  const n=done.filter(r=>r.ex>add(last,-300)).length,[win,late]=n>=9?[16,10]:n>=5?[30,15]:n>=3?[46,30]:n===2?[85,60]:[125,60];
  const past=last?done.filter(r=>r.ex>=add(today,-365-late)):[],real=done.concat(ann),used=new Set();let est=[];
  past.forEach(p=>{
    const k=splitK(c,p.ex,today,V),ex=nextYear(p.ex);
    let a=null,bd=win+1; // 已經發生的也拿來配對：今年提早除息的，不能再把去年那筆往後推一次
    real.forEach(x=>{if(used.has(x)||x.ex<=p.ex||stk(x)!==stk(p))return;const g=Math.abs(gap(x.ex,ex));if(g<bd){bd=g;a=x}});
    if(a){used.add(a);if(a.ex<today)return;
      if(a.cash==null){a.cash=p.cash/k;a.from=p.ex}
      if(a.pay==null&&p.pay)a.payEst=add(a.ex,gap(p.ex,p.pay));return}
    const over=ex<today,at=over?add(today,7):ex;
    est.push({c,ex:at,cash:p.cash/k,ratio:p.ratio,pay:null,payEst:p.pay?add(at,gap(p.ex,p.pay)):null,before:null,fill:null,flag:0,st:"est",late:over,from:p.ex,per:p.per?p.per+100:null});
  });
  // 這一期已經公告或發過了（日期和去年差太多，上面沒配到）：不再推估一次。去年同一期分兩次發的除外
  est=est.filter(e=>!(e.per&&real.some(r=>r.per===e.per&&stk(r)===stk(e))&&all.filter(r=>r.per===e.per-100&&stk(r)===stk(e)).length<2));
  // 董事會已決議、還沒正式公告除息日的：找「去年同一期」那筆推估來取代；決議不配發，就拿掉那一筆
  const drop=new Set();
  open.sort((a,b)=>a[3]-b[3]).forEach(q=>{
    const pays=q[1]>0||q[2]>0;let m=est.filter(e=>e.per===q[3]&&e.st==="est");
    if(pays&&!m.length)m=est.filter(e=>!e.per&&e.st==="est").slice(0,1); // 去年那筆沒寫所屬期間：當作同一系列，不要多算一筆
    if(!pays){m.forEach(e=>drop.add(e));return}
    m.slice(1).forEach(e=>drop.add(e)); // 去年同一期的現金與配股分兩天除權息，今年還不知道，先合成一筆
    const e=m[0]||{c,ex:null,pay:null,payEst:null,before:null,fill:null,flag:0,per:q[3]};if(!m[0])est.push(e);
    e.cash=q[1]||0;e.ratio=q[2]||0;e.dec=q[0];e.st="plan";
  });
  return ann.concat(est.filter(e=>!drop.has(e))).sort((a,b)=>(a.ex||99999999)-(b.ex||99999999));
}

const key=e=>e.c+"|"+e.ex;
/* 除息日當時持有幾股：自己填的／改股數時自動記下的優先；買進日在除息日當天或之後就是 0；其他用現在的股數換算回當時 */
function heldAt(p,h,e,V,today){
  const l=p.dv&&p.dv[key(e)];if(l)return{q:+l[0]||0,src:l[1]};
  if(!h)return{q:0,src:"none"};
  const bd=parse(h.bd);if(bd&&bd>=e.ex)return{q:0,src:"bd"};
  return{q:qNow(h,V,today)/splitK(e.c,e.ex,today,V),src:bd?"bd":"now"};
}
// 現在的股數。分割已經生效、但這筆還沒按「換算」的（h.pend＝生效日），先換算，才不會和分割後的每股金額配錯
function qNow(h,V,today){
  const q=+h.q||0,s=h.pend&&((V&&V.splits&&V.splits[h.c])||[]).find(s=>s[0]<=today&&Math.abs(gap(s[0],h.pend))<=10);
  return s?q*s[1]:q;
}
// events.json 裡已經生效、但官方分割表還沒出現的分割，先補進來
function withEvents(V,events,today){
  if(!V)return V;const sp={...(V.splits||{})};
  (events||[]).forEach(e=>{const d=parse(e.from);if(e.type!=="split"||!d||d>today)return;
    if(!(sp[e.code]||[]).some(s=>Math.abs(gap(s[0],d))<=10))sp[e.code]=(sp[e.code]||[]).concat([[d,e.ratio]]).sort((a,b)=>a[0]-b[0])});
  return{...V,splits:sp};
}
const nhi=amt=>amt>=NHI.min?Math.round(Math.min(amt,NHI.max)*NHI.rate):0;
function money(e,q){
  const cash=e.cash==null?null:Math.floor(e.cash*q+1e-6),stk=Math.floor(e.ratio*q+1e-6);
  return{q,amt:cash,stk,nhi:/^91\d\d$/.test(e.c)?0:nhi((cash||0)+stk*NHI.par)}; // 91xx 是存託憑證：海外所得，不扣補充保費（健保署實例說明）
}

/* 一個人的股利總表 */
function plan(p,V,today){
  const Y=year(today),out={first:null,same:[],second:null,wait:[],ahead:[],got:[],gotSum:0,lastSum:0,waitYear:0,sum12:0,ann12:0,est12:0,noDate:0,months:[],
    noData:[],other:[],young:[],noBd:[],locked:0,nhi12:0,any:(p.h||[]).length>0};
  const hs=(p.h||[]).filter(h=>h&&h.c&&+h.q>0),byC={};hs.forEach(h=>{byC[h.c]=byC[h.c]||h});
  const name=c=>byC[c]&&byC[c].n||(p.dn&&p.dn[c])||c;
  const codes=[...new Set([...Object.keys(byC),...Object.keys(p.dv||{}).map(k=>k.split("|")[0])])];
  const end=nextYear(today),paid=e=>e.pay||e.payEst||(e.ex?add(e.ex,25):null);
  codes.forEach(c=>{
    const h=byC[c],all=rows(c,V);
    if(h&&!all.length&&!(V&&V.plan&&V.plan[c]))(SCOPE.test(c)?out.noData:out.other).push(c);
    // 已經除息的：今年入帳，或還在等入帳。同一檔分兩筆持股時，各自看買進日再加總
    all.filter(e=>e.ex<=today&&(year(paid(e))>=Y-1||paid(e)>=today)&&(e.cash>0||e.ratio>0)).forEach(e=>{
      const parts=hs.filter(x=>x.c===c),lk=p.dv&&p.dv[key(e)];
      const held=lk?heldAt(p,h,e,V,today):parts.reduce((s,x)=>{const y=heldAt(p,x,e,V,today);return{q:s.q+y.q,src:s.src==="now"||y.src==="now"?"now":y.src}},{q:0,src:"bd"});
      const m=money(e,held.q),x={...e,...m,n:name(c),st:"done",src:held.src,payD:paid(e),noPay:!e.pay};
      if(held.src==="now"&&out.noBd.indexOf(c)<0&&m.q>0&&year(x.payD)<=Y)out.noBd.push(c);
      if(year(x.payD)<Y&&x.payD<today){out.lastSum+=m.amt||0;return}
      if(held.src==="a")out.locked++;
      if(x.payD>=today){if(m.q>0)out.wait.push(x)}
      if(year(x.payD)===Y){if(x.payD<today){out.got.push(x);out.gotSum+=m.amt||0}else out.waitYear+=m.amt||0}
    });
    if(!h)return;
    if(all.length&&!all[all.length-1].via&&all[all.length-1].ex>add(today,-365))out.young.push(c); // 第一次配息到現在不到一年，往後推一年會少算
    const q=hs.filter(x=>x.c===c).reduce((s,x)=>s+qNow(x,V,today),0);
    future(c,V,today).filter(e=>e.ex!==today).forEach(e=>{
      const k=e.ex&&e.st!=="est"&&e.st!=="plan"?splitK(c,today,e.ex,V):1;
      out.ahead.push({...e,...money(e,q*k),n:name(c),payD:paid(e),noPay:!e.pay});
    });
  });
  const by=(a,b)=>(a.payD||99999999)-(b.payD||99999999)||a.c.localeCompare(b.c);
  out.wait.sort(by);out.got.sort((a,b)=>b.payD-a.payD);
  out.ahead.sort((a,b)=>(a.ex||99999999)-(b.ex||99999999)||a.c.localeCompare(b.c));
  // 未來 12 個月：看入帳日，從今天起算一年
  const M={};
  out.wait.concat(out.ahead).forEach(e=>{
    if(!e.payD){if(e.amt>0){out.noDate+=e.amt;out.sum12+=e.amt;out.ann12+=e.amt;out.nhi12+=e.nhi}return}
    if(e.payD<today||e.payD>=end)return;
    const sure=e.st==="done"||e.st==="ann"||e.st==="plan",m=mon(e.payD);
    M[m]=M[m]||{m,sure:0,est:0,list:[]};M[m][sure?"sure":"est"]+=e.amt||0;M[m].list.push(e);
    out.sum12+=e.amt||0;out[sure?"ann12":"est12"]+=e.amt||0;out.nhi12+=e.nhi;
  });
  for(let i=0,y=Y,m=Math.floor(today/100)%100;i<13;i++){const k=y*100+m;out.months.push(M[k]||{m:k,sure:0,est:0,list:[]});if(++m>12){m=1;y++}}
  if(out.months.length===13){if(!out.months[0].list.length)out.months.shift();else if(!out.months[12].list.length)out.months.pop()}
  // 第一眼那一筆：不管已公告或推估，照入帳先後；同一天的放一起。推估的會標明，並另外附上最近一筆已經確定的
  const dated=out.wait.concat(out.ahead).filter(e=>e.payD&&(e.amt>0||e.stk>0)).sort((a,b)=>a.payD-b.payD||b.amt-a.amt),sure=e=>e.st==="done"||e.st==="ann"||e.st==="amt";
  const f=out.first=dated[0]||out.ahead[0]||null;out.same=dated.filter(e=>e!==f&&e.payD===f.payD);
  const rest=dated.filter(e=>e!==f&&!out.same.includes(e)),byEx=rest.filter(e=>e.st!=="done").sort((a,b)=>a.ex-b.ex);
  out.second=(f&&!sure(f)&&rest.find(sure))||byEx[0]||rest[0]||null;
  return out;
}

/* 改股數或刪掉持股之前，把已經除息的那幾筆記成當時的股數：之後賣掉或加碼，都不會改到已經領的 */
function lock(old,next,V,today){
  const dv={...(next.dv||old.dv||{})},dn={...(next.dn||old.dn||{})},sum=(p,c)=>(p.h||[]).filter(h=>h.c===c).reduce((s,h)=>s+(+h.q||0),0);
  let n=0;
  [...new Set((old.h||[]).filter(h=>h.c).map(h=>h.c))].forEach(c=>{
    const was=sum(old,c),now=sum(next,c);if(was===now)return;
    // 剛好是分割或面額變更的倍數：只是把新股數填進來，不是買賣
    if(was>0&&((V&&V.splits&&V.splits[c])||[]).some(x=>x[0]<=today&&x[0]>=add(today,-400)&&Math.abs(now/was/x[1]-1)<.02))return;
    rows(c,V).filter(e=>e.ex<=today&&e.ex>=add(today,-400)&&(e.cash>0||e.ratio>0)&&!dv[key(e)]).forEach(e=>{
      const q=(old.h||[]).filter(h=>h.c===c).reduce((s,h)=>s+heldAt(old,h,e,V,today).q,0);
      dv[key(e)]=[Math.round(q*1e4)/1e4,"a"];dn[c]=(old.h.find(h=>h.c===c)||{}).n||c;n++;
    });
  });
  return n?{...next,dv,dn}:next;
}

/* 一檔的逐年統計。殖利率＝每次現金股利 ÷ 那次除息前一天收盤，再加總；不用現在的股價倒推 */
function history(c,V,H){
  const all=rows(c,V).concat(rows(c,H)).filter(e=>!e.via&&(e.cash>0||e.ratio>0)),Y={};
  const last=V&&V.asOf||99999999;
  all.forEach(e=>{
    const y=Y[year(e.ex)]=Y[year(e.ex)]||{y:year(e.ex),cash:0,ratio:0,yld:0,n:0,part:false,list:[]},k=splitK(c,e.ex,99999999,V);
    y.cash+=(e.cash||0)/k;y.ratio+=e.ratio;y.n++;y.list.push({...e,adj:(e.cash||0)/k,k});
    if(e.cash>0){if(e.before)y.yld+=e.cash/e.before;else y.part=true}
  });
  // 只有近期檔案時，最早那一年不完整，不列（不然會把半年當一年）
  const L=Object.values(Y).filter(y=>H||!(V&&V.from)||y.y*1e4+101>=V.from).sort((a,b)=>b.y-a.y);L.forEach(y=>y.list.sort((a,b)=>b.ex-a.ex));
  const done=all.filter(e=>e.before&&e.ex<=last&&e.fill!==-1),fl=done.filter(e=>e.fill).map(e=>e.fill).sort((a,b)=>a-b);
  return{years:L,times:done.length,filled:fl.length,mid:fl.length?fl[(fl.length-1)>>1]:null};
}
/* 殖利率為什麼變高或變低：拆成「發的錢」和「股價」兩個原因，只比兩個完整年度 */
function whyYield(H,thisYear){
  const L=H.years.filter(y=>y.cash>0&&!y.part);
  if(L[0]&&L[0].y===thisYear&&(!L[1]||L[0].n<L[1].n))L.shift(); // 今年還沒配完，和去年比不公平
  const a=L[0],b=L[1];if(!a||!b||a.y!==b.y+1)return null;
  const px=y=>y.cash/y.yld;
  return{a,b,dYld:a.yld-b.yld,dCash:a.cash/b.cash-1,dPx:px(a)/px(b)-1};
}
const api={NHI,rows,withEvents,qNow,SCOPE,future,plan,lock,history,whyYield,heldAt,money,nhi,splitK,isTrading,prevTrading,countTrading,add,gap,year,mon,key,parse};
if(typeof module!=="undefined")module.exports=api;else root.Div=api;
})(typeof window!=="undefined"?window:globalThis);
