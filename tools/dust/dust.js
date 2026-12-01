/* ===== анимация удаления сообщений: «пыль» как в Telegram (tools/dust/dust.js) =====
   Как это работает:
   1) строка сообщения «фотографируется» на canvas (фон/градиент, рамка, текст, картинки — без внешних библиотек);
   2) настоящий узел сразу прячется и плавно схлопывается по высоте (сообщения выше мягко съезжают вниз);
   3) поверх, на старом месте, из снимка рассыпаются частицы: слева направо, вверх-вправо, с затуханием (~1.1 с).
   DUST.remove(nodes)   — пыль + схлопывание; возвращает {collapsed:Promise, undo()}
   DUST.collapse(nodes) — только плавное схлопывание (комментарии и т.п.)
   Всё считается на одном буфере пикселей (Uint32Array) и рисуется одним putImageData за кадр — без дёрганий. */
const DUST=(()=>{
const T=1100,MAXP=9000,EASE='cubic-bezier(.3,.7,.2,1)';
const reduced=()=>{try{return window.matchMedia('(prefers-reduced-motion: reduce)').matches}catch(e){return false}};
const LE=new Uint8Array(new Uint32Array([1]).buffer)[0]===1;       // порядок байт: пиксели пишем как 0xAABBGGRR

/* ---------- цвета и геометрия ---------- */
function alphaOf(c){if(!c||c==='transparent')return 0;
  let m=/^rgba?\(([^)]*)\)$/.exec(c);if(m){const p=m[1].split(/[\s,\/]+/).filter(Boolean);if(p.length<4)return 1;const a=p[3];return a.slice(-1)==='%'?parseFloat(a)/100:parseFloat(a)}
  m=/\/\s*([\d.]+%?)\s*\)$/.exec(c);if(m)return m[1].slice(-1)==='%'?parseFloat(m[1])/100:parseFloat(m[1]);return 1}
function radii(cs,w,h){const f=v=>{v=(v||'0').split(' ')[0];const n=parseFloat(v)||0;return v.slice(-1)==='%'?n/100*w:n};
  const m=Math.min(w,h)/2;return [f(cs.borderTopLeftRadius),f(cs.borderTopRightRadius),f(cs.borderBottomRightRadius),f(cs.borderBottomLeftRadius)].map(r=>Math.max(0,Math.min(r,m)))}
function path(ctx,x,y,w,h,r){ctx.beginPath();ctx.moveTo(x+r[0],y);ctx.lineTo(x+w-r[1],y);ctx.arcTo(x+w,y,x+w,y+r[1],r[1]);ctx.lineTo(x+w,y+h-r[2]);ctx.arcTo(x+w,y+h,x+w-r[2],y+h,r[2]);
  ctx.lineTo(x+r[3],y+h);ctx.arcTo(x,y+h,x,y+h-r[3],r[3]);ctx.lineTo(x,y+r[0]);ctx.arcTo(x,y,x+r[0],y,r[0]);ctx.closePath()}
function splitTop(s){const o=[];let d=0,b='';for(const ch of s){if(ch==='(')d++;if(ch===')')d--;if(ch===','&&!d){o.push(b.trim());b=''}else b+=ch}if(b.trim())o.push(b.trim());return o}
function gradient(ctx,bi,x,y,w,h){const m=/^linear-gradient\((.*)\)$/.exec(bi.trim());if(!m)return null;
  const parts=splitTop(m[1]);let ang=180;
  if(/^to /.test(parts[0])){const d=parts.shift();ang=/top/.test(d)?(/right/.test(d)?45:/left/.test(d)?315:0):/bottom/.test(d)?(/right/.test(d)?135:/left/.test(d)?225:180):/right/.test(d)?90:270}
  else if(/^-?[\d.]+deg$/.test(parts[0]))ang=parseFloat(parts.shift());
  if(!parts.length)return null;
  const a=ang*Math.PI/180,vx=Math.sin(a),vy=-Math.cos(a),L=Math.abs(w*vx)+Math.abs(h*vy),cx=x+w/2,cy=y+h/2;
  const g=ctx.createLinearGradient(cx-vx*L/2,cy-vy*L/2,cx+vx*L/2,cy+vy*L/2);
  parts.forEach((p,i)=>{let pos=i/Math.max(1,parts.length-1);const q=/^(.*\S)\s+(-?[\d.]+)%$/.exec(p);let col=p;if(q){col=q[1];pos=parseFloat(q[2])/100}
    try{g.addColorStop(Math.max(0,Math.min(1,pos)),col)}catch(e){}});
  return g}

