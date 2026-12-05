"""여러 페이지가 함께 쓰는 SVG 차트 코드(JS)만 담는다."""

CHART_JS = r"""const NS="http://www.w3.org/2000/svg",tip=document.getElementById("tip");
const el=(n,a={},p)=>{const e=document.createElementNS(NS,n);for(const k in a)e.setAttribute(k,a[k]);if(p)p.appendChild(e);return e};
const col=i=>`var(--s${i+1})`;
function legend(id,names){document.getElementById(id).innerHTML=names.map((n,i)=>`<span><i class="sw" style="background:${col(i)}"></i>${n}</span>`).join("")}
function showTip(ev,title,rows){tip.innerHTML=`<b>${title}</b>`+rows.map(r=>`<div><span><i class="sw" style="background:${r[2]}"></i>${r[0]}</span><span>${r[1]}</span></div>`).join("");
 tip.style.display="block";const w=tip.offsetWidth,h=tip.offsetHeight;let x=ev.clientX+14,y=ev.clientY+14;
 if(x+w>innerWidth-8)x=ev.clientX-w-14;if(y+h>innerHeight-8)y=ev.clientY-h-14;tip.style.left=Math.max(8,x)+"px";tip.style.top=Math.max(8,y)+"px"}
const hideTip=()=>tip.style.display="none";
function ticks(lo,hi,n){const span=hi-lo,step0=span/n,mag=10**Math.floor(Math.log10(step0)),f=step0/mag;
 const step=(f<1.5?1:f<3.5?2:f<7.5?5:10)*mag,out=[];for(let v=Math.ceil(lo/step)*step;v<=hi+1e-9;v+=step)out.push(+v.toFixed(6));return out}
function yearTicks(dates){const out=[];let prev="";dates.forEach((d,i)=>{const y=d.slice(0,4);if(y!==prev){if(prev)out.push([i,y]);prev=y}});return out}

// 기간이 400일 미만이면 월-일 눈금, 길면 연도 눈금. 최대 max개로 솎는다.
function xTicks(dates,max){const n=dates.length;if(!n)return[];
 const span=(new Date(dates[n-1].slice(0,10).padEnd(10,"-01"))-new Date(dates[0].slice(0,10).padEnd(10,"-01")))/864e5;
 let out=span>400?yearTicks(dates):dates.map((d,i)=>[i,d.slice(5)]);
 const step=Math.ceil(out.length/max);return out.filter((_,j)=>j%step===0)}
function lineChart(id,data,{sign=false,split=null}={}){
 const W=940,H=340,m={l:46,r:104,t:12,b:26},host=document.getElementById(id),n=data.dates.length;
 const svg=el("svg",{viewBox:`0 0 ${W} ${H}`,role:"img"},host);
 const all=data.series.flatMap(s=>s.values);let lo=Math.min(0,...all),hi=Math.max(0,...all);const pad=(hi-lo)*.06;lo-=lo<0?pad:0;hi+=hi>0?pad:0;
 const x=i=>m.l+(W-m.l-m.r)*i/(n-1),y=v=>m.t+(H-m.t-m.b)*(1-(v-lo)/(hi-lo));
 for(const t of ticks(lo,hi,5)){el("line",{x1:m.l,x2:W-m.r,y1:y(t),y2:y(t),stroke:t===0?"var(--axis)":"var(--grid)","stroke-width":1},svg);
  el("text",{x:m.l-8,y:y(t)+4,"text-anchor":"end"},svg).textContent=t}
 for(const [i,yr] of xTicks(data.dates,12))el("text",{x:x(i),y:H-6,"text-anchor":"middle"},svg).textContent=yr;
 if(split){const i=data.dates.findIndex(d=>d>=split);if(i>0){el("line",{x1:x(i),x2:x(i),y1:m.t,y2:H-m.b,stroke:"var(--axis)","stroke-dasharray":"3 3"},svg);
  el("text",{x:x(i)+6,y:m.t+10},svg).textContent="검증 기간 →"}}
 data.series.forEach((s,k)=>el("path",{d:s.values.map((v,i)=>(i?"L":"M")+x(i).toFixed(1)+" "+y(v).toFixed(1)).join(""),fill:"none",stroke:col(k),"stroke-width":2,"stroke-linejoin":"round"},svg));
 const ends=data.series.map((s,k)=>({k,name:s.name,v:s.values[n-1],py:y(s.values[n-1])})).sort((a,b)=>a.py-b.py);
 for(let i=1;i<ends.length;i++)if(ends[i].py-ends[i-1].py<14)ends[i].py=ends[i-1].py+14;
 for(const e of ends){el("circle",{cx:x(n-1),cy:y(e.v),r:4,fill:col(e.k),stroke:"var(--surface)","stroke-width":2},svg);
  el("text",{x:x(n-1)+10,y:e.py+4,class:"lab"},svg).textContent=e.name}
 const cross=el("line",{y1:m.t,y2:H-m.b,stroke:"var(--axis)","stroke-width":1,visibility:"hidden"},svg);
 const dots=data.series.map((s,k)=>el("circle",{r:4,fill:col(k),stroke:"var(--surface)","stroke-width":2,visibility:"hidden"},svg));
 const hit=el("rect",{x:m.l,y:m.t,width:W-m.l-m.r,height:H-m.t-m.b,fill:"transparent"},svg);
 const f=v=>(sign&&v>0?"+":"")+v.toFixed(1)+"%";
 const move=ev=>{const r=svg.getBoundingClientRect(),px=(ev.clientX-r.left)*W/r.width;let i=Math.round((px-m.l)/(W-m.l-m.r)*(n-1));i=Math.max(0,Math.min(n-1,i));
  cross.setAttribute("x1",x(i));cross.setAttribute("x2",x(i));cross.setAttribute("visibility","visible");
  dots.forEach((d,k)=>{d.setAttribute("cx",x(i));d.setAttribute("cy",y(data.series[k].values[i]));d.setAttribute("visibility","visible")});
  showTip(ev,data.dates[i],data.series.map((s,k)=>[s.name,f(s.values[i]),col(k)]).sort((a,b)=>parseFloat(b[1])-parseFloat(a[1])))};
 hit.addEventListener("pointermove",move);hit.addEventListener("pointerleave",()=>{hideTip();cross.setAttribute("visibility","hidden");dots.forEach(d=>d.setAttribute("visibility","hidden"))});
}

function areaChart(host,title,data){
 const card=document.createElement("div");card.className="card";card.innerHTML=`<h3>${title}</h3>`;host.appendChild(card);
 const W=320,H=200,m={l:30,r:8,t:8,b:22},n=data.dates.length,svg=el("svg",{viewBox:`0 0 ${W} ${H}`,role:"img"},card);
 const x=i=>m.l+(W-m.l-m.r)*i/(n-1),y=v=>m.t+(H-m.t-m.b)*(1-v/100);
 let base=new Array(n).fill(0);
 data.series.forEach((s,k)=>{const top=base.map((b,i)=>b+s.values[i]);
  const up=top.map((v,i)=>(i?"L":"M")+x(i).toFixed(1)+" "+y(v).toFixed(1)).join(""),dn=base.map((v,i)=>"L"+x(i).toFixed(1)+" "+y(v).toFixed(1)).reverse().join("");
  el("path",{d:up+dn+"Z",fill:col(k),stroke:"var(--surface)","stroke-width":1},svg);base=top});
 for(const t of [0,50,100]){el("text",{x:m.l-6,y:y(t)+4,"text-anchor":"end"},svg).textContent=t}
 xTicks(data.dates,4).forEach(([i,yr])=>el("text",{x:x(i),y:H-5,"text-anchor":"middle"},svg).textContent=yr);
 const cross=el("line",{y1:m.t,y2:H-m.b,stroke:"var(--ink)","stroke-width":1,visibility:"hidden"},svg);
 const hit=el("rect",{x:m.l,y:m.t,width:W-m.l-m.r,height:H-m.t-m.b,fill:"transparent"},svg);
 hit.addEventListener("pointermove",ev=>{const r=svg.getBoundingClientRect(),px=(ev.clientX-r.left)*W/r.width;let i=Math.round((px-m.l)/(W-m.l-m.r)*(n-1));i=Math.max(0,Math.min(n-1,i));
  cross.setAttribute("x1",x(i));cross.setAttribute("x2",x(i));cross.setAttribute("visibility","visible");
  showTip(ev,data.dates[i],data.series.map((s,k)=>[s.name,s.values[i].toFixed(1)+"%",col(k)]))});
 hit.addEventListener("pointerleave",()=>{hideTip();cross.setAttribute("visibility","hidden")});
}

function regimeStrip(id,R){
 const W=940,H=64,m={l:8,r:8,t:6,b:22},host=document.getElementById(id),n=R.dates.length,svg=el("svg",{viewBox:`0 0 ${W} ${H}`,role:"img"},host);
 const bw=(W-m.l-m.r)/n;
 R.values.forEach((v,i)=>{const r=el("rect",{x:m.l+bw*i,y:m.t,width:bw+.5,height:H-m.t-m.b,fill:col(R.names.indexOf(v))},svg);
  r.addEventListener("pointermove",ev=>showTip(ev,R.dates[i]+" 판단",[[v,"",col(R.names.indexOf(v))]]));r.addEventListener("pointerleave",hideTip)});
 for(const [i,yr] of yearTicks(R.dates))el("text",{x:m.l+bw*i,y:H-6,"text-anchor":"middle"},svg).textContent=yr;
}

"""
