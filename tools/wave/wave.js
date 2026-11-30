/* ===== BAZAR WAVE: свои треки, «поделиться», трек в посте/чате (tools/wave/wave.js) =====
   • Загрузка: «Мои треки» → «Загрузить трек» (файл + обложка из ID3 + название/исполнитель/жанр) — сразу в общий каталог, без дистрибьюторов.
   • «От слушателей» — свежие треки пользователей. Играют в том же плеере (id «w123», src — файл с сервера).
   • Трек в тексте (чат, пост, комментарий) хранится токеном [[wave:…]] — fmt() рисует из него карточку с кнопкой «играть».
   • Стикер в тексте поста/комментария — токен [[stk:N]]. */
const WV=(()=>{
const b64e=o=>btoa(unescape(encodeURIComponent(JSON.stringify(o)))).replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,'');
const b64d=s=>JSON.parse(decodeURIComponent(escape(atob(String(s).replace(/-/g,'+').replace(/_/g,'/')))));
const fm=s=>{s=Math.max(0,Math.round(s||0));return Math.floor(s/60)+':'+String(s%60).padStart(2,'0')};
const isW=id=>/^w\d+$/.test(String(id));
/* трек плеера -> токен */
function tokOf(t){const o={i:String(t.id),t:String(t.t||'').slice(0,90),a:String(t.a||'').slice(0,70),d:t.d|0};
  if(isW(t.id)){if(t.img)o.c=1}else if(t.img&&String(t.img).length<=140&&/^https:/.test(t.img))o.m=t.img;
  return '[[wave:'+b64e(o)+']]'}
/* токен -> трек плеера */
function trOf(o){
  if(isW(o.i)){const n=o.i.slice(1);return{id:o.i,t:o.t,a:o.a,d:o.d|0,src:BASE+'/forum/api/wave/file/'+n,img:o.c?BASE+'/forum/api/wave/cover/'+n:'',wid:+n}}
  return MU.norm({id:o.i,t:o.t,a:o.a,d:o.d|0,img:o.m||''})}
/* трек с сервера -> трек плеера */
const fromSrv=x=>({id:x.id,wid:x.wid,t:x.t,a:x.a,d:x.d|0,src:BASE+x.src,img:x.img?BASE+x.img:'',uid:x.uid,by:x.by,plays:x.plays,genre:x.genre,mine:x.mine});
/* карточка в сообщении */
function card(enc){let o;try{o=b64d(enc)}catch(e){return '[трек]'}
  if(!o||!o.i)return '[трек]';
  const img=isW(o.i)&&o.c?BASE+'/forum/api/wave/cover/'+o.i.slice(1):(o.m||'');
  return `<span class="wvc" data-wv="${esc(enc)}" role="button" tabindex="0"><span class="wvc-cv">${WVI.note}${img?`<img src="${esc(img)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">`:''}</span><span class="wvc-t"><b>${esc(o.t||'Без названия')}</b><small>${esc(o.a||'')}${o.d?' · '+fm(o.d):''}</small></span><span class="wvc-p">${WVI.play}</span><span class="wvc-l">BAZAR WAVE</span></span>`}
const stk=id=>`<span class="stkin" data-sid="${id}"><img data-bsrc="/forum/api/stickers/img/${id}" alt="🖼"></span>`;
const WVI={
 note:'<svg class="i" viewBox="0 0 24 24"><path d="M9 18V5l11-2v13"/><circle cx="6.5" cy="18" r="2.5"/><circle cx="17.5" cy="16" r="2.5"/></svg>',
 play:'<svg class="i" viewBox="0 0 24 24"><path fill="currentColor" stroke="none" d="M8.2 5.3v13.4a1 1 0 0 0 1.5.86l10.6-6.7a1 1 0 0 0 0-1.72L9.7 4.44a1 1 0 0 0-1.5.86z"/></svg>',
 pause:'<svg class="i" viewBox="0 0 24 24"><rect x="6" y="5" width="4.2" height="14" rx="1.4" fill="currentColor" stroke="none"/><rect x="13.8" y="5" width="4.2" height="14" rx="1.4" fill="currentColor" stroke="none"/></svg>'};
/* клик по карточке: играть / пауза */
document.addEventListener('click',e=>{const c=e.target.closest('.wvc[data-wv]');if(!c)return;
  e.preventDefault();e.stopPropagation();e.stopImmediatePropagation();
  let o;try{o=b64d(c.dataset.wv)}catch(x){return}
  const t=trOf(o);MU.playTrack(t);try{MU.mount()}catch(x){}setTimeout(sync,80)},true);
document.addEventListener('keydown',e=>{if((e.key==='Enter'||e.key===' ')&&e.target.classList&&e.target.classList.contains('wvc'))e.target.click()});
function sync(){const cs=document.querySelectorAll('.wvc[data-wv]');if(!cs.length)return;
  const cu=MU.cur(),pl=MU.playing();
  cs.forEach(c=>{let id='';try{id=b64d(c.dataset.wv).i}catch(x){}const on=!!cu&&cu.id===id;c.classList.toggle('on',on);c.classList.toggle('playing',on&&pl);
    const p=c.querySelector('.wvc-p');const h=on&&pl?WVI.pause:WVI.play;if(p&&p._h!==h){p._h=h;p.innerHTML=h}})}
setInterval(sync,600);

/* ---------- поделиться ---------- */
async function chatPick(){
  let list=[];try{const r=await api('/chats');list=r.chats.filter(c=>!c.support).map(c=>({t:esc(c.user.name),k:'user',id:c.user.id})).concat((r.groups||[]).filter(g=>g.kind==='group'||g.role==='owner'||g.role==='admin').map(g=>({t:(g.kind==='channel'?'📢 ':'👥 ')+esc(g.title),k:'group',id:g.id})))}catch(e){toast(e.message,1);return null}
  if(!list.length){toast('Нет чатов — сначала начните переписку',1);return null}
  return sheet(list,'Отправить в чат')}
async function sendToChat(t){const c=await chatPick();if(!c)return;
  try{if(c.k==='user')await post_('/messages',{peer:c.id,text:tokOf(t)});else await post_('/groups/send',{gid:c.id,text:tokOf(t)});toast('Трек отправлен')}catch(e){toast(e.message,1)}}
async function shareTrack(t){
  if(!t)return;
  const c=await sheet([{ic:'send',t:'Отправить в чат',k:'chat'},{ic:'plus',t:'Прикрепить к новому посту',k:'post'},{ic:'link',t:'Скопировать ссылку',k:'link'}],t.t+' — '+t.a);
  if(!c)return;
  if(c.k==='chat')sendToChat(t);
  else if(c.k==='post'){ls.set('wv_attach',tokOf(t));location.hash='#/new'}
  else copyText((BASE||location.origin)+'/forum#/wave/'+tokOf(t).slice(7,-2),'Ссылка скопирована')}

/* ---------- экран по ссылке #/wave/… ---------- */
function viewLink(el,enc){let o;try{o=b64d(enc)}catch(e){el.innerHTML=`${head('Трек')}${emptyBox('find','Ссылка повреждена')}`;return}
  const t=trOf(o);
  el.innerHTML=`${head('Трек из BAZAR WAVE')}<div style="padding:8px 16px">${card(enc)}<button class="btn" id="wlP" style="width:100%;margin-top:14px">Слушать</button><button class="btn ghost" data-href="#/music" style="width:100%;margin-top:8px">Открыть BAZAR WAVE</button></div>`;
  $('#wlP',el).onclick=()=>{MU.playTrack(t);try{MU.mount()}catch(x){}}}

/* ---------- метаданные файла (ID3, обложка, длительность) через функции профиля ---------- */
async function readMeta(f){let m={};try{m=await MU.id3(f)}catch(e){}let d=0;try{d=await MU.fileDur(f)}catch(e){}return{title:m.title||'',artist:m.artist||'',cover:m.cover||null,dur:Math.round(d||0)}}
const GEN=[['','Без жанра'],['hiphop','Хип-хоп'],['pop','Поп'],['rock','Рок'],['electronic','Электроника'],['indie','Инди'],['rnb','R&B'],['lounge','Лаунж'],['jazz','Джаз'],['folk','Фолк'],['metal','Метал'],['ambient','Эмбиент']];
/* окно «Загрузить трек» */
function upload(done){
  pickFiles('audio/*,.mp3,.m4a,.aac,.ogg,.oga,.opus,.wav,.flac,.weba',async fs=>{
    const f=fs[0];if(!f)return;
    const meta=await readMeta(f);let cover=meta.cover,cvUrl=cover?URL.createObjectURL(cover):'';
    const bg=document.createElement('div');bg.className='sheet-bg';
    bg.innerHTML=`<div class="sheet wv-up"><div class="sh-m">Новый трек в BAZAR WAVE</div>
    <div class="wv-uh"><button type="button" class="wv-cov" id="wuC" aria-label="Обложка">${cvUrl?`<img src="${cvUrl}" alt="">`:WVI.note+'<small>Обложка</small>'}</button><div style="flex:1;min-width:0"><label class="lbl" style="margin-top:0">Название</label><input class="inp" id="wuT" maxlength="120" value="${esc(meta.title||f.name.replace(/\.[A-Za-z0-9]{2,5}$/,''))}"></div></div>
    <label class="lbl">Исполнитель</label><input class="inp" id="wuA" maxlength="120" value="${esc(meta.artist||(S.me&&S.me.name)||'')}">
    <label class="lbl">Жанр</label><div class="chips" id="wuG">${GEN.map(([k,n])=>`<button type="button" class="chip${k===''?' on':''}" data-g="${k}">${n}</button>`).join('')}</div>
    <p style="color:var(--dim);font-size:.8125rem;margin:12px 2px 0">Трек сразу появится в «От слушателей» у всех. Загружайте только то, на что у вас есть права. ${fsize(f.size)}</p>
    <button class="btn" id="wuGo" type="button" style="width:100%;margin-top:14px">Опубликовать</button></div>`;
    document.body.appendChild(bg);let genre='';
    bg.onclick=e=>{if(e.target===bg){bg.remove()}};
    $('#wuG',bg).onclick=e=>{const b=e.target.closest('.chip');if(!b)return;genre=b.dataset.g;$$('#wuG .chip',bg).forEach(x=>x.classList.toggle('on',x===b))};
    $('#wuC',bg).onclick=()=>pickFiles('image/*',async ims=>{const im=ims[0];if(!im)return;try{const r=await fitImg(im,600,800000);cover=r;if(cvUrl)URL.revokeObjectURL(cvUrl);cvUrl=URL.createObjectURL(r);$('#wuC',bg).innerHTML=`<img src="${cvUrl}" alt="">`}catch(x){toast('Не удалось обработать картинку',1)}});
    $('#wuGo',bg).onclick=async()=>{const b=$('#wuGo',bg);b.disabled=true;b.textContent='Загружаю…';
      try{const fd=new FormData();fd.append('file',f,f.name);fd.append('title',$('#wuT',bg).value.trim());fd.append('artist',$('#wuA',bg).value.trim());fd.append('genre',genre);fd.append('duration',meta.dur);
        if(cover)fd.append('cover',cover,'c.jpg');
        const r=await api('/wave/upload',{method:'POST',form:fd});bg.remove();toast('Трек опубликован в BAZAR WAVE');if(done)done(fromSrv(r.track))}
      catch(e){toast(e.message,1);b.disabled=false;b.textContent='Опубликовать'}}})}

/* ---------- вкладки «От слушателей» и «Мои треки» ---------- */
function tab(body,which,ctx){
  const mine=which==='mine';let genre='',off=0,arr=[],my=ctx.seq(),more=false;
  const gchips=()=>`<div class="mu-chips">${GEN.map(([k,n])=>`<button class="mu-chip${genre===k?' on':''}" data-g="${k}">${n==='Без жанра'?'Все':n}</button>`).join('')}</div>`;
  const head_=`<div class="mu-h"><h3>${mine?'Мои треки':'От слушателей'}</h3><button class="btn sm" id="wvUp">${MU.MI.up}Загрузить</button></div>`;
  body.innerHTML=head_+(mine?'':gchips())+`<div id="wvL">${MU.skel(6)}</div><div id="wvM"></div>`;
  const L=$('#wvL',body),M=$('#wvM',body);
  const rowM=(t,i)=>MU.listHtml([t]).replace('<div class="mu-list">','').replace(/<\/div>$/,'').replace('data-i="0"',`data-i="${i}"`);
  const draw=()=>{
    if(!arr.length){L.innerHTML=`<div class="empty" style="padding:26px 18px">${mine?'Вы пока ничего не загрузили.<br>Нажмите «Загрузить» — трек сразу появится в BAZAR WAVE у всех.':'Пока здесь пусто.<br>Станьте первым — загрузите свой трек!'}</div>`;M.innerHTML='';return}
    L.innerHTML=`<div class="mu-list">${arr.map((t,i)=>{let h=rowM(t,i);if(t.mine)h=h.replace(/<button class="mu-lk mu-shb"/,'<button class="mu-lk" data-wm="1" aria-label="Изменить">'+WVI.dots+'</button><button class="mu-lk mu-shb"');return h}).join('')}</div>`;
    M.innerHTML=(arr.length?`<div style="display:flex;gap:8px;margin:10px 0"><button class="btn sm" id="wvAll">${MU.MI.play}Слушать всё</button><button class="btn sm ghost" id="wvSh">${MU.MI.shuf}</button></div>`:'')+(more?'<div class="pad" style="text-align:center"><button class="btn ghost more-btn" id="wvMore">Показать ещё</button></div>':'');
    const a=$('#wvAll',M),h=$('#wvSh',M);if(a)a.onclick=()=>MU.start(arr,0);if(h)h.onclick=()=>MU.start(MU.shuffled(arr),0)};
  const load=async(append)=>{
    try{const q=new URLSearchParams({tab:mine?'mine':'new',offset:append?off:0});if(genre)q.set('genre',genre);
      const d=await api('/wave/list?'+q);if(my!==ctx.seq())return;
      const l=d.tracks.map(fromSrv);arr=append?arr.concat(l):l;off=arr.length;more=d.more;draw()}
    catch(e){if(my===ctx.seq())L.innerHTML=`<div class="empty" style="padding:24px">Не удалось загрузить.<br><br><button class="btn ghost" id="wvRe">Повторить</button></div>`,$('#wvRe',L).onclick=()=>load()}};
  body.onclick=async e=>{
    const g=e.target.closest('.mu-chip[data-g]');if(g){genre=g.dataset.g;$$('.mu-chip',body).forEach(x=>x.classList.toggle('on',x===g));L.innerHTML=MU.skel(6);load();return}
    if(e.target.closest('#wvUp')){upload(()=>load());return}
    if(e.target.closest('#wvMore')){load(true);return}
    const r=e.target.closest('.mu-row');if(!r||!L.contains(r))return;const t=arr[+r.dataset.i];if(!t)return;
    if(e.target.closest('[data-wm]')){e.stopPropagation();manage(t,()=>load());return}
    if(e.target.closest('.mu-shb')){e.stopPropagation();shareTrack(t);return}
    if(e.target.closest('.mu-lk')){e.stopPropagation();MU.toggleLike(t);e.target.closest('.mu-lk').classList.toggle('on',MU.isLiked(t.id));return}
    MU.playList(arr,+r.dataset.i);
    api('/wave/play',{method:'POST',body:{id:t.wid}}).catch(()=>{})};
  load()}
WVI.dots='<svg class="i" viewBox="0 0 24 24"><circle cx="5" cy="12" r="1.4"/><circle cx="12" cy="12" r="1.4"/><circle cx="19" cy="12" r="1.4"/></svg>';
async function manage(t,done){
  const c=await sheet([{ic:'pencil',t:'Изменить название',k:'e'},{ic:'trash',t:'Удалить трек',k:'d',bad:true}],t.t);if(!c)return;
  try{if(c.k==='e'){const n=prompt('Название',t.t);if(n===null)return;const a=prompt('Исполнитель',t.a);if(a===null)return;await post_('/wave/edit',{id:t.wid,title:n,artist:a,genre:t.genre||''});toast('Сохранено')}
    else if(await confirmBox('Удалить «'+t.t+'» из BAZAR WAVE?')){await post_('/wave/delete',{id:t.wid});toast('Трек удалён')}
    done()}catch(e){toast(e.message,1)}}

/* ---------- выбор трека для поста / чата ---------- */
function pickTrack(onPick){
  const bg=document.createElement('div');bg.className='sheet-bg pm-pk';
  bg.innerHTML=`<div class="sheet pm-sheet"><div class="sh-m">Трек из BAZAR WAVE</div><div class="mu-search" style="margin:0 6px">${IC.search}<input class="inp" type="search" placeholder="Трек или исполнитель" enterkeyhint="search" autocomplete="off" autocapitalize="off" spellcheck="false"></div><div class="mu-tabs" style="padding:12px 6px 4px"><button class="tab on" data-t="likes">Любимое</button><button class="tab" data-t="mine">Мои</button><button class="tab" data-t="new">От слушателей</button></div><div class="pm-pkl"></div></div>`;
  document.body.appendChild(bg);
  const box=$('.pm-pkl',bg),inp=$('input',bg),tabs=$('.mu-tabs',bg);let tb='likes',arr=[],seq=0,tm=0;
  const row=(t,i)=>`<div class="mu-row" data-i="${i}">${MU.cover(t)}<span class="mu-ti"><b>${esc(t.t)}</b><small>${esc(t.a)}</small></span><span class="mu-dur">${t.d?fm(t.d):''}</span><button class="mu-lk pm-plus" data-add="1" aria-label="Выбрать">${IC.plus}</button></div>`;
  const show=(l,empty)=>{arr=l;box.innerHTML=l.length?`<div class="mu-list">${l.map(row).join('')}</div>`:`<div class="empty" style="padding:28px 12px">${empty}</div>`};
  async function draw(){const my=++seq,q=inp.value.trim();tabs.style.display=q?'none':'';if(q.length===1)return;
    $$('.tab',tabs).forEach(b=>b.classList.toggle('on',b.dataset.t===tb));
    if(!q&&tb==='likes'){show(MU.likes(),'Отмечайте треки сердечком в BAZAR WAVE — они появятся здесь');return}
    box.innerHTML=MU.skel(5);
    try{let l=[];
      if(q){const[y,w]=await Promise.allSettled([MU.searchAll(q,20),api('/wave/list?q='+encodeURIComponent(q))]);
        l=(w.status==='fulfilled'?w.value.tracks.map(fromSrv):[]).concat(y.status==='fulfilled'?y.value:[])}
      else l=(await api('/wave/list?tab='+tb)).tracks.map(fromSrv);
      if(my===seq)show(l,q?'Ничего не нашлось':tb==='mine'?'Вы ещё ничего не загрузили':'Пока пусто')}
    catch(e){if(my===seq)box.innerHTML='<div class="empty" style="padding:28px 12px">Не удалось загрузить</div>'}}
  $$('.tab',tabs).forEach(b=>b.onclick=()=>{tb=b.dataset.t;draw()});
  inp.oninput=()=>{clearTimeout(tm);tm=setTimeout(draw,450)};
  bg.onclick=e=>{if(e.target===bg){bg.remove();return}const r=e.target.closest('.mu-row');if(!r)return;const t=arr[+r.dataset.i];if(!t)return;bg.remove();onPick(t)};
  draw()}
return{tokOf,trOf,card,stk,shareTrack,upload,tab,pickTrack,viewLink,sendToChat,fromSrv,fm}})();
