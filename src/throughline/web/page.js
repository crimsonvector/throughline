"use strict";
const D=JSON.parse(document.getElementById("data").textContent);
const LV=["confirmed","likely","possible","unproven"],N=D.days.length,LAST=N-1,TODAY=D.days[LAST],USUAL=N>14?14:N;
const $=s=>document.querySelector(s),fmt=n=>n.toLocaleString("en-US");
const el=(tag,cls,...kids)=>{const e=document.createElement(tag);if(cls)e.className=cls;e.append(...kids.filter(k=>k!==null&&k!==""));return e};
const svg=(tag,at,text)=>{const e=document.createElementNS("http://www.w3.org/2000/svg",tag);for(const k in at)e.setAttribute(k,at[k]);if(text!==undefined)e.textContent=text;return e};
const MON=["January","February","March","April","May","June","July","August","September","October","November","December"];
const long=d=>`${+d.slice(8,10)} ${MON[+d.slice(5,7)-1]} ${d.slice(0,4)}`,short=d=>`${+d.slice(8,10)} ${MON[+d.slice(5,7)-1].slice(0,3)}`;
const when=t=>`${short(t)}, ${t.slice(11,16)} UTC`,defang=d=>d.replaceAll(".","[.]"),plural=(n,w)=>`${fmt(n)} ${w}${n===1?"":"s"}`;
const dot=l=>el("i","d "+LV[l]),cap=s=>s[0].toUpperCase()+s.slice(1),share=(c,t)=>Math.round(c/t*100)+"%";
const grid=(t,heads,rows)=>t.replaceChildren(el("thead","",el("tr","",...heads.map(([h,c])=>el("th",c||"",h)))),el("tbody","",...rows));
/* a campaign's older names come before the first day shown, so their numbers are negative */
const dayOf=t=>t<0?new Date(Date.parse(D.days[0])+t*864e5).toISOString().slice(0,10):D.days[t];
/* days worth a label when the axis is px wide: the first, the last and some between, never too close */
function marks(px){const out=[0],step=px/N;
  for(let i=1;i<LAST;i++)if(["01","08","15","22"].includes(D.days[i].slice(8))&&(i-out.at(-1))*step>=64&&(LAST-i)*step>=64)out.push(i);
  return LAST?[...out,LAST]:out}

const names=D.names.map(a=>({d:a[0],b:D.brands[a[1]],t:a[2],l:a[3],w:a[4],reg:a[5]||"",r:a[6]>=0?D.registrars[a[6]]:"",sus:a[7]||0,li:a[8]||{},why:a[9]||[],c:a[10]||""}));
const groups=D.groups.map(g=>({id:g[0],kind:g[1],links:g[2],names:g[3].map(i=>names[i])}));
for(const g of groups){g.brands=[...new Set(g.names.map(n=>n.b))].sort();g.fresh=g.names.filter(n=>n.t===LAST).length;
  g.lv=LV.map((_,i)=>g.names.filter(n=>n.l===i).length)}
groups.sort((a,b)=>b.fresh-a.fresh||b.names.length-a.names.length||(a.id<b.id?-1:1));
const singles=names.filter(n=>n.l<3&&!n.c).sort((a,b)=>a.l-b.l||a.t-b.t||(a.d<b.d?-1:1));

const S={range:USUAL,brand:"",lv:new Set([0,1,2,3]),q:""},open=new Set(),all=new Set();
const inRange=n=>n.t>LAST-S.range;
const fits=n=>(!S.brand||n.b===S.brand)&&S.lv.has(n.l)&&(!S.q||n.d.includes(S.q));
const hit=n=>inRange(n)&&fits(n);
const narrowed=()=>S.brand||S.q||S.lv.size<4;

/* tooltip */
const tip=$("#tip");
function showTip(x,y,head,rows){
  tip.replaceChildren(el("b","",head),...rows.map(r=>el("div","",...r)));tip.classList.add("on");
  const w=tip.offsetWidth,h=tip.offsetHeight;
  tip.style.left=Math.max(8,Math.min(innerWidth-w-8,x-w/2))+"px";tip.style.top=(y-h-14<8?y+18:y-h-14)+"px"}
const hideTip=()=>tip.classList.remove("on");
const levelRows=c=>LV.map((l,i)=>c[i]?[dot(i),`${fmt(c[i])} ${l}`]:null).filter(Boolean);

