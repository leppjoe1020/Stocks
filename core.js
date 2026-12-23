/* 戰情室計算核心：純函式，不碰畫面、不連網。node test/core.test.js 可測。
   p = {h:[{c,n,t,q,cost,px,lo,hi,bd}], cash, cap, cashMin}；W = data.json */
(function(root){
"use strict";
const has=x=>x!=null&&x!==""&&isFinite(x);
const mean=a=>a.reduce((s,x)=>s+x,0)/a.length;
const cov=(a,b)=>{const n=Math.min(a.length,b.length);if(n<2)return 0;a=a.slice(-n);b=b.slice(-n);const x=mean(a),y=mean(b);return a.reduce((s,v,i)=>s+(v-x)*(b[i]-y),0)/(n-1)};
const MINR=40; // 至少 40 個交易日才估 beta／風險
// 個股資料：優先用戰情室每日資料（有逐日報酬），沒有才用全市場清單（只有 beta 與個別波動）
const info=(c,W,X)=>(W&&W.stocks&&W.stocks[c])||(X&&X.uni&&X.uni[c])||null;
// 全市場清單 universe.json → {代號: 資料}
function parseUni(u){
  const o={};((u&&u.rows)||[]).forEach(r=>{o[r[0]]={name:r[1],mkt:r[2],price:r[3],chg:r[4],beta:r[5],idio:r[6]==null?null:r[6]/100,risk:r[7]==null?null:{w10:r[7],lv:r[8]},avg:r[9]==null?null:r[9]*1e6,date:u.asOf,model:true}});
  return o;
}
const price=(h,W,X)=>{const d=info(h.c,W,X);return d&&has(d.price)?d.price:has(h.px)?+h.px:null};

// 報酬序列對齊大盤日期；缺日以 null 表示，任一缺值的日子不進計算
function aligned(list){
  const n=Math.min(...list.map(a=>a.length));if(!isFinite(n))return null;
  const L=list.map(a=>a.slice(-n)),keep=[];
  for(let i=0;i<n;i++)if(L.every(a=>has(a[i])))keep.push(i);
  return keep.length>=MINR?L.map(a=>keep.map(i=>a[i])):null;
}
function beta(d,W){
  if(d&&!d.r&&has(d.beta))return d.beta;
  const m=W&&W.market&&W.market.r;if(!d||!d.r||!m)return null;
  const x=aligned([d.r,m]);if(!x)return null;const v=cov(x[1],x[1]);return v?cov(x[0],x[1])/v:null;
}
// 壓力測試用的倍數：沒有資料當 1；負的當 0（近期逆勢不代表崩跌時會漲）
const bs=r=>r.beta==null?1:Math.max(0,r.beta);
function benchPx(B,date){ // 指定日（含）之前最近一個交易日的 0050 收盤
  if(!B||!B.d||!B.d.length||!date||date<B.d[0])return null;
  let lo=0,hi=B.d.length-1;while(lo<hi){const k=(lo+hi+1)>>1;if(B.d[k]<=date)lo=k;else hi=k-1}
  return B.p[lo];
}
// 分割：生效日之後、且這筆持股還沒換算過，才需要處理
function splitOf(h,W,E){
  const day=W&&W.asOf;
  return (E||[]).find(e=>e.type==="split"&&e.code===h.c&&day>=e.from&&h.sp!==e.from)||null;
}
function applySplit(h,e){
  const r=e.ratio,o={...h,q:Math.round(h.q*r),sp:e.from};
  for(const k of["cost","lo","hi","px"])if(has(h[k]))o[k]=Math.round(h[k]/r*1e4)/1e4;
  return o;
}

function analyse(p,W,X){
  X=X||{};
  const cash=has(p.cash)?+p.cash:0;
  const rows=(p.h||[]).map((h,i)=>{
    const d=info(h.c,W,X),sp=splitOf(h,W,X.events),k=sp?sp.ratio:1; // 分割未換算前，用換算後的市值計算，避免誤報暴跌
    const px=price(h,W,X),q=(+h.q||0)*(d&&has(d.price)?k:1),mv=px!=null?q*px:null;
    const cost=has(h.cost)&&+h.cost>0?+h.cost/(d&&has(d.price)?k:1):null;
    const pl=cost!=null&&px!=null?px/cost-1:null;
    const b=beta(d,W);
    let vs=null;
    if(pl!=null&&h.bd&&X.bench){const b0=benchPx(X.bench,h.bd),b1=benchPx(X.bench,W&&W.asOf);if(b0&&b1)vs={bench:b1/b0-1,diff:pl-(b1/b0-1)}}
    return{i,h,d,px,q,mv,cost,pl,pnl:pl!=null?q*(px-cost):null,back:pl!=null&&pl<0?cost/px-1:null,etf:h.t==="etf",beta:b,vs,split:sp,
      risk:d&&d.risk||null,state:d&&h.t!=="etf"&&has(d.state)?d.state:null,stale:!!(d&&(d.stale||(W&&W.asOf&&d.date&&d.date<W.asOf)))};
  });
  const inv=rows.reduce((s,r)=>s+(r.mv||0),0),total=inv+cash;
  rows.forEach(r=>{r.w=total&&r.mv!=null?r.mv/total:0});
  // 組合波動與風險貢獻（現金波動為 0）
  let vol=null,noRisk=[];
  // 有逐日報酬的彼此用實際共變異；只有 beta 的用「大盤連動＋個別波動」估計
  const mk=(W&&W.market&&W.market.r||[]).filter(has),mv2=mk.length>=MINR?cov(mk,mk):null;
  const full=rows.filter(r=>r.mv>0&&r.d&&r.d.r),al=full.length?aligned(full.map(r=>r.d.r)):null;
  const use=rows.filter(r=>r.mv>0&&r.d&&((r.d.r&&al)||(!r.d.r&&has(r.beta)&&has(r.d.idio)&&mv2)));
  noRisk=rows.filter(r=>r.mv>0&&!use.includes(r)).map(r=>r.h.n||r.h.c);
  if(use.length&&total){
    const C=(a,b)=>a.d.r&&b.d.r?cov(al[full.indexOf(a)],al[full.indexOf(b)]):(a.beta==null?1:a.beta)*(b.beta==null?1:b.beta)*mv2+(a===b?a.d.idio**2:0);
    const cp=use.map(a=>use.reduce((s,b)=>s+b.w*C(a,b),0)),v=use.reduce((s,a,i)=>s+a.w*cp[i],0);
    vol=Math.sqrt(Math.max(0,v)*245);
    if(v>0)use.forEach((r,i)=>{r.rc=r.w*cp[i]/v});
  }
  // 壓力測試：大盤跌 x，各檔依 beta 等比例跌（沒有 beta 的用 1），單檔最多跌 100%
  const noBeta=rows.filter(r=>r.mv>0&&r.beta==null).map(r=>r.h.n||r.h.c);
  const hit=x=>rows.reduce((s,r)=>s+(r.mv||0)*Math.max(-1,(bs(r))*x),0);
  const stress=[-.1,-.2,-.3].map(x=>({x,loss:hit(x),pct:total?hit(x)/total:0}));
  const pbeta=total?rows.reduce((s,r)=>s+r.w*(bs(r)),0):null;
  // 台積電穿透：直接持有＋ETF 間接持有
  let ts=0;const tsMiss=[],tw=(X.look&&X.look["2330"])||{};
  rows.forEach(r=>{if(!r.mv)return;if(r.h.c==="2330")ts+=r.mv;else if(r.etf){tw[r.h.c]?ts+=r.mv*tw[r.h.c][0]/100:tsMiss.push(r.h.n||r.h.c)}});
  const withCost=rows.filter(r=>r.pnl!=null),cst=withCost.reduce((s,r)=>s+r.q*r.cost,0),pnl=withCost.reduce((s,r)=>s+r.pnl,0);
  const day=rows.reduce((s,r)=>s+(r.mv&&r.d&&has(r.d.chg)&&!r.stale?r.mv-r.mv/(1+r.d.chg/100):0),0);
  return{rows,cash,inv,total,vol,pbeta,stress,noBeta,noRisk,tsmc:total?ts/total:0,tsMiss,cost:cst,pnl,pnlPct:cst?pnl/cst:null,noCost:rows.length-withCost.length,day,
    etfW:rows.reduce((s,r)=>s+(r.etf?r.w:0),0),cashW:total?cash/total:0};
}

// 今天要看的事：只回報「自己訂的規則」與資料問題，不產生買賣建議。lv: 2 要處理 / 1 留意
function todo(p,A,W){
  const o=[],pc=x=>(x*100).toFixed(1)+"%",nm=r=>r.h.n||r.h.c;
  A.rows.forEach(r=>{
    const h=r.h;
    if(r.split){o.push({lv:2,k:"split",i:r.i,t:`${nm(r)} 已分割（1 拆 ${r.split.ratio}）`,s:"股數與成本還是分割前的數字，請確認比例後換算。"});return}
    if(r.px==null){o.push({lv:2,k:"px",i:r.i,t:`${nm(r)} 查不到收盤價`,s:"請檢查代號，或在編輯裡手動輸入現價。"});return}
    if(r.stale)o.push({lv:1,k:"stale",i:r.i,t:`${nm(r)} 不是最新收盤價`,s:"今天先不要用這檔的數字做決定。"});
    if(has(h.lo)&&r.px<=+h.lo)o.push({lv:2,k:"lo",i:r.i,t:`${nm(r)} 收 ${r.px}，已到你設的檢視價 ${h.lo}`,s:h.why?`當初買進理由：「${h.why}」。這個理由還成立嗎？`:"回頭檢視當初的買進理由還成不成立。"});
    if(has(h.hi)&&r.px>=+h.hi)o.push({lv:2,k:"hi",i:r.i,t:`${nm(r)} 收 ${r.px}，已到你設的目標價 ${h.hi}`,s:"照原先的計畫處理，或寫下新的理由再調整目標。"});
    if(has(p.cap)&&!r.etf&&r.w*100>+p.cap)o.push({lv:2,k:"cap",i:r.i,t:`${nm(r)} 占 ${pc(r.w)}，超過單檔上限 ${p.cap}%`,s:`超出約 ${Math.round((r.w-p.cap/100)*A.total).toLocaleString("zh-TW")} 元。`,money:1});
  });
  if(has(p.cashMin)&&A.total&&A.cashW*100<+p.cashMin)o.push({lv:2,k:"cash",t:`現金占 ${pc(A.cashW)}，低於你設的 ${p.cashMin}%`,s:"新的買進先暫停，或重新評估現金下限。"});
  A.rows.filter(r=>!r.etf&&r.rc!=null&&r.rc>.3&&r.rc>r.w*1.5).forEach(r=>o.push({lv:1,k:"rc",i:r.i,t:`${nm(r)} 只占資產 ${pc(r.w)}，卻貢獻 ${pc(r.rc)} 的波動`,s:"整體起伏主要由它決定，加碼前先到「試算」看影響。"}));
  return o.sort((a,b)=>b.lv-a.lv);
}
// 試算：買進（amt>0）或賣出（amt<0）某檔，金額以現價換算股數，現金同步增減
function whatIf(p,W,X,code,amt,type){
  const d=info(code,W,X),q=JSON.parse(JSON.stringify(p));q.h=q.h||[];
  let h=q.h.find(x=>x.c===code);const px=d&&has(d.price)?d.price:h&&price(h,W,X);if(!px)return null;
  if(!h){if(amt<0)return null;h={c:code,n:d&&d.name||code,t:type||(/^00/.test(code)?"etf":"stock"),q:0,cost:null};q.h.push(h)}
  const k=(splitOf(h,W,(X||{}).events)||{ratio:1}).ratio,dq=Math.trunc(amt/px);
  const nq=(+h.q||0)*k+dq;if(nq<0)return null;
  if(dq>0&&has(h.cost))h.cost=((+h.cost)*(+h.q)+dq*px)/(nq/k);
  h.q=nq/k;
  const known=has(p.cash);if(known)q.cash=+p.cash-dq*px; // 沒填現金：買進視為另外拿錢投入，賣出視為把錢拿走
  return{shares:dq,px,before:analyse(p,W,X),after:analyse(q,W,X),short:known&&q.cash<0,known,adv:d&&d.avg?Math.abs(dq*px)/d.avg:null,p:q};
}
const api={analyse,todo,whatIf,beta,cov,benchPx,applySplit,splitOf,price,has,info,parseUni};
if(typeof module!=="undefined")module.exports=api;else root.Core=api;
})(typeof window!=="undefined"?window:globalThis);
