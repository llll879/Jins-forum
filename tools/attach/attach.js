/* ===== вложения в комментариях (фото, видео, голосовые, стикеры, GIF, эмодзи) и страница Premium (tools/attach/attach.js) ===== */
const CMX=(()=>{
const pth=id=>'/forum/api/cmedia/'+id;
/* медиа под текстом комментария */
function html(c){const m=(c&&c.media)||[];if(!m.length)return '';
  return '<div class="cmx">'+m.map(x=>{
    if(x.k==='image')return `<div class="cmm"><img data-bsrc="${pth(x.id)}" data-lb="${pth(x.id)}" alt=""></div>`;
    if(x.k==='video')return `<div class="cmm"><video class="cmv" controls playsinline preload="metadata" src="${BASE+pth(x.id)}#t=0.1"></video></div>`;
    if(x.k==='voice')return KV.bubble('msg cvm',{id:'cm'+x.id,url:BASE+pth(x.id),dur:x.dur,wave:x.wave,heard:true,mine:false});
    return ''}).join('')+'</div>'}
const bind=root=>{try{KV.bind(root)}catch(e){}};
/* форма комментария: прикрепить фото/видео, эмодзи/стикеры/GIF, голосовое */
function composer(el,ta,sb,o){
  const files=[],att=$('#cAtt',el),form=$('#cForm',el);
  const draw=()=>{att.hidden=!files.length;
    att.innerHTML=files.map((f,i)=>{const u=f._u||(f._u=URL.createObjectURL(f));return `<div class="cmp">${kindOf(f)==='video'?`<video src="${u}#t=0.1" muted playsinline preload="metadata"></video>`:`<img src="${u}" alt="">`}<button type="button" data-x="${i}" aria-label="Убрать">✕</button></div>`}).join('');
    ta.dispatchEvent(new Event('input'))};
  att.onclick=e=>{const b=e.target.closest('[data-x]');if(!b)return;const f=files.splice(+b.dataset.x,1)[0];if(f&&f._u)URL.revokeObjectURL(f._u);draw()};
  $('#cClip',el).onclick=()=>pickFiles('image/*,video/mp4,video/webm,video/quicktime',async fs=>{
    for(const f of fs){if(files.length>=4){toast('Не больше 4 вложений',1);break}
      const k=kindOf(f);if(k==='file'){toast('«'+f.name+'» — нужно фото или видео',1);continue}
      if(k==='video'&&f.size>12*1048576){toast('Видео в комментарии — до 12 МБ',1);continue}
      files.push(k==='image'?await compress(f):f)}
    draw()});
  const build=(text,extra)=>{const fd=new FormData();fd.append('post_id',o.post.id);if(text)fd.append('body',text);const pr=o.parent();if(pr)fd.append('parent_id',pr);
    (extra&&extra.files||[]).forEach(f=>fd.append('img',f,f.name||'a.jpg'));if(extra&&extra.gif)fd.append('gif',extra.gif);return fd};
  let busy=false;
  const post=async(fd)=>{if(busy)return;busy=true;sb.disabled=true;
    try{await retryTF(()=>api('/comment',{method:'POST',form:fd}));files.splice(0).forEach(f=>{if(f._u)URL.revokeObjectURL(f._u)});KB.close();o.done()}
    catch(e){toast(e.message,1);busy=false;ta.dispatchEvent(new Event('input'))}};
  KB.SVG&&0;
  $('#cEmo',el).onclick=()=>KB.toggle({form,ta,btn:$('#cEmo',el),gifSend:ref=>post(build('',{gif:ref})),
    emoji:t=>insertAtCaret(ta,t),sticker:id=>post(build('[[stk:'+id+']]'))});
  try{KV.attach({form,ta,sendBtn:sb,send:async r=>{const fd=build('');
    if(r.kind==='video')fd.append('img',r.blob,'circle.'+r.ext);else{fd.append('voice',r.blob,'voice.'+r.ext);fd.append('voice_dur',r.dur);fd.append('voice_wave',r.wave)}
    await retryTF(()=>api('/comment',{method:'POST',form:fd}));o.done()},typing:()=>{},nowMeta:()=>''})}catch(e){}
  return{has:()=>files.length>0,send:text=>post(build(text,{files}))}}
return{html,bind,composer}})();

/* ---------- BAZAR Premium ---------- */
async function viewPremium(el){
  const d=await api('/premium');
  const until=d.until?new Date(d.until*1000).toLocaleDateString('ru-RU'):'';
  el.innerHTML=`${head('BAZAR Premium')}<div class="prm"><div class="prm-h"><span class="prem big">✦</span><h2>BAZAR Premium</h2><p>${d.active?'Активен до <b>'+until+'</b>':'Больше места, больше музыки и свой стиль'}</p></div>
  <div class="prm-l">${d.perks.map(x=>`<div class="grow glass"><span class="t"><b>${esc(x.t)}${x.soon?' <small style="color:var(--dim)">· скоро</small>':''}</b><small>${esc(x.d)}</small></span></div>`).join('')}</div>
  ${d.active?'':`<p class="prm-n">Premium выдаёт команда проекта. Напишите разработчику — подключим вам или вашему сообществу.</p>`}
  ${S.me.staff?`<div class="sec">Для админов</div><div style="padding:0 16px"><input class="inp" id="pgU" inputmode="numeric" placeholder="ID пользователя"><input class="inp" id="pgD" inputmode="numeric" placeholder="Дней (0 — забрать)" style="margin-top:8px"><button class="btn" id="pgGo" style="width:100%;margin-top:10px">Выдать</button></div>`:''}</div>`;
  const g=$('#pgGo',el);if(g)g.onclick=async()=>{try{await post_('/premium/grant',{user_id:+$('#pgU',el).value,days:+$('#pgD',el).value||0});toast('Готово')}catch(e){toast(e.message,1)}}}