/* one line through time */
const pie=c=>{const t=c.reduce((x,y)=>x+y);let at=0;const p=[];c.forEach((v,l)=>{if(v){p.push(`var(--${LV[l]}) ${at/t*360}deg ${(at+v)/t*360}deg`);at+=v}});return`conic-gradient(${p.join(",")})`};
const SIZE=n=>n>=50?20:n>=10?15:n>=3?11:8,pos=i=>i<0?0:(i+.5)/N*100;
function lane(ns,i){
  const byDay=new Map();for(const n of ns){const t=Math.max(n.t,-1),c=byDay.get(t)||[0,0,0,0];c[n.l]++;byDay.set(t,c)}
  const days=[...byDay.keys()].sort((a,b)=>a-b),a=days[0],b=days.at(-1),L=el("div","lane"),on=(d,f)=>d<0?`before ${f(D.days[0])}`:f(D.days[d]);
  L.style.setProperty("--i",i);L.setAttribute("role","img");
  L.setAttribute("aria-label",a===b?`All first seen on ${on(a,short)}`:`First seen on several days, from ${on(a,short)} to ${on(b,short)}`);
  const r=el("div","range");r.style.left=(N-S.range)/N*100+"%";L.append(r);
  if(b>a){const t=el("div","thread");t.style.left=pos(a)+"%";t.style.width=pos(b)-pos(a)+"%";L.append(t)}
  for(const d of days){const c=byDay.get(d),k=el("div",`dot${c[3]?" part":""}${d>LAST-S.range?"":" out"}`);k.style.background=pie(c);
    k.style.left=pos(d)+"%";k.style.setProperty("--s",SIZE(c.reduce((x,y)=>x+y))+"px");k.style.setProperty("--p",b>a?(d-a)/(b-a):0);L.append(k)}
  L.addEventListener("pointermove",e=>{const box=L.getBoundingClientRect(),at=(e.clientX-box.left)/box.width*N-.5;
    const d=days.reduce((x,y)=>Math.abs(y-at)<Math.abs(x-at)?y:x);
    if(Math.abs(d-at)>1.5)return hideTip();
    showTip(box.left+pos(d)/100*box.width,box.top+box.height/2-8,cap(on(d,long)),levelRows(byDay.get(d)))});
  L.addEventListener("pointerleave",hideTip);return L}

function axis(){
  const a=el("div","axis",el("span","","First seen")),d=el("div","days");
  for(const i of marks(innerWidth>860?544:innerWidth-36)){const s=el("span","",short(D.days[i])),end=i===0?0:i===LAST?100:null;
    s.style.left=(end??pos(i))+"%";if(end!==null)s.style.transform=`translate(${-end}%,-50%)`;d.append(s)}
  a.append(d,el("span","id",""));return a}

function table(ns){
  const body=el("tbody"),t=el("table","names",el("thead","",el("tr","",...["Name","Level","Registered (UTC)","Registrar","On lists","Status"].map(h=>el("th","",h)))),body);
  const add=list=>{for(const n of list){const b=el("button","link mono",defang(n.d));b.type="button";b.onclick=()=>detail(n);
    body.append(el("tr","",el("td","",b),el("td","",el("span","lvl",dot(n.l),LV[n.l])),el("td","",n.reg?n.reg.replace("T"," ").replace("Z",""):dayOf(n.t)),
      el("td","",n.r||"unknown"),el("td","",Object.keys(n.li).sort().join(", ")||"none"),el("td","",n.sus?"suspended":"")))}};
  add(ns.slice(0,40));const box=el("div","",el("div","scroll",t));
  if(ns.length>40){const m=el("button","more",`Show all ${fmt(ns.length)} names`);m.type="button";m.onclick=()=>{add(ns.slice(40));m.remove()};box.append(m)}
  return box}

