/* ===== клавиатура «эмодзи / GIF / стикеры» — как в Telegram (tools/kbd/kbd.js) =====
   Панель встаёт на место системной клавиатуры (под полем ввода), а не всплывает окном поверх экрана:
   сверху — полоска наборов, посередине — сетка («Недавние» с крестиком), внизу — переключатель Эмодзи / GIF / Стикеры.
   Поле ввода остаётся видимым и в фокусе, но системная клавиатура не открывается (inputmode=none); тап по полю — вернуть клавиатуру.
   Используется в чатах, группах, комментариях и при создании поста.

   KB.toggle({form, ta, btn, gif, fixed, emoji(t), sticker(id), gifSend(ref,prev)})
     form  — элемент, ПОД которым встанет панель (обычно .cform); ta — поле ввода; btn — кнопка-смайлик (подсветится);
     gif   — показывать вкладку GIF; fixed — панель прижата к низу экрана (для страниц, которые прокручиваются);
     emoji — вставить текст; sticker — отправить стикер по id; gifSend — отправить GIF (ref «s<id>» / «g<id>»). */
const KB=(()=>{
const vib=n=>{try{navigator.vibrate&&navigator.vibrate(n)}catch(e){}};   // своя копия: раньше её тут не было — клик по стикеру/GIF падал с ReferenceError до отправки
const CATS=[
 ['😀','Смайлики','😀 😃 😄 😁 😆 😅 🤣 😂 🙂 🙃 😉 😊 😇 🥰 😍 🤩 😘 😗 😚 😙 😋 😛 😜 🤪 😝 🤑 🤗 🤭 🤫 🤔 🤐 🤨 😐 😑 😶 😏 😒 🙄 😬 🤥 😌 😔 😪 🤤 😴 😷 🤒 🤕 🤢 🤮 🤧 🥵 🥶 🥴 😵 🤯 🤠 🥳 😎 🤓 🧐 😕 😟 🙁 😮 😯 😲 😳 🥺 😦 😧 😨 😰 😥 😢 😭 😱 😖 😣 😞 😓 😩 😫 🥱 😤 😡 😠 🤬 😈 👿 💀 💩 🤡 👹 👺 👻 👽 👾 🤖 😺 😸 😹 😻 😼 😽 🙀 😿 😾 🫠 🫣 🫡'],
 ['👋','Жесты','👋 🤚 🖐️ ✋ 🖖 👌 🤌 🤏 ✌️ 🤞 🤟 🤘 🤙 👈 👉 👆 🖕 👇 ☝️ 👍 👎 ✊ 👊 🤛 🤜 👏 🙌 👐 🤲 🤝 🙏 ✍️ 💅 🤳 💪 🦾 👀 👅 👄 🧠 🫀 🫶 💋 🙈 🙉 🙊'],
 ['🐱','Природа','🐶 🐱 🐭 🐹 🐰 🦊 🐻 🐼 🐨 🐯 🦁 🐮 🐷 🐸 🐵 🐔 🐧 🐦 🐤 🦆 🦅 🦉 🦇 🐺 🐗 🐴 🦄 🐝 🐛 🦋 🐌 🐞 🐜 🐢 🐍 🦎 🐙 🦑 🦀 🐠 🐟 🐬 🐳 🐋 🦈 🐊 🐅 🐘 🦒 🐕 🐈 🌵 🎄 🌲 🌳 🌴 🍀 🍁 🍂 🌸 🌹 🌺 🌻 🌼 🌷 🌈 ☀️ 🌙 ⭐ 🌟 ☁️ ⛈️ ❄️ 🔥 💧 🌊'],
 ['🍔','Еда','🍏 🍎 🍐 🍊 🍋 🍌 🍉 🍇 🍓 🍒 🍑 🥭 🍍 🥥 🥝 🍅 🥑 🥦 🥕 🌽 🌶️ 🥔 🍞 🥐 🧀 🥚 🍳 🥞 🥓 🥩 🍗 🍖 🌭 🍔 🍟 🍕 🥪 🌮 🌯 🥗 🍝 🍜 🍲 🍣 🍱 🍤 🍙 🍚 🍦 🍧 🍨 🍩 🍪 🎂 🍰 🧁 🍫 🍬 🍭 🍿 ☕ 🍵 🥤 🍺 🍻 🥂 🍷 🍸 🍹 🍾'],
 ['⚽','Активности','⚽ 🏀 🏈 ⚾ 🎾 🏐 🏉 🎱 🏓 🏸 🥊 🥋 ⛳ 🎣 🛹 🎿 ⛸️ 🏆 🥇 🥈 🥉 🏅 🎮 🕹️ 🎲 🧩 🎯 🎳 🎰 🎭 🎨 🎬 🎤 🎧 🎼 🎹 🥁 🎷 🎺 🎸 🎻'],
 ['🚗','Путешествия','🚗 🚕 🚙 🚌 🏎️ 🚓 🚑 🚒 🚚 🚜 🏍️ 🚲 🛴 ✈️ 🛫 🚀 🛸 🚁 ⛵ 🚤 🚢 🏠 🏢 🏰 🗼 🗽 ⛪ 🌋 🏖️ 🏝️ 🌃 🌆 🌇 🌉 🎡 🎢'],
 ['💡','Предметы','⌚ 📱 💻 ⌨️ 🖥️ 📷 📹 🎥 📞 ☎️ 📺 📻 ⏰ 🔋 🔌 💡 🔦 💸 💵 💰 💳 💎 🔧 🔨 ⚙️ 🔒 🔓 🔑 🧲 💣 📦 ✉️ 📝 📌 📎 📚 📅 ✂️ 🧪 💊 🚪 🛏️ 🧸 🎁 🎈 🎉 🎊'],
 ['❤️','Символы','❤️ 🧡 💛 💚 💙 💜 🖤 🤍 🤎 💔 ❣️ 💕 💞 💓 💗 💖 💘 💝 💯 💢 💥 💫 💦 💨 💬 💭 ✅ ❌ ⭕ ❗ ❓ ⚠️ 🚫 ♻️ ➕ ➖ ✔️ ➡️ ⬅️ ⬆️ ⬇️ 🔴 🟠 🟡 🟢 🔵 🟣 ⚫ ⚪ 🔔 🔕 🏳️ 🏴 🚩 🇷🇺 🇺🇦 🇧🇾 🇰🇿 🇺🇸 🇬🇧 🇩🇪']
].map(([ic,n,s])=>({ic,n,e:s.split(' ')}));
const SVG={
 kbd:'<svg class="i" viewBox="0 0 24 24"><rect x="2.5" y="6" width="19" height="12" rx="2.5"/><path d="M6 10h.01M10 10h.01M14 10h.01M18 10h.01M7 14h10"/></svg>',
 smile:'<svg class="i" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M8.5 14.5s1.2 1.8 3.5 1.8 3.5-1.8 3.5-1.8M9 9.8h.01M15 9.8h.01"/></svg>',
 bs:'<svg class="i" viewBox="0 0 24 24"><path d="M21 5H9l-6 7 6 7h12a1 1 0 0 0 1-1V6a1 1 0 0 0-1-1z"/><path d="m13 9.5 5 5M18 9.5l-5 5"/></svg>',
 gear:'<svg class="i" viewBox="0 0 24 24"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.9.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.9 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.9l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.9.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.9-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.9V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/></svg>',
 clock:'<svg class="i" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>',
 x:'<svg class="i" viewBox="0 0 24 24"><path d="M6 6l12 12M18 6 6 18"/></svg>',
 mk:'<svg class="i" viewBox="0 0 24 24"><path d="M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1-4.4-4.3 6.1-.9z"/></svg>',
 plus:'<svg class="i" viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></svg>',
 search:'<svg class="i" viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>'
};
const emoRec=()=>{try{return JSON.parse(ls.get('emo_recent')||'[]')}catch(e){return[]}};
const emoPush=e=>ls.set('emo_recent',JSON.stringify([e,...emoRec().filter(x=>x!==e)].slice(0,32)));
let cur=null,vvH=0;
/* высота системной клавиатуры запоминается — панель встаёт ровно на её место */
try{const vv=window.visualViewport;if(vv)vv.addEventListener('resize',()=>{const d=Math.round(window.innerHeight-vv.height);if(d>150&&d<600){vvH=d;ls.set('kbd_h',String(d))}})}catch(e){}
const height=()=>{const h=+ls.get('kbd_h')||0;return Math.max(260,Math.min(400,h||Math.round(window.innerHeight*.4)))};

function close(silent){
  const c=cur;if(!c)return;cur=null;
  document.removeEventListener('keydown',c.esc,true);window.removeEventListener('hashchange',c.hc);
  c.ta.removeEventListener('click',c.tap,true);
  c.ta.removeAttribute('inputmode');
  if(c.btn){c.btn.classList.remove('on');c.btn.innerHTML=c.btnHtml}
  c.panel.remove();document.body.classList.remove('kbd-fix');
  if(!silent&&c.o.onClose)c.o.onClose()}
const isOpen=()=>!!(cur&&cur.panel.isConnected);
function toggle(o){if(isOpen()&&cur.o.ta===o.ta){close();try{o.ta.focus()}catch(e){}return}open(o)}

function open(o){
  close(true);
  const panel=document.createElement('div');panel.className='kbd'+(o.fixed?' fix':'');panel.style.height=height()+'px';
  const hasGif=!!o.gifSend;
  const saved=ls.get('kbd_tab');let tab=saved==='g'&&hasGif?'g':saved==='e'?'e':saved==='s'?'s':'e';
  let packs=[],packsOk=false;
  panel.innerHTML=`<div class="kb-top"></div><div class="kb-body"></div>
   <div class="kb-bar"><button class="kb-ic" data-k="mk" type="button" aria-label="Закрыть">${SVG.kbd}</button>
   <div class="kb-tabs"><button type="button" data-t="e">Эмодзи</button>${hasGif?'<button type="button" data-t="g">GIF</button>':''}<button type="button" data-t="s">Стикеры</button></div>
   <button class="kb-ic kb-bs" data-k="bs" type="button" aria-label="Стереть">${SVG.bs}</button><button class="kb-ic kb-gear" data-k="gear" type="button" aria-label="Наборы">${SVG.gear}</button></div>`;
  const top=$('.kb-top',panel),body=$('.kb-body',panel);
  if(o.emojiOnly){tab='e';$$('.kb-tabs button:not([data-t=e]),.kb-gear',panel).forEach(b=>b.hidden=true)}
  o.form.after(panel);
  if(o.fixed)document.body.classList.add('kbd-fix');
  const btnHtml=o.btn?o.btn.innerHTML:'';
  if(o.btn){o.btn.classList.add('on');o.btn.innerHTML=SVG.kbd}
  const c=cur={o,ta:o.ta,btn:o.btn,btnHtml,panel,
    esc:e=>{if(e.key==='Escape'){e.stopPropagation();close()}},
    hc:()=>close(true),
    tap:e=>{close();const t=o.ta;e.preventDefault();t.blur();setTimeout(()=>{try{t.focus()}catch(x){}},0)}};
  document.addEventListener('keydown',c.esc,true);window.addEventListener('hashchange',c.hc);
  /* системная клавиатура не открывается, пока открыта панель; тап по полю возвращает её */
  o.ta.setAttribute('inputmode','none');try{o.ta.blur();o.ta.focus({preventScroll:true})}catch(e){}
  o.ta.addEventListener('click',c.tap,true);

  const pk=(k)=>packs.filter(p=>p.kind===k&&p.items&&p.items.length);
  const cover=p=>p.items&&p.items[0]?`<img data-bsrc="/forum/api/stickers/img/${p.items[0].id}" alt="">`:'?';
  const stkRec=()=>{try{return JSON.parse(ls.get('stk_recent')||'[]')}catch(e){return[]}};
  const stkPushR=id=>ls.set('stk_recent',JSON.stringify([id,...stkRec().filter(x=>x!==id)].slice(0,24)));
  const scrollTo_=sel=>{const h=$(sel,body);if(h)body.scrollTo({top:h.offsetTop-body.offsetTop-2,behavior:'smooth'});else body.scrollTo({top:0,behavior:'smooth'})};
  const paintTabs=()=>{$$('.kb-tabs button',panel).forEach(b=>b.classList.toggle('on',b.dataset.t===tab));$('.kb-bs',panel).style.visibility=tab==='e'?'':'hidden'};

  /* ---- эмодзи ---- */
  function drawE(){
    const kp=pk('emoji'),rec=emoRec();
    top.innerHTML=`<div class="kb-strip"><button type="button" data-j="rec" class="on">${SVG.clock}</button>${CATS.map((x,i)=>`<button type="button" data-j="c${i}">${x.ic}</button>`).join('')}${kp.map(p=>`<button type="button" data-j="p${p.id}">${cover(p)}</button>`).join('')}</div>`;
    body.innerHTML=(rec.length?`<h4 data-s="rec">Недавние<button type="button" class="kb-clr" data-clr="e" aria-label="Очистить">${SVG.x}</button></h4><div class="g e">${rec.map(e=>`<button type="button" data-e="${esc(e)}">${/^:em\d+:$/.test(e)?`<img data-bsrc="/forum/api/stickers/img/${e.slice(3,-1)}" alt="">`:esc(e)}</button>`).join('')}</div>`:'')+
     CATS.map((x,i)=>`<h4 data-s="c${i}">${esc(x.n)}</h4><div class="g e">${x.e.map(e=>`<button type="button" data-e="${esc(e)}">${esc(e)}</button>`).join('')}</div>`).join('')+
     kp.map(p=>`<h4 data-s="p${p.id}">${esc(p.title)}</h4><div class="g e">${p.items.map(i=>`<button type="button" data-e=":em${i.id}:"><img data-bsrc="/forum/api/stickers/img/${i.id}" alt=""></button>`).join('')}</div>`).join('')}
  /* ---- стикеры ---- */
  function drawS(){
    const kp=pk('sticker'),known=new Set();kp.forEach(p=>p.items.forEach(i=>known.add(i.id)));
    const rl=stkRec().filter(x=>known.has(x));
    top.innerHTML=`<div class="kb-strip"><button type="button" data-j="rec" class="on">${SVG.clock}</button>${kp.map(p=>`<button type="button" data-j="p${p.id}" title="${esc(p.title)}">${cover(p)}</button>`).join('')}</div>`;
    body.innerHTML=`<h4 data-s="rec">Недавние${rl.length?`<button type="button" class="kb-clr" data-clr="s" aria-label="Очистить">${SVG.x}</button>`:''}</h4><div class="g"><button type="button" class="kb-new" data-new="1"><span>${SVG.plus}</span>Создать</button>${rl.map(id=>`<button type="button" data-s="${id}"><img data-bsrc="/forum/api/stickers/img/${id}" alt=""></button>`).join('')}</div>`+
     kp.map(p=>`<h4 data-s="p${p.id}">${esc(p.title)}</h4><div class="g">${p.items.map(i=>`<button type="button" data-s="${i.id}"><img data-bsrc="/forum/api/stickers/img/${i.id}" alt=""></button>`).join('')}</div>`).join('')+
     (!kp.length&&packsOk?'<div class="none">Наборов стикеров пока нет.<br>Нажмите «Создать» или ⚙ — там можно найти чужие наборы.</div>':'')}
  /* ---- GIF ---- */
  function drawG(){
    top.innerHTML=`<div class="kb-gs"><span>${SVG.search}</span><input id="kbq" type="search" placeholder="${gif.web?'Поиск GIF':'Поиск недоступен — только «Мои GIF»'}" ${gif.web?'':'disabled'} autocomplete="off" enterkeyhint="search" value="${esc(gif.q)}"><button type="button" class="kb-up" data-up="1" aria-label="Загрузить GIF">${SVG.plus}</button></div>`;
    const qi=$('#kbq',top);let t;
    qi.oninput=()=>{clearTimeout(t);t=setTimeout(()=>{const v=qi.value.trim();if(v===gif.q)return;gif.q=v;gif.next='';gif.items=[];body.innerHTML='<div class="spin"></div>';gifLoad()},350)};
    qi.addEventListener('focus',()=>{qi.removeAttribute('inputmode')});
    if(gif.ready)gifDraw();else{body.innerHTML='<div class="spin"></div>';gifLoad()}}
  function gifDraw(){
    let h='';
    if(!gif.q&&gif.mine.length)h+=`<h4>Мои GIF</h4><div class="gg">${gif.mine.map(i=>gifBtn(i,1)).join('')}</div>`;
    if(gif.items.length)h+=(gif.q?'':'<h4>Популярные</h4>')+`<div class="gg">${gif.items.map(i=>gifBtn(i,0)).join('')}</div>`;
    else if(gif.ready&&gif.q)h+='<div class="none">Ничего не найдено</div>';
    if(!h)h=`<div class="none">${gif.web?'GIF не нашлось.':'Здесь будут ваши GIF.<br>Нажмите «+», чтобы загрузить свой, или сохраните GIF из чата: долгое нажатие на GIF → «Сохранить в мои GIF».'}</div>`;
    if(gif.web&&gif.items.length)h+='<div class="gpw">Powered by GIPHY</div>';
    body.innerHTML=h}
  async function gifLoad(){const my=++gif.tk;gif.more=false;
    try{if(!gif.ready){const m=await api('/gifs/mine');if(my!==gif.tk)return;gif.mine=m.items;gif.web=!!m.web}
      if(gif.web){const d=await api('/gifs/search?q='+encodeURIComponent(gif.q));if(my!==gif.tk)return;gif.items=d.items;gif.next=d.next||'';if(d.off)gif.web=false}
      else{gif.items=[];gif.next=''}}
    catch(e){if(my!==gif.tk)return;toast(e.message,1)}
    gif.ready=true;if(tab==='g'&&panel.isConnected){const had=!!$('#kbq',top);if(!had||gif.web)drawG_keep();else gifDraw()}}
  function drawG_keep(){const q=$('#kbq',top);if(!q){drawG();return}q.placeholder=gif.web?'Поиск GIF':'Поиск недоступен — только «Мои GIF»';q.disabled=!gif.web;gifDraw()}
  async function gifMore(){if(gif.more||!gif.next)return;gif.more=true;const my=gif.tk;
    try{const d=await api('/gifs/search?q='+encodeURIComponent(gif.q)+'&pos='+gif.next);if(my!==gif.tk)return;
      const have=new Set(gif.items.map(i=>i.id));gif.items=gif.items.concat(d.items.filter(i=>!have.has(i.id)));gif.next=d.next||'';if(tab==='g'&&panel.isConnected)gifDraw()}
    catch(e){}finally{gif.more=false}}
  body.addEventListener('scroll',()=>{if(tab==='g'&&body.scrollTop+body.clientHeight>body.scrollHeight-260)gifMore()},{passive:true});
  /* долгое нажатие по GIF — «Сохранить в мои» / «Удалить» */
  let lp=null,lpHit=false;
  const gifMenu=async b=>{lpHit=true;vib(12);const mine=b.dataset.m==='1';
    const r=await sheet([mine?{ic:'trash',t:'Удалить из моих GIF',k:'d',bad:true}:{ic:'plus',t:'Сохранить в мои GIF',k:'s'}],'');setTimeout(()=>{lpHit=false},400);if(!r)return;
    try{if(r.k==='d')await post_('/gifs/delete',{id:b.dataset.gif});else await post_('/gifs/save',{ref:b.dataset.gif});toast(r.k==='d'?'Удалено':'GIF сохранён');gif.ready=false;gifLoad()}catch(er){toast(er.message,1)}};
  body.addEventListener('pointerdown',e=>{const b=e.target.closest('.gi');clearTimeout(lp);if(b){lpHit=false;lp=setTimeout(()=>gifMenu(b),480)}});
  ['pointerup','pointercancel','scroll'].forEach(n=>body.addEventListener(n,()=>clearTimeout(lp),{passive:true}));
  body.addEventListener('contextmenu',e=>{const b=e.target.closest('.gi');if(b){e.preventDefault();if(!lpHit)gifMenu(b)}});

  function draw(){paintTabs();if(tab==='e')drawE();else if(tab==='s')drawS();else drawG();body.scrollTop=0}
  const pop=el=>{el.classList.remove('pp');void el.offsetWidth;el.classList.add('pp')};
  panel.addEventListener('click',e=>{
    const t=e.target.closest('[data-t]');if(t){tab=t.dataset.t;ls.set('kbd_tab',tab);draw();return}
    const k=e.target.closest('[data-k]');
    if(k){const a=k.dataset.k;
      if(a==='mk'){close();try{o.ta.focus()}catch(x){}}
      else if(a==='bs'){try{o.ta.focus();document.execCommand('delete')}catch(x){}vib(5)}
      else if(a==='gear'){close();location.hash='#/stickers'}
      return}
    if(e.target.closest('[data-new]')){close();location.hash='#/stickers';return}
    if(e.target.closest('[data-up]')){pickFiles('image/gif',async fs=>{let ok=0;toast('Загрузка…');
      for(const f of fs){try{const fd=new FormData();fd.append('file',f,f.name||'a.gif');await api('/gifs/save',{method:'POST',form:fd});ok++}catch(er){toast(er.message,1);break}}
      if(ok){toast(ok>1?'GIF сохранены: '+ok:'GIF сохранён');gif.ready=false;if(panel.isConnected&&tab==='g')gifLoad()}});return}
    const clr=e.target.closest('[data-clr]');if(clr){e.stopPropagation();if(clr.dataset.clr==='e')ls.set('emo_recent','[]');else ls.set('stk_recent','[]');draw();return}
    const j=e.target.closest('[data-j]');if(j){$$('.kb-strip button',top).forEach(x=>x.classList.toggle('on',x===j));
      const v=j.dataset.j;if(v==='rec')body.scrollTo({top:0,behavior:'smooth'});else scrollTo_(`h4[data-s="${v}"]`);return}
    const gi=e.target.closest('.gi[data-gif]');if(gi){if(lpHit){lpHit=false;return}if(o.gifSend)o.gifSend(gi.dataset.gif);pop(gi);vib(8);return}
    const s=e.target.closest('button[data-s]');if(s){const id=+s.dataset.s;stkPushR(id);if(o.sticker)o.sticker(id);pop(s);vib(8);return}
    const em=e.target.closest('[data-e]');if(em){const v=em.dataset.e;emoPush(v);if(o.emoji)o.emoji(v);vib(5)}});
  draw();
  api('/stickers/mine').then(r=>{packs=r.packs||[];packsOk=true;if(panel.isConnected&&tab!=='g'){const sc=body.scrollTop;draw();body.scrollTop=sc}}).catch(()=>{packsOk=true});
  setTimeout(()=>{try{panel.scrollIntoView({block:'nearest'})}catch(e){}},30)}
return{open,close,toggle,isOpen,SVG}})();
