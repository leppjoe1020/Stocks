// 從線上 index.html 原樣取出 wscore()/market()，套用到 git 歷史裡每一天的 data.json，輸出線上當時真正顯示的分數。
import {execSync} from "node:child_process"; import fs from "node:fs";
const repo=process.argv[2], out=process.argv[3];
const sh=c=>execSync(c,{cwd:repo,maxBuffer:1e9}).toString();
const html=sh("git show origin/main:index.html");
const grab=n=>{const i=html.indexOf("function "+n+"(");let d=0,j=html.indexOf("{",i);for(let k=j;;k++){if(html[k]==="{")d++;if(html[k]==="}"&&--d===0)return html.slice(i,k+1)}};
const cl=(n,a,b)=>Math.max(a,Math.min(b,n));
const wscore=new Function("cl","return "+grab("wscore"))(cl);
const rows=[];
for(const h of sh("git log --format=%h origin/main -- data.json").trim().split("\n")){
 const d=JSON.parse(sh(`git show ${h}:data.json`)); if(!d.stocks)continue;
 for(const [c,s] of Object.entries(d.stocks)) if(s.eps!==undefined) rows.push({h,asOf:d.asOf,gen:d.generated,c,score:wscore(s),...s,src:undefined});
}
fs.writeFileSync(out,JSON.stringify(rows)); console.log(rows.length,"rows",new Set(rows.map(r=>r.asOf)).size,"days");