function row(g,i){
  const some=g.brands.slice(0,5).join(", ")+(g.brands.length>5?` and ${g.brands.length-5} more`:"");
  const f=el("div","facts",el("span","",plural(g.names.length,"name")));
  if(g.fresh)f.append(el("span","new",`${g.fresh} new`));
  g.lv.forEach((c,l)=>c&&f.append(el("span","",dot(l),`${c} ${LV[l]}`)));
  if(narrowed())f.append(el("span","new",`${fmt(g.names.filter(hit).length)} match`));
  const d=el("details","row",el("summary","",el("div","who",el("strong","",some),f),lane(g.names,i),el("span","id",g.id)));
  d.id=g.id;d.open=open.has(g.id);
  const fill=()=>{if(d.querySelector(".body"))return;
    d.append(el("div","body",el("strong","","Why they are linked"),el("ul","",...g.links.map(x=>el("li","",`${cap(x[0])}: ${x[1]} (${plural(x[2],"name")})`))),table(g.names)))};
  if(d.open)fill();
  d.addEventListener("toggle",()=>{if(d.open){open.add(g.id);fill()}else open.delete(g.id)});return d}

function list(kind,title,first){
  const box=$(`#s-${kind}`),show=groups.filter(g=>g.kind===kind&&g.names.some(hit)),card=box.querySelector(".list");
  box.querySelector("h2").textContent=`${title} (${fmt(show.length)})`;
  const n=all.has(kind)?show.length:first;
  card.replaceChildren(...(show.length?[axis(),...show.slice(0,n).map(row)]:[el("div","none","Nothing matches these filters.")]));
  if(show.length>n){const m=el("button","more",`Show all ${fmt(show.length)}`);m.type="button";m.onclick=()=>{all.add(kind);draw()};card.append(m)}}

function single(){
  const show=singles.filter(hit),card=$("#s-single .list");$("#s-single h2").textContent=`Single names (${fmt(show.length)})`;
  if(!show.length)return card.replaceChildren(el("div","none","Nothing matches these filters."));
  const d=el("details","row",el("summary","",el("div","who",el("strong","","Show names")),lane(show,0),el("span","id","")));
  d.open=open.has("single");const fill=()=>{if(!d.querySelector(".body"))d.append(el("div","body",table(show)))};if(d.open)fill();
  d.addEventListener("toggle",()=>{if(d.open){open.add("single");fill()}else open.delete("single")});
  card.replaceChildren(axis(),d)}

