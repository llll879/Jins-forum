/* ===== секретные чаты со сквозным шифрованием (tools/secret/secret.js) =====
   Всё шифрование — здесь, на устройстве. Сервер хранит только шифртекст (см. forum_secret.py).
   • ключи: своя пара ECDH P-256 на КАЖДЫЙ чат; приватный ключ в IndexedDB как non-extractable CryptoKey — его нельзя «достать» из JS;
   • общий секрет → HKDF → две цепочки (туда / обратно); на каждое сообщение свой ключ (HMAC-ратчет), использованный стирается;
   • AES-256-GCM, в AAD — чат, отправитель и номер сообщения; текст добивается до кратного 128 байт (длина не видна);
   • вложения шифруются отдельным ключом ДО загрузки, ключ лежит внутри зашифрованного сообщения;
   • отпечаток ключа: сверьте его с собеседником другим каналом — так проверяется, что сервер не подменил ключи;
   • чат живёт на этом устройстве (как в Telegram): история хранится в IndexedDB этого устройства. */
const SEC=(()=>{
const te=new TextEncoder(),td=new TextDecoder(),S_=crypto.subtle;
const b64e=b=>{b=new Uint8Array(b);let s='';for(let i=0;i<b.length;i+=0x8000)s+=String.fromCharCode.apply(null,b.subarray(i,i+0x8000));return btoa(s).replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,'')};
const b64d=s=>{s=String(s).replace(/-/g,'+').replace(/_/g,'/');s+='='.repeat((4-s.length%4)%4);const r=atob(s),o=new Uint8Array(r.length);for(let i=0;i<r.length;i++)o[i]=r.charCodeAt(i);return o};
const LOCK='<svg class="i" viewBox="0 0 24 24"><rect x="4.5" y="10.5" width="15" height="10" rx="2.5"/><path d="M8 10.5V8a4 4 0 0 1 8 0v2.5"/></svg>';
const ok=()=>!!(window.crypto&&crypto.subtle&&window.indexedDB);

/* ---------- хранилище на устройстве ---------- */
let dbp=null;
const db=()=>dbp||(dbp=new Promise((res,rej)=>{const r=indexedDB.open('bazar_e2e',1);r.onupgradeneeded=()=>r.result.createObjectStore('chats',{keyPath:'id'});r.onsuccess=()=>res(r.result);r.onerror=()=>rej(r.error)}));
const idb=async(mode,fn)=>{const d=await db();return new Promise((res,rej)=>{const t=d.transaction('chats',mode),st=t.objectStore('chats'),rq=fn(st);t.oncomplete=()=>res(rq&&rq.result);t.onerror=()=>rej(t.error);t.onabort=()=>rej(t.error)})};
const getSt=id=>idb('readonly',s=>s.get(id));
const putSt=st=>idb('readwrite',s=>s.put(st));
const delSt=id=>idb('readwrite',s=>s.delete(id));
const locks=new Map();
const withLock=(id,fn)=>{const p=(locks.get(id)||Promise.resolve()).then(fn,fn);locks.set(id,p.catch(()=>{}));return p};

/* ---------- криптография ---------- */
async function genPair(){const kp=await S_.generateKey({name:'ECDH',namedCurve:'P-256'},false,['deriveBits']);return{priv:kp.privateKey,pub:b64e(await S_.exportKey('raw',kp.publicKey))}}
async function chains(priv,peerPub,chatId,initiator){
  const peer=await S_.importKey('raw',b64d(peerPub),{name:'ECDH',namedCurve:'P-256'},false,[]);
  const bits=await S_.deriveBits({name:'ECDH',public:peer},priv,256);
  const hk=await S_.importKey('raw',bits,'HKDF',false,['deriveBits']);
  const out=new Uint8Array(await S_.deriveBits({name:'HKDF',hash:'SHA-256',salt:te.encode('bazar-e2e-v1:'+chatId),info:te.encode('chains')},hk,512));
  const a=out.slice(0,32),b=out.slice(32);return initiator?{send:a,recv:b}:{send:b,recv:a}}
async function hmac(key,byte){const k=await S_.importKey('raw',key,{name:'HMAC',hash:'SHA-256'},false,['sign']);return new Uint8Array(await S_.sign('HMAC',k,new Uint8Array([byte])))}
const ratchet=async ck=>({mk:await hmac(ck,1),next:await hmac(ck,2)});
async function msgKey(mk){const hk=await S_.importKey('raw',mk,'HKDF',false,['deriveBits']);
  const o=new Uint8Array(await S_.deriveBits({name:'HKDF',hash:'SHA-256',salt:new Uint8Array(32),info:te.encode('msg')},hk,352));
  return{key:await S_.importKey('raw',o.slice(0,32),'AES-GCM',false,['encrypt','decrypt']),iv:o.slice(32,44)}}
const aad=(cid,from,n)=>te.encode(cid+':'+from+':'+n);
const PAD=128;
async function seal(mk,cid,from,n,obj){let pt=te.encode(JSON.stringify(obj));const len=Math.ceil((pt.length+1)/PAD)*PAD,p=new Uint8Array(len);p.fill(32);p.set(pt);
  const {key,iv}=await msgKey(mk);return new Uint8Array(await S_.encrypt({name:'AES-GCM',iv,additionalData:aad(cid,from,n)},key,p))}
async function open_(mk,cid,from,n,ct){const {key,iv}=await msgKey(mk);
  const pt=await S_.decrypt({name:'AES-GCM',iv,additionalData:aad(cid,from,n)},key,ct);return JSON.parse(td.decode(pt))}
/* вложения: случайный ключ на файл */
async function sealBlob(buf){const k=await S_.generateKey({name:'AES-GCM',length:256},true,['encrypt']),iv=crypto.getRandomValues(new Uint8Array(12));
  const ct=await S_.encrypt({name:'AES-GCM',iv},k,buf);return{ct:new Uint8Array(ct),key:b64e(await S_.exportKey('raw',k)),iv:b64e(iv)}}
async function openBlob(ct,key,iv){const k=await S_.importKey('raw',b64d(key),'AES-GCM',false,['decrypt']);return new Uint8Array(await S_.decrypt({name:'AES-GCM',iv:b64d(iv)},k,ct))}
/* отпечаток: SHA-256 от двух открытых ключей (по порядку: инициатор, принявший) */
const EMJ='🐶🐱🦊🐻🐼🐸🐵🐔🦄🐝🦋🐢🐙🐬🌵🍀🌸🌈🔥⭐🍎🍉🍕🚀⚽🎸🎲💎🔑🎈🎁⚡'.match(/./gu);
async function fprint(a,b){const h=new Uint8Array(await S_.digest('SHA-256',te.encode(a+'|'+b)));
  const hex=[...h.slice(0,16)].map(x=>x.toString(16).padStart(2,'0')).join('').toUpperCase().match(/.{4}/g).join(' ');
  const em=[...h.slice(16,22)].map(x=>EMJ[x%EMJ.length]).join(' ');return{hex,em}}

/* ---------- создание / принятие ---------- */
async function start(peer){
  if(!ok()){toast('Секретные чаты недоступны в этом браузере',1);return}
  try{const kp=await genPair(),r=await post_('/secret/start',{peer,pub:kp.pub});
    await putSt({id:r.id,role:'a',priv:kp.priv,pub:kp.pub,state:'pending',hist:[],lastId:0,sendN:0,recvN:0,skipped:{},ttl:0});
    toast('Запрос отправлен — ждём, пока собеседник примет');location.hash='#/sc/'+r.id}
  catch(e){toast(e.message,1)}}
async function accept(c){
  const kp=await genPair();
  await post_('/secret/accept',{id:c.id,pub:kp.pub});
  const ch=await chains(kp.priv,c.a_pub,c.id,false);
  await putSt({id:c.id,role:'b',priv:kp.priv,pub:kp.pub,peerPub:c.a_pub,state:'active',send:b64e(ch.send),recv:b64e(ch.recv),sendN:0,recvN:0,skipped:{},hist:[],lastId:0,ttl:0})}
/* инициатор: собеседник принял — считаем цепочки */
async function activate(st,bPub){
  const ch=await chains(st.priv,bPub,st.id,true);
  st.peerPub=bPub;st.send=b64e(ch.send);st.recv=b64e(ch.recv);st.state='active';await putSt(st);return st}

/* ---------- отправка / приём ---------- */
async function sendPayload(st,obj,meId){
  return withLock(st.id,async()=>{
    st=await getSt(st.id);const n=st.sendN,r=await ratchet(b64d(st.send));
    st.send=b64e(r.next);st.sendN=n+1;await putSt(st);                    // сначала стираем ключ, потом отправляем
    const ct=await seal(r.mk,st.id,meId,n,obj);
    const res=await post_('/secret/send',{id:st.id,n,ct:b64e(ct),ttl:st.ttl||0});
    st=await getSt(st.id);
    st.hist.push({sid:res.id,n,from:meId,ts:Date.now()/1000,exp:st.ttl?Date.now()/1000+st.ttl:null,p:obj});await putSt(st);return st})}
async function receive(st,m,meId){
  const key=m.n;
  if(m.from===meId){                                                        // своё сообщение: читаем из локальной истории
    return null}
  let mk=null;
  if(st.skipped[key]){mk=b64d(st.skipped[key]);delete st.skipped[key]}
  else if(m.n>=st.recvN){
    if(m.n-st.recvN>300)throw new Error('gap');
    let ck=b64d(st.recv);
    while(st.recvN<m.n){const r=await ratchet(ck);st.skipped[st.recvN]=b64e(r.mk);ck=r.next;st.recvN++}
    const r=await ratchet(ck);mk=r.mk;st.recv=b64e(r.next);st.recvN=m.n+1;
    const ks=Object.keys(st.skipped);if(ks.length>300)delete st.skipped[ks[0]]}
  else throw new Error('old');
  return open_(mk,st.id,m.from,m.n,b64d(m.ct))}
async function pull(st,meId){
  const d=await api('/secret/messages?id='+st.id+'&after='+(st.lastId||0));
  let changed=false;
  if(st.state==='pending'&&d.state==='active'&&d.b_pub){st=await activate(st,d.b_pub);changed=true}
  if(st.state!=='active')return{st,changed,d};
  st=await withLock(st.id,async()=>{
    let cur=await getSt(st.id);
    for(const m of d.msgs){
      if(cur.hist.some(h=>h.sid===m.id)){cur.lastId=Math.max(cur.lastId||0,m.id);continue}
      if(m.from===meId){cur.lastId=Math.max(cur.lastId||0,m.id);
        if(!cur.hist.some(h=>h.from===meId&&h.n===m.n))cur.hist.push({sid:m.id,n:m.n,from:meId,ts:m.ts,exp:m.exp,p:{t:'x'}});changed=true;continue}
      let p;try{p=await receive(cur,m,meId)}catch(e){p={t:'bad'}}
      cur.hist.push({sid:m.id,n:m.n,from:m.from,ts:m.ts,exp:m.exp,p});cur.lastId=Math.max(cur.lastId||0,m.id);changed=true}
    if(changed)await putSt(cur);return cur});
  return{st,changed,d}}

/* ---------- список в «Чатах» ---------- */
async function fillList(box){
  if(!box||!ok())return;
  let list=[];try{list=(await api('/secret/list')).chats}catch(e){return}
  if(!box.isConnected)return;
  box.innerHTML=list.length?`<div class="sec">Секретные чаты</div>`+list.map(c=>{
    const sub=c.state==='pending'?(c.initiator?'Ждём ответа…':'Хочет начать секретный чат'):'Сквозное шифрование';
    return `<div class="crow sc-row" data-href="#/sc/${c.id}">${av(c.peer,'l')}<span class="t"><b><span class="sc-lk">${LOCK}</span>${esc(c.peer.name)}</b><small>${sub}</small></span><span class="r">${c.state==='pending'&&!c.initiator?'<span class="dot"></span>':''}</span></div>`}).join(''):''}

/* ---------- экран секретного чата ---------- */
const TTLS=[[0,'Выключено'],[60,'1 минута'],[3600,'1 час'],[86400,'1 день'],[604800,'1 неделя']];
const ttlName=s=>(TTLS.find(x=>x[0]===s)||[0,'Выключено'])[1];
async function viewChat(el,id){
  if(!ok()){el.innerHTML=`${head('Секретный чат')}${emptyBox('find','Этот браузер не поддерживает шифрование (нужен HTTPS и WebCrypto)')}`;return}
  const me=S.me.id;let list=(await api('/secret/list')).chats,c=list.find(x=>x.id===id);
  if(!c){el.innerHTML=`${head('Секретный чат','',"location.hash='#/chats'")}${emptyBox('find','Чат не найден или закрыт')}`;return}
  let st=await getSt(id);
  const hdr=`<div class="chat-h"><button class="ib round" onclick="location.hash='#/chats'">${IC.back}</button><div style="flex:1;display:flex;align-items:center;gap:12px;min-width:0" data-href="#/u/${c.peer.id}">${av(c.peer,'m')}<div style="min-width:0"><b class="sc-t"><span class="sc-lk">${LOCK}</span>${esc(c.peer.name)}</b><small class="sc-s" style="display:block;color:var(--dim)">Секретный чат</small></div></div><button class="ib" id="scM" type="button" aria-label="Меню">${IC.more}</button></div>`;
  const note=(title,txt,btns)=>{el.innerHTML=`<div class="chat">${hdr}<div class="sc-note"><span class="sc-big">${LOCK}</span><h3>${title}</h3><p>${txt}</p>${btns||''}</div></div>`;wireMenu()};
  const closeChat=async()=>{if(!await confirmBox('Закрыть секретный чат? Все сообщения удалятся у обоих, ключи будут стёрты.'))return;
    try{await post_('/secret/close',{id});await delSt(id);location.hash='#/chats'}catch(e){toast(e.message,1)}};
  function wireMenu(){const b=$('#scM',el);if(b)b.onclick=async()=>{
    const items=[];if(st&&st.state==='active')items.push({ic:'verified',t:'Проверить ключ',k:'fp'},{ic:'clock',t:'Автоудаление: '+ttlName(st.ttl||0),k:'ttl'});
    items.push({ic:'trash',t:'Закрыть и удалить чат',k:'x',bad:true});
    const r=await sheet(items,'Секретный чат');if(!r)return;
    if(r.k==='x')closeChat();
    else if(r.k==='ttl'){const t=await sheet(TTLS.map(([v,n])=>({t:n,k:v})),'Автоудаление новых сообщений');if(t&&st){st=await getSt(id);st.ttl=t.k;await putSt(st);toast('Автоудаление: '+ttlName(st.ttl))}}
    else if(r.k==='fp'){const f=await fprint(c.a_pub||st.pub,c.b_pub||st.peerPub);
      await sheet([{t:'<div style="text-align:center;font-family:monospace;font-size:1.05rem;letter-spacing:1px;line-height:1.7">'+f.hex.replace(/(.{19}) (.+)/,'$1<br>$2')+'<br><span style="font-size:1.6rem;letter-spacing:6px">'+f.em+'</span></div><div style="color:var(--dim);font-size:.8125rem;text-align:center;margin-top:8px;white-space:normal">Сравните с тем, что видит '+esc(c.peer.name)+', — лично или по звонку. Если совпало, посторонние ключи не подменялись.</div>',k:'ok'}],'Отпечаток ключа')}}}
  /* 1) ещё не принят */
  if(c.state==='pending'&&!c.initiator){
    note('Запрос на секретный чат',esc(c.peer.name)+' хочет начать переписку со сквозным шифрованием. Сообщения читаются только на двух устройствах — вашем и его.','<div style="display:flex;gap:10px;justify-content:center"><button class="btn" id="scA">Принять</button><button class="btn ghost" id="scD">Отклонить</button></div>');
    $('#scA',el).onclick=async()=>{try{await accept(c);render()}catch(e){toast(e.message,1)}};
    $('#scD',el).onclick=async()=>{try{await post_('/secret/close',{id});location.hash='#/chats'}catch(e){toast(e.message,1)}};return}
  if(c.state==='pending'){
    note('Ждём собеседника','Чат начнёт работать, когда '+esc(c.peer.name)+' примет запрос. Ключи создаются на устройствах — сервер их не видит.','');
    const t=setInterval(async()=>{if(!el.isConnected){clearInterval(t);return}try{const l=(await api('/secret/list')).chats.find(x=>x.id===id);if(l&&l.state==='active'){clearInterval(t);render()}}catch(e){}},3000);return}
  /* 2) активен, но ключей на этом устройстве нет */
  if(!st||st.state!=='active'){
    if(st&&st.state==='pending'&&c.b_pub){st=await activate(st,c.b_pub)}
    else{note('Чат на другом устройстве','Секретный чат привязан к устройству, где он был создан, — здесь прочитать его нельзя. Это защита: ключи никогда не покидают устройство.','<button class="btn bad" id="scX">Закрыть чат</button>');$('#scX',el).onclick=closeChat;return}}
  /* 3) переписка */
  el.innerHTML=`<div class="chat sc">${hdr}<div class="chat-log" id="scLog"></div><div class="cform" id="scForm"><button class="attb" id="scAtt" type="button" aria-label="Прикрепить">${IC.clip}</button><button class="attb" id="scEmo" type="button" aria-label="Эмодзи">${IC.smile}</button><textarea id="scTxt" rows="1" maxlength="3000" placeholder="Секретное сообщение…"></textarea><button class="send" id="scSend" disabled>${IC.send}</button></div></div>`;
  wireMenu();
  const log=$('#scLog',el),ta=$('#scTxt',el),sb=$('#scSend',el);
  const urls=[];el._scUrls=urls;
  const clock_=ts=>new Date(ts*1000).toLocaleTimeString('ru-RU',{hour:'2-digit',minute:'2-digit'});
  let shown='';
  async function paint(){
    st=await getSt(id);const now=Date.now()/1000;
    const hist=st.hist.filter(h=>!h.exp||h.exp>now).sort((a,b)=>(a.sid||0)-(b.sid||0));
    const sig=hist.map(h=>h.sid+':'+h.p.t).join(',')+(st.ttl||0);if(sig===shown)return;shown=sig;
    const near=log.scrollHeight-log.scrollTop-log.clientHeight<140;
    const parts=[`<div class="sc-hint"><span class="sc-lk">${LOCK}</span>Сообщения защищены сквозным шифрованием.${st.ttl?'<br>Автоудаление: '+ttlName(st.ttl):''}</div>`];
    for(const h of hist){const mine=h.from===me,p=h.p;let body='';
      if(p.t==='m')body=fmt(p.x||'');
      else if(p.t==='f')body=p.k==='image'?`<div class="scimg" data-sf="${h.sid}"><span class="spin"></span></div>`:`<a class="fcard scf" data-sf="${h.sid}" href="#"><span class="fi">${esc(fileExt(p.name))}</span><span class="ft"><b>${esc(p.name)}</b><small>${fsize(p.size)} · зашифровано</small></span><span class="fd">${IC.download}</span></a>`;
      else if(p.t==='x')body='<i style="opacity:.7">🔒 Отправлено с другого устройства</i>';
      else body='<i style="opacity:.7">🔒 Не удалось расшифровать</i>';
      parts.push(`<div class="mrow ${mine?'me':''}" data-sid="${h.sid}"><div class="msg ${mine?'me':''}">${body}<small>${clock_(h.ts)}${h.exp?' · ⏱':''}</small></div></div>`)}
    log.innerHTML=parts.join('');
    if(near||!log._init){log.scrollTop=log.scrollHeight;log._init=1}
    for(const n of $$('.scimg[data-sf]',log)){const h=hist.find(x=>x.sid==n.dataset.sf);if(h)loadImg(n,h.p)}}
  const blobCache=new Map();
  async function fetchPlain(p){const k=p.b;if(blobCache.has(k))return blobCache.get(k);
    const r=await fetch(BASE+'/forum/api/secret/blob/'+p.b,{headers:{Authorization:'Bearer '+S.token}});if(!r.ok)throw new Error('http');
    const pt=await openBlob(new Uint8Array(await r.arrayBuffer()),p.key,p.iv);blobCache.set(k,pt);return pt}
  async function loadImg(n,p){try{const pt=await fetchPlain(p),mime=/^image\/(jpeg|png|webp|gif)$/.test(p.mime)?p.mime:'image/jpeg',u=URL.createObjectURL(new Blob([pt],{type:mime}));urls.push(u);
    n.innerHTML=`<img src="${u}" alt="">`;n.dataset.big=u}catch(e){n.innerHTML='<i style="opacity:.7">🔒 Вложение недоступно</i>'}}
  log.onclick=async e=>{
    const im=e.target.closest('.scimg[data-big]');if(im){const d=document.createElement('div');d.className='lb';const i=document.createElement('img');i.src=im.dataset.big;d.appendChild(i);d.onclick=()=>d.remove();document.body.appendChild(d);return}
    const f=e.target.closest('a.scf[data-sf]');if(f){e.preventDefault();const h=st.hist.find(x=>x.sid==f.dataset.sf);if(!h)return;
      try{toast('Расшифровываю…');const pt=await fetchPlain(h.p),u=URL.createObjectURL(new Blob([pt],{type:'application/octet-stream'})),a=document.createElement('a');a.href=u;a.download=h.p.name||'file';document.body.appendChild(a);a.click();setTimeout(()=>{a.remove();URL.revokeObjectURL(u)},4000)}catch(x){toast('Не удалось открыть вложение',1)}}};
  /* опрос сервера */
  let busy=false,idsAt=0;
  const tick=async()=>{if(busy||!el.isConnected||document.hidden)return;busy=true;
    try{const r=await pull(st,me);st=r.st;
      if(r.d.state==='closed'){location.hash='#/chats';return}
      if(Date.now()-idsAt>9000&&st.hist.length){idsAt=Date.now();
        const sids=st.hist.filter(h=>h.sid).map(h=>h.sid).slice(-300),a=await api('/secret/ids?id='+id+'&ids='+sids.join(','));const alive=new Set(a.alive);
        const cur=await getSt(id),before=cur.hist.length;cur.hist=cur.hist.filter(h=>!h.sid||alive.has(h.sid)||h.sid>(cur.lastId||0));
        const now=Date.now()/1000;cur.hist=cur.hist.filter(h=>!h.exp||h.exp>now);if(cur.hist.length!==before)await putSt(cur)}
      await paint()}catch(e){}finally{busy=false}};
  await tick();
  const iv=setInterval(()=>{if(!el.isConnected){clearInterval(iv);urls.forEach(u=>URL.revokeObjectURL(u));return}tick()},2200);
  /* ввод */
  ta.oninput=()=>{sb.disabled=!ta.value.trim();ta.style.height='52px';ta.style.height=Math.min(Math.max(ta.scrollHeight,52),120)+'px'};
  sb.addEventListener('pointerdown',e=>e.preventDefault());
  const out=async obj=>{try{await sendPayload(st,obj,me);await paint();log.scrollTop=log.scrollHeight}catch(e){toast(e.message||'Не удалось отправить',1)}};
  sb.onclick=()=>{const t=ta.value.trim();if(!t)return;ta.value='';ta.oninput();out({t:'m',x:t})};
  ta.onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey&&window.innerWidth>700){e.preventDefault();sb.click()}};
  $('#scEmo',el).onclick=()=>KB.toggle({form:$('#scForm',el),ta,btn:$('#scEmo',el),emojiOnly:true,emoji:t=>insertAtCaret(ta,t)});
  $('#scAtt',el).onclick=()=>pickFiles('',async fs=>{for(let f of fs){
    if(f.size>11*1048576){toast('«'+f.name+'» больше 11 МБ',1);continue}
    try{toast('Шифрую и загружаю…');const img=kindOf(f)==='image';if(img)f=await compress(f);
      const sl=await sealBlob(await f.arrayBuffer()),fd=new FormData();fd.append('id',id);fd.append('file',new Blob([sl.ct]),'b');
      const r=await api('/secret/blob',{method:'POST',form:fd});
      await out({t:'f',k:img?'image':'file',name:(f.name||'file').slice(0,120),mime:f.type||'',size:f.size,b:r.id,key:sl.key,iv:sl.iv})}
    catch(e){toast(e.message,1)}}})}
return{start,viewChat,fillList,ok,LOCK}})();
