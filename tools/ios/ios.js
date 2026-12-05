/* ===== BAZAR · тема «iOS» — логика (стили: ios.css) =====
   • светлый / тёмный вид: «Авто» (как в системе), «Светлая», «Тёмная» — html[data-ios];
   • скользящая «таблетка» под активной вкладкой нижней панели (двигается пружиной, как в iOS 26);
   • сегментированные переключатели (Лента / Популярное / Подписки …) с «ползунком», который плавно переезжает даже после перерисовки экрана;
   • шторки: «ручка» и смахивание вниз, нижняя кнопка «Отмена» отделяется как в action sheet;
   • push-переходы: экран приезжает справа, «назад» — слева; смена вкладки — мягкое появление (html[data-ios-dir]);
   • жест «свайп от левого края — назад», тап по шапке — прокрутка вверх, шапка «сжимается» в стеклянную строку при прокрутке;
   • необязательный вибро-отклик (на телефонах, где он поддерживается) и выключатель «эффекта стекла» для слабых устройств;
   • блок «iOS» в настройках: превью, режим, стекло, вибро-отклик.
   Всё работает только при data-theme="ios". Подключается в forum.src.html через inc:ios/ios.js. */
const IOS=window.IOS=(()=>{
  const root=document.documentElement;
  const on=()=>root.dataset.theme==='ios';
  const $1=(s,r)=>(r||document).querySelector(s);

  /* ---------- режим: авто / светлый / тёмный ---------- */
  const mq=window.matchMedia?matchMedia('(prefers-color-scheme: dark)'):null;
  const mode=()=>{const m=ls.get('iosmode');return m==='light'||m==='dark'?m:'auto'};
  const glass=()=>ls.get('iosglass')!=='0';
  const hap=()=>ls.get('ioshap')!=='0';
  const dark=()=>mode()==='dark'||(mode()==='auto'&&!!(mq&&mq.matches));
  function sync(){
    if(!on()){root.removeAttribute('data-ios');root.removeAttribute('data-glass');root.removeAttribute('data-ios-dir');const a=document.getElementById('app');if(a)a.classList.remove('ios-scrolled');return}
    const v=dark()?'dark':'light';if(root.dataset.ios!==v)root.dataset.ios=v;
    if(glass()){if(root.dataset.glass)root.removeAttribute('data-glass')}else if(root.dataset.glass!=='off')root.dataset.glass='off'
  }
  const accent=()=>dark()?'#0a84ff':'#007aff';
  const restyle=()=>{sync();try{if(typeof applyTheme==='function')applyTheme()}catch(e){}};
  if(mq){const h=()=>{if(on()&&mode()==='auto')restyle()};mq.addEventListener?mq.addEventListener('change',h):mq.addListener&&mq.addListener(h)}

  /* ---------- вибро-отклик ---------- */
  const tap=ms=>{if(!on()||!hap())return;try{navigator.vibrate&&navigator.vibrate(ms||8)}catch(e){}};
  document.addEventListener('click',e=>{
    if(!on()||!hap())return;
    const t=e.target.closest('.sw,nav.bar button,.pill,.tab,[data-act=like],.rxbar button,.pal i,.ios-seg3 button');
    if(t)tap(t.classList.contains('sw')?12:7)
  },true);

  /* ---------- направление перехода (push / back / вкладка) ---------- */
  const ROOT=/^#\/?(boards|chats|me|notif|saved|settings|music)?$/;
  const isRoot=h=>ROOT.test(h||'#/');
  let st=[location.hash||'#/'],ix=0;
  addEventListener('hashchange',()=>{
    if(!on())return;
    const h=location.hash||'#/',prev=st[ix];let d='push';
    if(ix>0&&st[ix-1]===h){ix--;d='back'}
    else if(st[ix+1]===h){ix++;d='push'}
    else{st=st.slice(0,ix+1);st.push(h);ix++}
    if(isRoot(h)&&isRoot(prev))d='tab';
    else if(isRoot(h)&&!isRoot(prev))d='back';
    if(d==='tab')root.removeAttribute('data-ios-dir');else root.dataset.iosDir=d
  },true);

  /* ---------- шапка: «большой заголовок» → стеклянная строка ---------- */
  document.addEventListener('scroll',e=>{
    const v=e.target;if(!on()||!v||v.id!=='view')return;
    const a=document.getElementById('app');if(!a)return;
    const y=v.scrollTop,s=a.classList.contains('ios-scrolled');
    if(!s&&y>26)a.classList.add('ios-scrolled');else if(s&&y<6)a.classList.remove('ios-scrolled')
  },true);
  /* тап по шапке — наверх (как тап по строке состояния) */
  document.addEventListener('click',e=>{
    if(!on())return;
    const bar=e.target.closest('.top,.ph2,.chead,.mu-top');if(!bar)return;
    if(e.target!==bar&&!e.target.matches('h1,h2,.wm'))return;
    const v=document.getElementById('view');if(v&&v.scrollTop>0){e.stopPropagation();e.preventDefault();v.scrollTo({top:0,behavior:'smooth'})}
  },true);

  /* ---------- нижняя панель: скользящая «таблетка» ---------- */
  function pill(){
    const nav=document.getElementById('nav');if(!nav)return;
    let p=nav.querySelector(':scope>.ios-pill');
    if(!on()){if(p)p.remove();return}
    if(!p){p=document.createElement('i');p.className='ios-pill';nav.insertBefore(p,nav.firstChild)}
    const b=[...nav.querySelectorAll('button.on')].find(x=>!x.classList.contains('plus')&&x.offsetWidth>0);
    if(!b||!nav.offsetWidth){p.classList.remove('show');return}
    const first=!p.classList.contains('show');
    if(first)p.style.transition='none';
    p.style.width=b.offsetWidth+'px';p.style.transform='translateX('+b.offsetLeft+'px)';
    if(first){void p.offsetWidth;p.style.transition='';p.classList.add('show')}
  }

  /* ---------- сегменты с «ползунком» ---------- */
  let rec=null;                   // где был ползунок до перерисовки — чтобы новый «переехал» оттуда
  const SEG='.tabs,.lg-tabs,.ios-seg3';
  const segKey=c=>c.className.replace(/\bios-seg\b/g,'').trim();
  function place(c){
    const th=c.querySelector(':scope>.ios-thumb'),o=c.querySelector(':scope>.tab.on,:scope>button.on');
    if(!th)return;
    if(!o||!o.offsetWidth){th.style.opacity=0;return}
    th.style.opacity='';th.style.width=o.offsetWidth+'px';th.style.transform='translateX('+o.offsetLeft+'px)'
  }
  function segs(){
    if(!on())return;
    document.querySelectorAll(SEG).forEach(c=>{
      if(c.querySelector(':scope>.ios-thumb'))return;
      if(!c.querySelector(':scope>.tab,:scope>button'))return;
      const th=document.createElement('i');th.className='ios-thumb';c.insertBefore(th,c.firstChild);c.classList.add('ios-seg');
      const k=segKey(c);
      th.style.transition='none';place(c);
      if(rec&&rec.k===k&&Date.now()-rec.t<1500){th.style.width=rec.w+'px';th.style.transform='translateX('+rec.x+'px)';void th.offsetWidth;th.style.transition='';place(c);rec=null}
      else{void th.offsetWidth;th.style.transition=''}
    })
  }
  document.addEventListener('click',e=>{
    if(!on())return;
    const t=e.target.closest(SEG.split(',').map(s=>s+'>.tab,'+s+'>button').join(','));if(!t)return;
    const c=t.parentElement,th=c.querySelector(':scope>.ios-thumb');
    if(th){const cr=c.getBoundingClientRect(),tr=th.getBoundingClientRect();rec={k:segKey(c),x:tr.left-cr.left,w:tr.width,t:Date.now()}}
    requestAnimationFrame(()=>{if(c.isConnected)place(c)})
  },true);

  /* ---------- шторки: «Отмена» отдельно + смахивание вниз ---------- */
  function sheetInit(bg){
    const sh=bg.querySelector(':scope>.sheet');if(!sh||sh.dataset.ios)return;sh.dataset.ios=1;
    const rows=sh.querySelectorAll(':scope>.row');
    if(rows.length>1&&/^(отмена|закрыть)$/i.test((rows[rows.length-1].textContent||'').trim()))sh.classList.add('ios-act');
    tap(10);
    let y0=0,dy=0,t0=0,mode='';
    sh.addEventListener('touchstart',e=>{if(e.touches.length!==1){mode='';return}y0=e.touches[0].clientY;dy=0;t0=performance.now();mode=sh.scrollTop<=0?'wait':''},{passive:true});
    sh.addEventListener('touchmove',e=>{
      if(!mode)return;const d=e.touches[0].clientY-y0;
      if(mode==='wait'){if(d>8&&sh.scrollTop<=0){mode='drag';sh.classList.add('ios-drag')}else if(d<-8){mode='';return}}
      if(mode==='drag'){e.preventDefault();dy=d>0?d:d/5;sh.style.transform='translateY('+dy+'px)';bg.style.backgroundColor='rgba(0,0,0,'+(Math.max(0,.3-dy/1400)).toFixed(3)+')'}
    },{passive:false});
    const end=()=>{
      if(mode!=='drag'){mode='';return}mode='';
      const v=dy/Math.max(1,performance.now()-t0);sh.classList.remove('ios-drag');sh.classList.add('ios-snap');
      if(dy>110||(dy>40&&v>.5)){
        sh.style.transform='translateY(100%)';bg.style.transition='background-color .3s';bg.style.backgroundColor='rgba(0,0,0,0)';
        setTimeout(()=>{if(bg.isConnected)bg.click()},240)
      }else{
        sh.style.transform='';bg.style.backgroundColor='';
        const stop=ev=>{ev.stopPropagation();ev.preventDefault()};bg.addEventListener('click',stop,true);setTimeout(()=>bg.removeEventListener('click',stop,true),80);
        setTimeout(()=>sh.classList.remove('ios-snap'),380)
      }
    };
    sh.addEventListener('touchend',end);sh.addEventListener('touchcancel',end)
  }

  /* ---------- свайп от левого края — назад ---------- */
  let ed=null;
  addEventListener('touchstart',e=>{
    ed=null;if(!on()||e.touches.length!==1)return;
    const t=e.touches[0];if(t.clientX>22||isRoot(location.hash)||document.querySelector('.sheet-bg,.gal'))return;
    const v=document.getElementById('view');if(!v)return;
    ed={x:t.clientX,y:t.clientY,t:performance.now(),dx:0,on:false,v}
  },{passive:true});
  addEventListener('touchmove',e=>{
    if(!ed)return;const t=e.touches[0],dx=t.clientX-ed.x,dy=t.clientY-ed.y;
    if(!ed.on){if(Math.abs(dy)>Math.abs(dx)&&Math.abs(dy)>10){ed=null;return}if(dx>10){ed.on=true;ed.v.style.transition='none';ed.v.style.willChange='transform'}else return}
    ed.dx=Math.max(0,dx);ed.v.style.transform='translateX('+ed.dx+'px)';ed.v.style.boxShadow='-12px 0 40px rgba(0,0,0,'+Math.max(0,.22-ed.dx/1800).toFixed(3)+')';
    if(e.cancelable)e.preventDefault()
  },{passive:false});
  const edEnd=()=>{
    if(!ed||!ed.on){ed=null;return}
    const {v,dx,t}=ed,vel=dx/Math.max(1,performance.now()-t);ed=null;
    v.style.transition='transform .28s cubic-bezier(.32,.72,0,1),box-shadow .28s';
    if(dx>Math.min(140,innerWidth*.33)||vel>.55){
      v.style.transform='translateX(100%)';tap(6);
      setTimeout(()=>{v.style.transition='none';v.style.transform='';v.style.boxShadow='';v.style.willChange='';history.back()},230)
    }else{v.style.transform='';v.style.boxShadow='';setTimeout(()=>{v.style.transition='';v.style.willChange=''},300)}
  };
  addEventListener('touchend',edEnd,{passive:true});addEventListener('touchcancel',edEnd,{passive:true});

  /* ---------- настройки ---------- */
  function panel(th){
    const s=th==='ios'?' show':'',m=mode();
    return `<div class="ios-prev${s}" aria-hidden="true"><div class="pt">Сообщения</div><div class="m a">Как тебе новая тема?</div><div class="m b">Выглядит как iOS ✨</div><div class="bar"><i class="on"></i><i></i><i></i><i></i></div></div>
    <div class="ios-opts${s}">
      <div class="ios-opt"><span class="t"><b>Внешний вид</b><small>«Авто» — как в настройках телефона</small></span><div class="ios-seg3" id="iosMode">${[['auto','Авто'],['light','Светлый'],['dark','Тёмный']].map(([k,n])=>`<button type="button" data-m="${k}" class="${m===k?'on':''}">${n}</button>`).join('')}</div></div>
      <div class="ios-opt"><span class="t"><b>Эффект «стекла»</b><small>Размытие под панелями. Выключите, если интерфейс тормозит</small></span><span class="sw ${glass()?'on':''}" id="iosGlass" role="switch" aria-checked="${glass()}" tabindex="0"></span></div>
      <div class="ios-opt"><span class="t"><b>Вибро-отклик</b><small>Лёгкая вибрация при переключении (если телефон поддерживает)</small></span><span class="sw ${hap()?'on':''}" id="iosHap" role="switch" aria-checked="${hap()}" tabindex="0"></span></div>
    </div>`
  }
  function bind(el){
    const seg=el.querySelector('#iosMode');
    if(seg)seg.onclick=e=>{const b=e.target.closest('button[data-m]');if(!b)return;ls.set('iosmode',b.dataset.m);seg.querySelectorAll('button').forEach(x=>x.classList.toggle('on',x===b));restyle()};
    const sw=(id,key,after)=>{const n=el.querySelector(id);if(!n)return;const tg=()=>{const v=!(ls.get(key)!=='0');ls.set(key,v?'1':'0');n.classList.toggle('on',v);n.setAttribute('aria-checked',v);if(after)after(v)};n.onclick=tg;n.onkeydown=e=>{if(e.key===' '||e.key==='Enter'){e.preventDefault();tg()}}};
    /* значение по умолчанию у обоих — «включено», поэтому переключаем относительно текущего состояния */
    sw('#iosGlass','iosglass',()=>sync());
    sw('#iosHap','ioshap',v=>{if(v){try{navigator.vibrate&&navigator.vibrate(20)}catch(e){}}})
  }

  /* ---------- запуск ---------- */
  let q=0;
  const tick=()=>{if(q)return;q=requestAnimationFrame(()=>{q=0;if(!on())return;segs();pill()})};
  let prevTheme=root.dataset.theme;
  new MutationObserver(()=>{
    const cur=root.dataset.theme;if(cur===prevTheme)return;prevTheme=cur;
    sync();if(cur!=='ios'){document.querySelectorAll('.ios-thumb,.ios-pill').forEach(n=>n.remove());document.querySelectorAll('.ios-seg').forEach(n=>n.classList.remove('ios-seg'))}
    else{st=[location.hash||'#/'];ix=0;tick()}
  }).observe(root,{attributes:true,attributeFilter:['data-theme']});
  new MutationObserver(ms=>{
    if(!on())return;
    for(const m of ms)for(const n of m.addedNodes){if(n.nodeType===1&&n.classList&&n.classList.contains('sheet-bg'))sheetInit(n)}
    tick()
  }).observe(document.body,{childList:true,subtree:true});
  /* класс .on у кнопок панели меняется без перерисовки — следим за ним отдельно */
  const watchNav=()=>{const n=document.getElementById('nav');if(!n||n.dataset.iosw)return;n.dataset.iosw=1;new MutationObserver(tick).observe(n,{attributes:true,attributeFilter:['class','style'],subtree:true})};
  new MutationObserver(watchNav).observe(document.body,{childList:true,subtree:true});
  addEventListener('resize',tick);
  if(document.fonts&&document.fonts.ready)document.fonts.ready.then(tick);
  sync();watchNav();tick();
  return {on,sync,accent,panel,bind,tap,mode,restyle}
})();