/* ---------- «снимок» DOM-узла на canvas ---------- */
function paint(ctx,el,ox,oy,alpha,budget){
  if(budget.n++>500)return;
  const cs=getComputedStyle(el);if(cs.display==='none'||cs.visibility==='hidden')return;
  const op=parseFloat(cs.opacity);const A=alpha*(isNaN(op)?1:op);if(A<=0.01)return;
  const r=el.getBoundingClientRect();const w=r.width,h=r.height,x=r.left-ox,y=r.top-oy;
  if(w<=0||h<=0)return;
  ctx.save();ctx.globalAlpha=A;
  const R=radii(cs,w,h);
  const bg=cs.backgroundColor,bi=cs.backgroundImage;
  if(bi&&bi!=='none'&&/^linear-gradient/.test(bi)){const g=gradient(ctx,bi,x,y,w,h);if(g){path(ctx,x,y,w,h,R);ctx.fillStyle=g;ctx.fill()}}
  else if(alphaOf(bg)>0.01){path(ctx,x,y,w,h,R);ctx.fillStyle=bg;ctx.fill()}
  const bw=parseFloat(cs.borderTopWidth)||0;
  if(bw>0&&cs.borderTopStyle!=='none'&&alphaOf(cs.borderTopColor)>0.01){path(ctx,x+bw/2,y+bw/2,w-bw,h-bw,R.map(v=>Math.max(0,v-bw/2)));ctx.lineWidth=bw;ctx.strokeStyle=cs.borderTopColor;ctx.stroke()}
  const clip=cs.overflowX!=='visible'||cs.overflowY!=='visible';
  if(clip){path(ctx,x,y,w,h,R);ctx.clip()}
  const tag=el.tagName;
  if(tag==='IMG'||tag==='VIDEO'||tag==='CANVAS'){
    const nw=tag==='IMG'?el.naturalWidth:tag==='VIDEO'?el.videoWidth:el.width,nh=tag==='IMG'?el.naturalHeight:tag==='VIDEO'?el.videoHeight:el.height;
    const ok=tag==='IMG'?el.complete&&nw:tag==='VIDEO'?el.readyState>=2&&nw:nw;
    if(ok&&nh){let dx=x,dy=y,dw=w,dh=h,sx=0,sy=0,sw=nw,sh=nh;const fit=cs.objectFit;
      if(fit==='cover'){const k=Math.max(w/nw,h/nh);sw=w/k;sh=h/k;sx=(nw-sw)/2;sy=(nh-sh)/2}
      else if(fit==='contain'||fit==='scale-down'){const k=Math.min(w/nw,h/nh);dw=nw*k;dh=nh*k;dx=x+(w-dw)/2;dy=y+(h-dh)/2}
      try{ctx.drawImage(el,sx,sy,sw,sh,dx,dy,dw,dh)}catch(e){}}}
  for(const c of el.childNodes){
    if(c.nodeType===1)paint(ctx,c,ox,oy,A,budget);
    else if(c.nodeType===3&&c.data.trim())text(ctx,c,cs,ox,oy,budget)}
  ctx.restore()}
function text(ctx,node,cs,ox,oy,budget){
  const s=node.data;if(s.length>1500)return;
  ctx.font=(cs.fontStyle||'normal')+' '+(cs.fontWeight||400)+' '+cs.fontSize+' '+cs.fontFamily;
  ctx.fillStyle=cs.color;ctx.textBaseline='middle';ctx.textAlign='left';
  const rg=document.createRange();let run='',rx=0,rt=0,rh=0,have=false;
  const flush=()=>{if(have&&run.trim())ctx.fillText(run,rx-ox,rt-oy+rh/2);run='';have=false};
  for(let i=0;i<s.length;){
    const ch=String.fromCodePoint(s.codePointAt(i)),n=ch.length;
    rg.setStart(node,i);rg.setEnd(node,i+n);const rs=rg.getClientRects();i+=n;
    if(!rs.length||(rs[0].width===0&&rs[0].height===0))continue;
    const q=rs[0];
    if(have&&Math.abs(q.top-rt)>q.height*.5)flush();
    if(!have){have=true;rx=q.left;rt=q.top;rh=q.height}
    run+=ch}
  flush();budget.n+=Math.ceil(s.length/40)}

