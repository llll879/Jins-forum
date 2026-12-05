/* ===== BAZAR · тема «Мессенджер 00-х» — логика (стили: xp.css) =====
   • заголовок окна с кнопками (свернуть / развернуть / закрыть) и названием текущего экрана;
   • свёрнутое окно уезжает в «панель задач», клик по кнопке возвращает его;
   • статус «Готов к общению» / «Отошёл» (после 2 минут без действий);
   • необязательные звуки (синтез через WebAudio, файлов нет): щелчок, «ду-дунь» уведомления, ошибка;
   • блок «Мессенджер 00-х» в настройках: превью окна и переключатель звуков.
   Всё работает только при data-theme="xp". Подключается в forum.src.html через inc:xp/xp.js. */
const XP=(()=>{
  const root=document.documentElement;
  const on=()=>root.dataset.theme==='xp';
  const ICON='<svg class="xp-ic" viewBox="0 0 32 32" aria-hidden="true"><circle cx="21.5" cy="9.5" r="5" fill="#f5b53a" stroke="#a86a0a" stroke-width="1"/><path d="M12 27c0-6 4-10 9.5-10S31 21 31 27z" fill="#f5b53a" stroke="#a86a0a" stroke-width="1"/><circle cx="11" cy="10.5" r="5.5" fill="#5fd143" stroke="#1d6e12" stroke-width="1"/><path d="M0.5 29c0-6.5 4.5-11 10.5-11s10.5 4.5 10.5 11z" fill="#5fd143" stroke="#1d6e12" stroke-width="1"/></svg>';
  const WB='<div class="xp-wb"><button type="button" data-w="min" aria-label="Свернуть"><svg viewBox="0 0 14 14"><path d="M3 10.5h6"/></svg></button><button type="button" data-w="max" aria-label="Развернуть"><svg viewBox="0 0 14 14"><path d="M3 3h8v8H3z M3 4h8"/></svg></button><button type="button" data-w="x" class="x" aria-label="Закрыть"><svg viewBox="0 0 14 14"><path d="M3.5 3.5l7 7M10.5 3.5l-7 7"/></svg></button></div>';

  /* ---------- название окна по адресу ---------- */
  const TITLES=[[/^#\/?$/,'BAZAR'],[/^#\/chats/,'Чаты'],[/^#\/c\//,'Чат'],[/^#\/g\//,'Группа'],[/^#\/sc\//,'Канал'],[/^#\/boards/,'Разделы'],[/^#\/b\//,'Раздел'],
    [/^#\/me/,'Профиль пользователя'],[/^#\/u\//,'Профиль пользователя'],[/^#\/edit-profile/,'Профиль'],[/^#\/settings/,'Настройки'],[/^#\/music/,'BAZAR WAVE'],
    [/^#\/new/,'Новый пост'],[/^#\/notif/,'Уведомления'],[/^#\/search/,'Поиск'],[/^#\/p\//,'Пост'],[/^#\/post/,'Пост'],[/^#\/saved/,'Закладки'],
    [/^#\/premium/,'BAZAR Premium'],[/^#\/privacy/,'Конфиденциальность'],[/^#\/blocks/,'Чёрный список'],[/^#\/security/,'Вход и безопасность'],
    [/^#\/legal/,'Документы'],[/^#\/stickers/,'Стикеры и эмодзи'],[/^#\/gfind/,'Группы и каналы'],[/^#\/login/,'Вход в BAZAR']];
  let lastT='';
  function label(){
    const t=document.getElementById('xpTitle');if(!t)return;
    const h=location.hash||'#/';let name='BAZAR';
    for(const [re,n] of TITLES)if(re.test(h)){name=n;break}
    let extra='';
    if(/^#\/(c|g|sc)\//.test(h)){const e=document.querySelector('.chat-h .t b,.chat-h b,.chat-h h2');if(e)extra=(e.textContent||'').trim()}
    else if(/^#\/u\//.test(h)){const e=document.querySelector('.pname');if(e)extra=(e.firstChild&&e.firstChild.textContent||'').trim()}
    const txt=extra?extra+' — '+name:name;
    if(txt===lastT)return;lastT=txt;
    const tt=t.querySelector('.xp-tt');if(tt&&tt.textContent!==txt)tt.textContent=txt
  }

  /* ---------- звуки ---------- */
  let ac=null;
  const snd=()=>ls.get('xpsnd')==='1';
  function tone(f,d,at,type,v){
    try{
      ac=ac||new (window.AudioContext||window.webkitAudioContext)();if(ac.state==='suspended')ac.resume();
      const o=ac.createOscillator(),g=ac.createGain(),t0=ac.currentTime+(at||0);
      o.type=type||'sine';o.frequency.setValueAtTime(f,t0);
      g.gain.setValueAtTime(0.0001,t0);g.gain.exponentialRampToValueAtTime(v||.06,t0+.01);g.gain.exponentialRampToValueAtTime(0.0001,t0+d);
      o.connect(g);g.connect(ac.destination);o.start(t0);o.stop(t0+d+.02)
    }catch(e){}
  }
  const S={
    click:()=>tone(1500,.035,0,'square',.018),
    ding:()=>{tone(1319,.14,0,'sine',.06);tone(1760,.22,.1,'sine',.05)},
    uhoh:()=>{tone(740,.16,0,'triangle',.08);tone(554,.26,.17,'triangle',.08)},
    err:()=>{tone(440,.14,0,'square',.04);tone(330,.24,.13,'square',.04)},
    open:()=>{tone(523,.1,0,'sine',.05);tone(659,.1,.08,'sine',.05);tone(784,.18,.16,'sine',.05)},
    min:()=>tone(900,.09,0,'sine',.05)
  };
  const play=n=>{if(on()&&snd()&&S[n])S[n]()};

  /* ---------- окно ---------- */
  const app=()=>document.getElementById('app');
  function flash(cls,ms){const a=app();if(!a)return;a.classList.remove(cls);void a.offsetWidth;a.classList.add(cls);setTimeout(()=>a.classList.remove(cls),ms)}
  function task(){
    let k=document.getElementById('xpTask');
    if(!k){k=document.createElement('div');k.id='xpTask';k.innerHTML='<button type="button">'+ICON+'<span>BAZAR</span></button>';document.body.appendChild(k);
      k.firstChild.onclick=()=>restore()}
    return k
  }
  function minimize(){play('min');task();document.body.classList.add('xp-min')}
  function restore(){if(!document.body.classList.contains('xp-min'))return;document.body.classList.remove('xp-min');flash('xp-restore',380);play('open')}
  function bar(e){
    const b=e.target.closest('[data-w]');if(!b)return;e.stopPropagation();
    const w=b.dataset.w;
    if(w==='min')minimize();
    else if(w==='max'){play('click');flash('xp-bump',360)}
    else{play('err');flash('xp-shake',440);if(typeof toast==='function')toast('Окно BAZAR закрыть нельзя — оно вам ещё пригодится 🙂')}
  }
  function ensure(){
    const a=app(),t=document.getElementById('xpTitle');
    if(!on()){if(t)t.remove();const k=document.getElementById('xpTask');if(k)k.remove();document.body.classList.remove('xp-min');lastT='';return}
    if(!a)return;
    if(!t){const n=document.createElement('div');n.id='xpTitle';n.innerHTML=ICON+'<span class="xp-tt">BAZAR</span>'+WB;n.addEventListener('click',bar);
      n.addEventListener('dblclick',e=>{if(!e.target.closest('[data-w]'))flash('xp-bump',360)});
      a.insertBefore(n,a.firstChild);lastT=''}
    else if(a.firstChild!==t)a.insertBefore(t,a.firstChild);
    label()
  }

  /* ---------- «Отошёл» после 2 минут без действий ---------- */
  let idleT=0;
  function active(){
    const a=app();if(a&&a.classList.contains('xp-away'))a.classList.remove('xp-away');
    clearTimeout(idleT);idleT=setTimeout(()=>{const x=app();if(x&&on())x.classList.add('xp-away')},120000)
  }

  /* ---------- настройки ---------- */
  function panel(th){
    const s=th==='xp'?' show':'';
    return `<div class="xp-prev${s}" aria-hidden="true"><div class="tb">BAZAR<i><u></u><u></u><u></u></i></div><div class="bd"><div class="m">Привет! Как тебе новая тема?</div><div class="m me">Огонь, как в нулевые 🙂</div></div><div class="sb">Готов к общению</div></div>
    <div class="xp-opt${s}"><span class="t"><b>Звуки окон</b><small>Щелчки, «ду-дунь» уведомлений, звук ошибки</small></span><span class="sw ${snd()?'on':''}" id="xpSnd" role="switch" aria-checked="${snd()}" tabindex="0"></span></div>`
  }
  function bind(el){
    const sw=el.querySelector('#xpSnd');if(!sw)return;
    const tg=()=>{const v=!snd();ls.set('xpsnd',v?'1':'0');sw.classList.toggle('on',v);sw.setAttribute('aria-checked',v);if(v)S.ding()};
    sw.onclick=tg;sw.onkeydown=e=>{if(e.key===' '||e.key==='Enter'){e.preventDefault();tg()}}
  }

  /* ---------- запуск ---------- */
  let prevTheme=root.dataset.theme;
  new MutationObserver(()=>{
    const cur=root.dataset.theme;if(cur===prevTheme)return;
    const was=prevTheme;prevTheme=cur;ensure();
    if(cur==='xp'&&was!=='xp'){flash('xp-restore',380);play('open')}
  }).observe(root,{attributes:true,attributeFilter:['data-theme']});
  const a0=app();
  if(a0)new MutationObserver(()=>{if(on()&&!document.getElementById('xpTitle'))ensure()}).observe(a0,{childList:true});
  /* уведомления и тосты → звук */
  new MutationObserver(ms=>{if(!on()||!snd())return;
    for(const m of ms)for(const n of m.addedNodes){
      if(n.nodeType!==1)continue;
      if(n.classList.contains('nbn'))S.uhoh();
      else if(n.classList.contains('toast'))n.classList.contains('err')?S.err():S.ding()
    }}).observe(document.body,{childList:true});
  document.addEventListener('click',e=>{
    if(!on()||!snd())return;
    if(e.target.closest('#xpTitle'))return;
    if(e.target.closest('button,.pill,.grow,.tab,.chip,.crow,.row,[data-href]'))S.click()
  },true);
  addEventListener('hashchange',()=>{lastT='';setTimeout(label,60);setTimeout(label,700)});
  ['pointerdown','keydown','scroll','touchstart'].forEach(ev=>addEventListener(ev,()=>{if(on())active()},{passive:true,capture:true}));
  active();ensure();
  return {on,panel,bind,play,label,ensure}
})();