/* new names each day: two panels on one date axis, because unproven names outnumber the rest */
let cols=[],cur=-1;
function perDay(){
  const box=$("#perday"),W=box.clientWidth,left=38,bw=(W-left)/N,H=372;if(!W)return;
  cols=D.days.map(()=>[0,0,0,0]);const tops=D.days.map(()=>({}));
  for(const n of names)if(n.w&&n.t>=0&&fits(n)){cols[n.t][n.l]++;if(n.l===3)tops[n.t][n.b]=(tops[n.t][n.b]||0)+1}
  const s=svg("svg",{viewBox:`0 0 ${W} ${H}`,height:H,"aria-hidden":"true"}),w=Math.min(24,Math.max(3,bw-Math.min(4,bw*.3)));box.replaceChildren(s);
  const panel=(title,levels,top,h,ticks)=>{
    const sum=cols.map(c=>levels.reduce((x,l)=>x+c[l],0)),max=Math.max(...sum,1),raw=max/ticks,mag=10**Math.floor(Math.log10(raw));
    const step=Math.max(1,[1,2,2.5,5,10].map(x=>x*mag).find(x=>x>=raw&&(x>=10||x%1===0))),ceil=Math.ceil(max/step)*step,y=v=>top+h-v/ceil*h;
    s.append(svg("text",{x:0,y:top-26},title));
    for(let v=0;v<=ceil;v+=step)s.append(svg("line",{x1:left,x2:W,y1:y(v),y2:y(v),stroke:v?"var(--hair)":"var(--line)"}),svg("text",{x:left-8,y:y(v)+4,"text-anchor":"end"},fmt(v)));
    cols.forEach((c,i)=>{const x=left+bw*(i+.5)-w/2,g=svg("g",{opacity:i>LAST-S.range?1:.38});let at=0;const last=levels.findLast(l=>c[l]);
      for(const l of levels){const v=c[l];if(!v)continue;const y1=y(at+v),y0=y(at)-(at?2:0),hh=Math.max(1.5,y0-y1),r=l===last?Math.min(2,hh,w/2):0;
        g.append(svg("path",{d:`M${x},${y1+hh}V${y1+r}Q${x},${y1} ${x+r},${y1}H${x+w-r}Q${x+w},${y1} ${x+w},${y1+r}V${y1+hh}Z`,fill:`var(--${LV[l]})`,...(l===3?{stroke:"var(--edge)"}:l===0?{stroke:"var(--rim)"}:{})}));at+=v}s.append(g)});
    return{sum,max,y}};
  const A=panel("Confirmed, likely and possible",[0,1,2],34,164,4),B=panel("Unproven: a brand name and nothing else",[3],250,94,3);
  const mark=(P,extra)=>{if(P.max<6)return;const i=P.sum.indexOf(P.max),right=i>N/2,x=left+bw*(i+.5),note=svg("text",{y:P.y(P.max)-7,class:"note"},`${fmt(P.max)} on ${short(D.days[i])}${extra(i)}`);
    s.append(note);const wide=note.getComputedTextLength();note.setAttribute("x",Math.max(left,Math.min(W-wide,right?x+w/2-wide:x-w/2)))};
  mark(A,()=>"");mark(B,i=>{const[b,c]=Object.entries(tops[i]).sort((x,y)=>y[1]-x[1])[0];return c/B.max>.4&&!S.brand?`, ${fmt(c)} of them using "${b}"`:""});
  for(const i of marks(W-left))s.append(svg("text",{x:left+bw*(i+.5),y:H-6,"text-anchor":i===0?"start":i===LAST?"end":"middle",dx:i===0?-bw/2:i===LAST?bw/2:0},short(D.days[i])));
  const line=svg("rect",{y:34,height:310,width:bw,x:0,fill:"var(--ink)",opacity:0});s.append(line);
  const all=cols.map(c=>c.reduce((x,y)=>x+y));
  const at=i=>{cur=Math.max(0,Math.min(LAST,i));line.setAttribute("x",left+bw*cur);line.setAttribute("opacity",.08);const r=box.getBoundingClientRect();
    showTip(r.left+left+bw*(cur+.5),r.top+A.y(A.sum[cur]),long(D.days[cur]),D.read[cur]===null?[["This day wasn't collected"]]:[[`${plural(all[cur],"name")} of ${fmt(D.read[cur])} registered`],...levelRows(cols[cur])])};
  const off=()=>{hideTip();line.setAttribute("opacity",0)};
  box.onpointermove=e=>{const r=box.getBoundingClientRect(),i=Math.floor((e.clientX-r.left-left)/bw);i>=0?at(i):off()};
  box.onpointerleave=off;box.onblur=off;
  box.onkeydown=e=>{const k={ArrowLeft:-1,ArrowRight:1}[e.key];if(k){e.preventDefault();at(cur<0?LAST:cur+k)}};
  $("#perdayt").replaceChildren(el("table","",el("thead","",el("tr","",el("th","","Day"),...["Confirmed","Likely","Possible","Unproven","All","Registered that day"].map(x=>el("th","n",x)))),
    el("tbody","",...D.days.map((d,i)=>el("tr","",el("td","",short(d)),...[...cols[i],all[i],D.read[i]].map(v=>el("td","n",v===null?"not collected":fmt(v))))))))}

function brandBars(){
  const m=new Map();for(const n of names)if(n.w&&hit(n)){const c=m.get(n.b)||[0,0,0,0];c[n.l]++;m.set(n.b,c)}
  const some=[0,1,2].some(l=>S.lv.has(l)),use=some?[0,1,2]:[3];
  const rows=[...m].map(([b,c])=>[b,c,use.reduce((x,l)=>x+c[l],0)]).filter(r=>r[2]).sort((a,b)=>b[2]-a[2]||(a[0]<b[0]?-1:1)),max=rows[0]?.[2]||1,out=[];
  $("#bt").textContent=`Most targeted brands, ${S.range===N?`all ${N}`:`last ${S.range}`} days`;
  if(rows.length)out.push(el("span"),el("span"),el("span","n soft small",some?"Names":""),el("span","n soft small","Unproven"));
  for(const[b,c,t]of rows.slice(0,12)){const k=el("button","",b);k.type="button";k.onclick=()=>{S.brand=S.brand===b?"":b;draw()};
    const bar=el("div","bar2");bar.style.width=Math.max(1.5,t/max*100)+"%";for(const l of use)if(c[l]){const i=el("i",LV[l]);i.style.flex=c[l];bar.append(i)}
    const hold=el("div","",bar);hold.addEventListener("pointermove",e=>showTip(e.clientX,bar.getBoundingClientRect().top,b,levelRows(c)));hold.addEventListener("pointerleave",hideTip);
    out.push(k,hold,el("span","n",some?fmt(t):""),el("span","n soft",fmt(c[3])))}
  $("#brands").replaceChildren(...(out.length?out:[el("span","soft","None")]))}