/* ---------- схлопывание слота ---------- */
function collapse(nodes,ms){
  ms=ms||300;
  const anims=[];
  nodes.forEach(n=>{
    const par=n.parentElement,gap=par?(parseFloat(getComputedStyle(par).rowGap)||0):0;
    const h=n.getBoundingClientRect().height;
    n.style.overflow='hidden';n.style.pointerEvents='none';
    try{const a=n.animate([{height:h+'px'},{height:'0px',marginTop:(-gap)+'px',marginBottom:'0px',paddingTop:'0px',paddingBottom:'0px',borderWidth:'0px'}],{duration:ms,easing:EASE,fill:'forwards'});anims.push(a)}
    catch(e){n.style.height='0px';n.style.marginTop=(-gap)+'px'}});
  return {finished:anims.length?Promise.all(anims.map(a=>a.finished.catch(()=>{}))):new Promise(r=>setTimeout(r,ms)),
    undo(){anims.forEach(a=>{try{a.cancel()}catch(e){}});nodes.forEach(n=>{n.style.overflow='';n.style.pointerEvents='';n.style.height='';n.style.marginTop=''})}}}

/* ---------- пыль ---------- */
function dust(node){
  const r=node.getBoundingClientRect();
  if(r.width<4||r.height<4||r.bottom<0||r.top>innerHeight)return null;
  const dpr=Math.min(window.devicePixelRatio||1,3);
  const PL=24,PR=170,PT=150,PB=30;                                  // запас вокруг: куда летят частицы
  const cw=Math.ceil(r.width+PL+PR),ch=Math.ceil(r.height+PT+PB);
  const W=Math.round(cw*dpr),H=Math.round(ch*dpr);
  if(W*H>5e6)return null;
  const cv=document.createElement('canvas');cv.width=W;cv.height=H;
  const ctx=cv.getContext('2d',{willReadFrequently:true});if(!ctx)return null;
  ctx.scale(dpr,dpr);
  try{paint(ctx,node,r.left-PL,r.top-PT,1,{n:0})}catch(e){return null}
  const x0=Math.round(PL*dpr),y0=Math.round(PT*dpr),x1=Math.min(W,x0+Math.ceil(r.width*dpr)),y1=Math.min(H,y0+Math.ceil(r.height*dpr));
  const img=ctx.getImageData(0,0,W,H),base=new Uint32Array(img.data.buffer);
  const AM=LE?0xff000000:0xff,ASH=LE?24:0,MASK=LE?0x00ffffff:0xffffff00;
  let opaque=0;for(let y=y0;y<y1;y+=2)for(let x=x0;x<x1;x+=2)if((base[y*W+x]&AM)>>>0)opaque++;
  opaque*=4;if(opaque<20)return null;
  const s=Math.max(Math.round(dpr*1.2),Math.ceil(Math.sqrt(opaque/MAXP)));   // размер ячейки-частицы в px экрана
  /* частицы: по одной на непустую ячейку s×s */
  const px=[],py=[],pc=[];
  for(let gy=y0;gy<y1;gy+=s)for(let gx=x0;gx<x1;gx+=s){
    let c=0;const rx=gx+(Math.random()*s|0),ry=gy+(Math.random()*s|0);
    if(rx<x1&&ry<y1)c=base[ry*W+rx];
    if(!((c&AM)>>>0)){for(let yy=gy;yy<Math.min(gy+s,y1)&&!c;yy++)for(let xx=gx;xx<Math.min(gx+s,x1);xx++){const v=base[yy*W+xx];if((v&AM)>>>0){c=v;break}}}
    if((c&AM)>>>0){px.push(gx);py.push(gy);pc.push(c)}}
  const N=px.length;if(!N)return null;
  const Ls=new Float32Array(N),Lf=new Float32Array(N),DX=new Float32Array(N),DY=new Float32Array(N),PH=new Float32Array(N),AMP=new Float32Array(N);
  const bw=x1-x0;
  for(let i=0;i<N;i++){
    const u=(px[i]-x0)/bw,rnd=Math.random;
    Ls[i]=T*(0.26*u+0.10*rnd());                                    // волна слева направо + шум
    Lf[i]=T*(0.40+0.24*rnd());
    const a=-0.55+(rnd()-.5)*1.5,dist=dpr*(22+150*Math.pow(rnd(),1.6));
    DX[i]=Math.cos(a)*dist;DY[i]=Math.sin(a)*dist;                  // вверх-вправо
    PH[i]=rnd()*6.283;AMP[i]=dpr*(2+8*rnd())}
  const order=Array.from({length:N},(_,i)=>i).sort((a,b)=>Ls[a]-Ls[b]);
  const cur=new Uint32Array(base),out=new Uint32Array(W*H),oimg=new ImageData(new Uint8ClampedArray(out.buffer),W,H);
  /* холст-оверлей поверх страницы, на месте сообщения */
  cv.style.cssText='position:fixed;left:'+(r.left-PL)+'px;top:'+(r.top-PT)+'px;width:'+cw+'px;height:'+ch+'px;max-width:none;max-height:none;margin:0;padding:0;border:0;pointer-events:none;z-index:9999';
  document.body.appendChild(cv);
  let t0=0,next=0,raf=0,dead=false;
  const sz=Math.max(1,Math.round(s*.85));
  const erase=i=>{const gx=px[i],gy=py[i];for(let y=gy;y<Math.min(gy+s,H);y++){const o=y*W;cur.fill(0,o+gx,o+Math.min(gx+s,W))}};
  const stop=()=>{dead=true;cancelAnimationFrame(raf);cv.remove()};
  const c2=cv.getContext('2d');
  function frame(now){
    if(dead)return;
    if(!t0)t0=now;const t=now-t0;
    while(next<N&&Ls[order[next]]<=t){erase(order[next]);next++}
    out.set(cur);
    for(let k=0;k<next;k++){const i=order[k],q=(t-Ls[i])/Lf[i];if(q>=1)continue;
      const e=Math.pow(q,.9),al=q<.15?1:1-Math.pow((q-.15)/.85,1.5);
      const x=(px[i]+DX[i]*e+Math.sin(PH[i]+q*3.2)*AMP[i]*q)|0,y=(py[i]+DY[i]*e+Math.cos(PH[i]*1.3+q*2.6)*AMP[i]*q)|0;
      const c=pc[i],a=Math.round(((c&AM)>>>ASH)*al);if(a<=0)continue;
      const col=((c&MASK)|(a<<ASH))>>>0;
      for(let yy=y;yy<y+sz;yy++){if(yy<0||yy>=H)continue;const o=yy*W;for(let xx=x;xx<x+sz;xx++){if(xx>=0&&xx<W)out[o+xx]=col}}}
    c2.putImageData(oimg,0,0);
    if(t<T*1.02)raf=requestAnimationFrame(frame);else stop()}
  c2.putImageData(new ImageData(new Uint8ClampedArray(base.buffer.slice(0)),W,H),0,0);   // кадр 0 — точная копия сообщения, без скачка
  raf=requestAnimationFrame(frame);
  return {stop}}

function remove(nodes){
  nodes=nodes.filter(n=>n&&n.isConnected);
  const fx=[];
  if(!reduced()){
    /* сначала снимки (пока узлы ещё на месте), потом прячем и схлопываем */
    let budget=6;
    nodes.forEach(n=>{if(budget<=0)return;const d=dust(n);if(d){fx.push(d);budget--}});}
  nodes.forEach(n=>{n.style.visibility='hidden';n._dust=1});
  const col=collapse(nodes,reduced()?200:300);
  return {collapsed:col.finished,undo(){fx.forEach(d=>d.stop());col.undo();nodes.forEach(n=>{n.style.visibility='';n._dust=0})}}}

return{remove,collapse}})();
