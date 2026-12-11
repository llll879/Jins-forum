/* ===== Бегущая строка вместо «…» =====
   Как работает:
   1) В CSS у однострочных надписей раньше стояло text-overflow:ellipsis. Теперь там `text-overflow:clip;--mq:1`:
      маркер --mq:1 говорит движку «если текст не влезает — пусти бегущую строку».
   2) Движок читает таблицы стилей, собирает селекторы с --mq:1 и следит за такими элементами
      (MutationObserver + ResizeObserver + IntersectionObserver — анимация идёт только у тех, что видны на экране).
   3) Если текст шире окна, у элемента запускается анимация text-indent (Web Animations API):
      пауза в начале строки → текст целиком уезжает влево (без точек) → выезжает справа → доезжает до места → пауза → заново.
   Свой маркер для нового места: `.my-class{white-space:nowrap;overflow:hidden;text-overflow:clip;--mq:1}`
   или MQ.watch(element) из кода. MQ.refresh() — пересчитать всё сейчас. */
const MQ=(()=>{
  const PAUSE=2200,   // сколько текст стоит в начале, мс
        SPEED=46,     // скорость ухода влево, px/с
        ENTER=95,     // скорость выезда справа, px/с
        GAP=20;       // запас, чтобы последняя буква точно ушла за край
  const tracked=new Map();   // элемент -> {vis,a,sw,cw}
  const todo=new Set(),dirty=new Set();
  let sel='',io=null,ro=null,mo=null,tm=0,full=false,sheets=-1;

  /* --- селекторы с --mq:1 из таблиц стилей --- */
  function rulesOf(list,out){
    for(const r of list){
      try{
        if(r.cssRules&&!r.selectorText){rulesOf(r.cssRules,out);continue}
        if(r.selectorText&&r.style&&r.style.getPropertyValue('--mq').trim()==='1')
          r.selectorText.split(',').forEach(s=>{s=s.trim();if(s&&!/::?(before|after|first-line|first-letter|placeholder|selection)/.test(s))out.add(s)})
      }catch(e){}}}
  function collect(){
    if(sheets===document.styleSheets.length&&sel)return;
    sheets=document.styleSheets.length;
    const out=new Set();
    for(const sh of document.styleSheets){let rs;try{rs=sh.cssRules}catch(e){continue}if(rs)rulesOf(rs,out)}
    const ok=[];
    out.forEach(s=>{try{document.createDocumentFragment().querySelector(s);ok.push(s)}catch(e){}});
    sel=ok.join(',')}

  /* --- ширина текста внутри элемента (не зависит от текущего сдвига анимации) --- */
  const rng=document.createRange();
  function textWidth(el){rng.selectNodeContents(el);return rng.getBoundingClientRect().width}

  function stop(el){
    const t=tracked.get(el);
    if(t&&t.a){try{t.a.cancel()}catch(e){}t.a=null;t.sw=t.cw=0}
    el.classList.remove('mq-on','mq-fade')}
  function start(el,t,sw,cw){
    if(t.a&&t.sw===sw&&t.cw===cw)return;
    if(t.a){try{t.a.cancel()}catch(e){}}
    t.sw=sw;t.cw=cw;
    const away=sw+GAP,tAway=away/SPEED*1000,tBack=Math.max(900,cw/ENTER*1000),total=PAUSE+tAway+tBack+PAUSE*.5;
    const o1=PAUSE/total,o2=(PAUSE+tAway)/total,o3=(PAUSE+tAway+tBack)/total;
    el.classList.add('mq-on');
    try{
      t.a=el.animate([
        {textIndent:'0px',offset:0},
        {textIndent:'0px',offset:o1,easing:'cubic-bezier(.5,0,.6,1)'},     // плавно трогаемся
        {textIndent:-away+'px',offset:o2},                                  // текст полностью ушёл влево
        {textIndent:cw+'px',offset:o2+1e-4},                                // мгновенно «за правый край»
        {textIndent:cw+'px',offset:o2+2e-4,easing:'cubic-bezier(.15,.7,.3,1)'},
        {textIndent:'0px',offset:o3},                                       // выехал и встал на место
        {textIndent:'0px',offset:1}
      ],{duration:total,iterations:Infinity,delay:Math.round(Math.random()*500)})
    }catch(e){t.a=null}}

  /* --- нужна ли строка именно сейчас --- */
  function check(el){
    const t=tracked.get(el);if(!t)return;
    if(!el.isConnected||!t.vis){stop(el);return}
    const cs=getComputedStyle(el);
    if(!/^(block|inline-block|flow-root|list-item)$/.test(cs.display)||!/^(nowrap|pre)$/.test(cs.whiteSpace)||cs.overflowX==='visible'){stop(el);return}
    const cw=el.clientWidth;if(cw<8){stop(el);return}
    const inner=cw-parseFloat(cs.paddingLeft)-parseFloat(cs.paddingRight),sw=Math.ceil(textWidth(el));
    if(sw>inner+1){
      el.classList.toggle('mq-fade',cs.backgroundColor==='rgba(0, 0, 0, 0)'&&cs.backgroundImage==='none'&&parseFloat(cs.borderTopWidth)===0&&cs.boxShadow==='none');
      start(el,t,sw,inner)
    }else stop(el)}

  /* --- слежение --- */
  function watch(el){
    if(tracked.has(el))return;
    tracked.set(el,{vis:false,a:null,sw:0,cw:0});io.observe(el);ro.observe(el)}
  function scan(root){
    collect();if(!sel)return;
    if(root&&root.nodeType===1){try{if(root.matches(sel))watch(root)}catch(e){}root.querySelectorAll(sel).forEach(watch)}
    else document.querySelectorAll(sel).forEach(watch)}
  function forget(){tracked.forEach((t,el)=>{if(!el.isConnected){stop(el);tracked.delete(el);todo.delete(el);try{io.unobserve(el);ro.unobserve(el)}catch(e){}}})}
  function stale(node){   // что-то внутри (или сам) следимого элемента изменилось — пересчитать
    for(let q=node&&node.nodeType===3?node.parentElement:node;q&&q!==document.documentElement;q=q.parentElement)
      if(tracked.has(q)){const t=tracked.get(q);if(t.a){try{t.a.cancel()}catch(e){}t.a=null;t.sw=t.cw=0}todo.add(q);return}}

  function flush(){
    tm=0;
    if(full){full=false;dirty.clear();scan();forget();tracked.forEach((t,el)=>{if(t.vis)todo.add(el)})}
    else if(dirty.size){dirty.forEach(n=>{if(n.isConnected)scan(n)});dirty.clear()}
    const list=[...todo];todo.clear();
    list.forEach(check)}
  function later(ms){if(!tm)tm=setTimeout(flush,ms==null?120:ms)}

  function init(){
    if(io)return;
    io=new IntersectionObserver(es=>{es.forEach(e=>{const t=tracked.get(e.target);if(!t)return;t.vis=e.isIntersecting;todo.add(e.target)});later(0)},{rootMargin:'60px'});
    ro=new ResizeObserver(es=>{es.forEach(e=>{const t=tracked.get(e.target);if(!t)return;if(t.a&&t.cw&&Math.abs(e.target.clientWidth-(t.cw))<1&&!full)return;todo.add(e.target)});later(60)});
    mo=new MutationObserver(ms=>{
      for(const m of ms){
        if(m.type==='characterData'){stale(m.target);continue}
        m.removedNodes.forEach(()=>stale(m.target));
        m.addedNodes.forEach(n=>{if(n.nodeType===1)dirty.add(n);stale(n.nodeType===1?n.parentElement:n)});
        if(m.target.nodeType===1&&tracked.has(m.target))stale(m.target)}
      later()});
    mo.observe(document.documentElement,{childList:true,subtree:true,characterData:true});
    addEventListener('resize',()=>{full=true;later(150)});
    addEventListener('orientationchange',()=>{full=true;later(350)});
    document.addEventListener('visibilitychange',()=>{if(!document.hidden){full=true;later(60)}});
    if(document.fonts&&document.fonts.ready)document.fonts.ready.then(()=>{full=true;later(0)});
    addEventListener('load',()=>{full=true;later(0)});
    full=true;later(0)}
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);else init();
  return{watch:el=>{init();watch(el);todo.add(el);later(0)},refresh:()=>{full=true;later(0)}}
})();