/* one name's history */
function detail(n){
  const step=(t,text,cls,extra)=>el("li",cls||"",el("b","",text),el("span","soft small",t),extra||"");
  const s=[];if(n.reg)s.push([n.reg,step(when(n.reg),"Registered"+(n.r?` at ${n.r}`:""))]);
  s.push([dayOf(n.t)+"T23:59",step(long(dayOf(n.t)),"First seen in the daily list of new registrations")]);
  for(const[k,t]of Object.entries(n.li)){const start=!(t>=D.second[k]),sure=D.sources.some(x=>x[0]===k&&x[1]);   // found on the list's first read
    s.push([t,step(start?`Checked ${when(t)}`:when(t),start?`Already on ${k} when tracking began`:`Found on ${k}`,sure?"confirmed":"")])}
  s.sort((a,b)=>a[0]<b[0]?-1:a[0]>b[0]?1:0);
  const why=n.why.length?el("ul","",...[...new Set(n.why)].map(w=>{const[a,b]=w.split(", with confirmed ");return el("li","small",b?`${a}, with confirmed ${defang(b)}`:a)})):"";
  s.push(["9",step("What the tracker says now",cap(LV[n.l])+(n.sus?", and the site is suspended":""),LV[n.l],why)]);
  const x=el("button","btn small","Close");x.type="button";x.onclick=()=>$("#dlg").close();
  const h=el("h2","",defang(n.d));h.id="dn";
  const g=n.c?el("p","small",`${groups.find(g=>g.id===n.c).kind==="campaign"?"Campaign":"Group"} ${n.c}, using "${n.b}"`):el("p","small",`Using "${n.b}"`);
  $("#dlgb").replaceChildren(x,h,g,el("ol","steps",...s.map(a=>a[1])));$("#dlg").showModal()}
$("#dlg").addEventListener("click",e=>{if(e.target===$("#dlg"))$("#dlg").close()});

/* downloads hold the real names, not the [.] form */
const picked=()=>names.filter(n=>n.w&&hit(n)).sort((a,b)=>a.l-b.l||b.t-a.t||(a.d<b.d?-1:1))
  .map(n=>({domain:n.d,level:LV[n.l],brand:n.b,campaign:n.c,first_seen:D.days[n.t],registered:n.reg,registrar:n.r,lists:Object.keys(n.li).sort().join("; ")}));
function save(name,type,text){const a=el("a");a.href=URL.createObjectURL(new Blob([text],{type}));a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5e3)}
const quote=v=>/[",\n]/.test(v)?`"${v.replaceAll('"','""')}"`:v;
$("#csv").onclick=()=>{const r=picked(),k=["domain","level","brand","campaign","first_seen","registered","registrar","lists"];save(`throughline-${TODAY}.csv`,"text/csv",[k.join(","),...r.map(o=>k.map(x=>quote(o[x])).join(","))].join("\n")+"\n")};
$("#json").onclick=()=>save(`throughline-${TODAY}.json`,"application/json",JSON.stringify(picked(),null,1));

/* filters */
const RANGES=N>45?[[7,"7"],[14,"14"],[30,"30"],[N,`${N} days`]]:[...[7,14].filter(v=>v<N).map(v=>[v,`${v} days`]),[N,`All ${plural(N,"day")}`]];
$("#range").append(...RANGES.map(([v,t])=>{const b=el("button","",t);b.type="button";b.onclick=()=>{S.range=v;draw()};b.dataset.v=v;b.title=`Last ${plural(v,"day")}`;return b}));
$("#levels").append(...LV.map((l,i)=>{const b=el("button","lv",dot(i),l);b.type="button";b.onclick=()=>{S.lv.has(i)?S.lv.delete(i):S.lv.add(i);if(!S.lv.size)LV.forEach((_,k)=>S.lv.add(k));draw()};return b}));
{const c=new Map();for(const n of names)if(n.w&&n.t>=0)c.set(n.b,(c.get(n.b)||0)+1);
 $("#brand").append(new Option("All brands",""),...[...c.keys()].sort().map(b=>new Option(`${b} (${c.get(b)})`,b)))}
$("#brand").onchange=e=>{S.brand=e.target.value;draw()};
let wait;$("#q").oninput=e=>{clearTimeout(wait);wait=setTimeout(()=>{S.q=e.target.value.trim().toLowerCase().replaceAll("[.]",".");draw()},140)};
$("#clear").onclick=()=>{S.brand=S.q="";S.lv=new Set([0,1,2,3]);S.range=USUAL;$("#q").value="";draw()};

function draw(){
  hideTip();
  for(const b of $("#range").children)b.setAttribute("aria-pressed",+b.dataset.v===S.range);
  [...$("#levels").children].forEach((b,i)=>b.setAttribute("aria-pressed",S.lv.has(i)));
  $("#brand").value=S.brand;$("#clear").hidden=!(narrowed()||S.range!==USUAL);
  $("#found").textContent="Download "+plural(names.filter(n=>n.w&&hit(n)).length,"name");
  list("campaign","Active campaigns",12);list("group","Groups nobody has explained",6);single();perDay();brandBars()}

/* masthead: each day's confirmed, likely and possible names, strung on one line */
function strung(){
  const box=$("#line"),st=getComputedStyle($(".mast .wrap")),W=box.clientWidth,w=Math.min(W,parseFloat(st.maxWidth))-2*parseFloat(st.paddingLeft),x0=(W-w)/2,H=Math.min(N,31),from=N-H,step=w/H,X=i=>x0+step*(i+.5),at=i=>D.days[from+i];
  const day=Array.from({length:H},()=>[0,0,0,0]);for(const n of names)if(n.w&&n.t>=from)day[n.t-from][n.l]++;
  const v=day.map(c=>c[0]+c[1]+c[2]),max=Math.max(...v,1),peak=Math.max(0,v.indexOf(max)),end=H-1,size=c=>2*Math.max(1.5,Math.sqrt(c/max)*Math.min(25,step*.72));
  box.setAttribute("role","img");box.setAttribute("aria-label",`Confirmed, likely and possible names each day. The most was ${v[peak]} on ${long(at(peak))}. ${long(TODAY)} had ${v[end]}.`);
  const say=(text,css)=>{const b=el("b","",text);Object.assign(b.style,css);return b};
  box.replaceChildren(el("div","thread"),...v.map((c,i)=>{const k=el("div","dot");k.style.left=X(i)+"px";k.style.background=pie([...day[i].slice(0,3),0]);k.style.setProperty("--s",size(c)+"px");k.style.setProperty("--p",i/H);return k}),
    say(`${v[0]} flagged names on ${short(at(0))}`,{left:x0+"px"}),say(`${v[end]} on ${short(TODAY)}`,{right:x0+"px"}));
  if(peak>4&&peak<end-4&&W>=620)box.append(say(`${max} on ${short(at(peak))}`,{left:X(peak)+"px",transform:"translateX(-50%)"}));
  box.onpointermove=e=>{const r=box.getBoundingClientRect(),i=Math.round((e.clientX-r.left-X(0))/step);if(i<0||i>end)return hideTip();
    showTip(r.left+X(i),box.firstChild.getBoundingClientRect().top-size(v[i])/2,long(at(i)),levelRows(day[i]))};
  box.onpointerleave=hideTip}

/* theme: dark unless the reader chose light */
const theme=$("#theme"),light=()=>document.documentElement.dataset.theme==="light",label=()=>theme.textContent=light()?"Dark mode":"Light mode";
theme.onclick=()=>{const to=light()?"dark":"light";document.documentElement.dataset.theme=to;try{localStorage.setItem("throughline-theme",to)}catch{}label()};label();

/* the parts that never change */
{const t=names.filter(n=>n.w&&n.t===LAST),c=LV.map((_,i)=>t.filter(n=>n.l===i).length),f=groups.filter(g=>g.kind==="campaign"&&g.fresh).length,b=v=>el("b","",fmt(v));
 const level=(l,text)=>el("td","",el("span","lvl",dot(LV.indexOf(l)),text||cap(l))),num=v=>el("td","n",v);
 $("#title").append(el("span","","Scam campaigns"),el("span","date",long(TODAY)));
 $("#lead").append(b(D.read[LAST]??0)," domains were registered. ",b(t.length)," mention a watched brand: ",b(c[0])," are on a curated scam list, ",b(c[1])," are likely scams and ",b(c[2])," are possible ones. ",b(f)," campaigns gained names.");
 $("#sizes").append(el("span","","New names in a day:"),...[[8,"1 or 2"],[11,"3 to 9"],[15,"10 to 49"],[20,"50 or more"]].map(([s,x])=>{const k=el("b");k.style.width=k.style.height=s+"px";return el("span","",k,x)}),el("span","","The colors show that day's levels."));
 const what={likely:"Scam naming style and a link to a confirmed name",possible:"One of the two",unproven:"A brand name and nothing else"};
 $("#ahead").append(...(D.ahead.length?[el("p","","The real test. Of the names judged at least a week ago, before a curated list had them:"),el("ul","",...D.ahead.map(([k,t,c])=>el("li","",`${cap(k)}: ${fmt(c)} of ${plural(t,"name")} listed since (${share(c,t)})`)))]
  :[el("p","soft","The real test, how many names get listed after we flag them, appears here once the tracker has run for a week.")]));
 grid($("#acc"),[["Level"],["Evidence"],["Older names","n"],["Now on a list","n"],["Share","n"],[""]],D.record.map(([k,t,c])=>{const i=el("i",k);i.style.width=c/t*100+"%";
  return el("tr","",level(k),el("td","",what[k]),num(fmt(t)),num(fmt(c)),num(share(c,t)),el("td","",el("div","meter",i)))}));
 {const u=D.undated,p=$("#undated");p.hidden=!u.length;
  p.append(el("b","","Blind spot. "),"Most names with these endings have no registration record: "+u.slice(0,12).map(([e,w,t])=>`.${e} (${fmt(w)} of ${fmt(t)})`).join(", ")+(u.length>12?` and ${plural(u.length-12,"more ending")}`:"")+". Without one, a name can't be linked to a campaign, so scams there are easier to miss.")}
 $("#stylecount").textContent=`Scam naming styles learned so far (${D.styles.length})`;
 grid($("#styles"),[["Style"],["Older names","n"],["Now on a list","n"],["Share","n"]],D.styles.map(([s,t,c])=>el("tr","",el("td","mono",s),num(fmt(t)),num(fmt(c)),num(share(c,t)))));
 const act={confirmed:"Block, or raise an alert",likely:"Raise an alert",possible:"Search for it, without an alert",unproven:"Nothing: these are never sent"};
 grid($("#act"),[["Level"],["What your tools should do"],["In the feed now","n"],["Drops off after","n"]],LV.map(l=>{const[n,d]=D.feed[l]||[];return el("tr","",level(l),el("td","",act[l]),num(n===undefined?"none":fmt(n)),num(d?`${d} days`:""))}));
 $("#missing").textContent="These words appear in scam names but not in the brand file: "+D.missing.map(([w,n])=>`${w} (${n})`).join(", ")+".";$("#s-missing").hidden=!D.missing.length;
 grid($("#sources"),[["List"],["Use"],["Our names on it","n"],["Last read"]],D.sources.map(([s,sure,n,state])=>el("tr","",el("td","",s),el("td","",sure?"confirms a name":"mentioned only"),num(fmt(n)),el("td","",state))));
 if(D.paused.length)$("#paused").append(el("p","","Registries left alone for now:"),el("ul","",...D.paused.map(([s,why,until])=>el("li","",`${s}: ${why}, asked again after ${until} UTC`))))}
$("#tab").onclick=e=>{const t=$("#perdayt"),on=t.hidden;t.hidden=!on;$("#perday").hidden=on;e.target.textContent=on?"Show as chart":"Show as table";e.target.setAttribute("aria-expanded",on);if(!on)perDay()};

const jump=()=>{const g=groups.find(g=>"#"+g.id===location.hash);if(!g)return;open.add(g.id);all.add(g.kind);if(!g.names.some(hit)){S.range=N}draw();document.getElementById(g.id)?.scrollIntoView()};
$("#s-campaign").classList.add("intro");strung();draw();setTimeout(()=>$("#s-campaign").classList.remove("intro"),1900);
let w0=innerWidth;addEventListener("resize",()=>{if(innerWidth!==w0){w0=innerWidth;strung();draw()}});
addEventListener("hashchange",jump);if(location.hash)jump();
