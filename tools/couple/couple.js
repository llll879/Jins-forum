/* ===== «Моя пара» и подарки в чате (tools/couple/couple.js, бэкенд — forum_couple.py) =====
   • CPL.profile(box, id, own) — карточка пары в профиле (у всех, кто смотрит; свою можно открыть и настроить).
   • viewCouple(el) — экран «Моя пара» (#/couple): предложение, дни вместе, уровень, отметка «Мы вместе» и серия 🔥,
     задания дня, бонусы по уровням, темы карточки, свой статус, скрыть карточку, расстаться.
   • giftBubble(g, mine, meta) — карточка подарка в переписке (сообщение со вложенным подарком приходит с сервера в m.gift). */
const CPL=(()=>{
  const fd=iso=>iso?new Date(iso+'T00:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'long',year:'numeric'}):'';
  const dn=n=>n+' '+plural(n,'день','дня','дней');
  const HR='<svg class="i" viewBox="0 0 24 24"><path d="M12 20.5s-8-4.9-8-11a4.6 4.6 0 0 1 8-3 4.6 4.6 0 0 1 8 3c0 6.1-8 11-8 11z"/></svg>';
  const HRF='<svg class="i f" viewBox="0 0 24 24"><path fill="currentColor" stroke="none" d="M12 20.5s-8-4.9-8-11a4.6 4.6 0 0 1 8-3 4.6 4.6 0 0 1 8 3c0 6.1-8 11-8 11z"/></svg>';
  const hearts='<div class="cpl-bg"><i>♥</i><i>♥</i><i>♥</i><i>♥</i></div>';
  /* состояние /couple/me → поля карточки */
  const norm=s=>({partner:s.partner,since:s.since,days:s.days,theme:s.theme,status:s.level>=2?s.status:'',level:s.level,streak:s.streak,mark:s.level>=3,fx:s.level>=5,crown:s.level>=s.max_level,hidden:s.hidden});

  function card(c,own){
    const p=c.partner;
    return `<section class="cpl t-${esc(c.theme||'rose')}${c.fx?' fx':''}${c.crown?' crown':''}${c.hidden?' hid':''}" data-cp="${own?'me':'u'}" data-pid="${p.id}">${hearts}
      <div class="cpl-h"><span class="cpl-ic">${HR}</span><b>${own?'Моя пара':'Пара'}</b>${c.hidden?'<em class="cpl-hd">скрыта</em>':''}<span class="cpl-lv">Ур. ${c.level}</span>${own?IC.chev:''}</div>
      <div class="cpl-b"><span class="cpl-av">${av(p,'l')}</span><div class="cpl-t"><b class="cpl-n">${esc(p.name)} <u>♡</u></b>
        <div class="cpl-s"><span class="cpl-hr">${HRF}</span><span>${esc(c.status||'Вместе')}</span></div>
        <small>Вместе с ${fd(c.since)} · ${dn(c.days)}</small></div></div>
      ${c.streak>1?`<span class="cpl-fl" title="Серия дней подряд">🔥 ${c.streak}</span>`:''}</section>`}

  /* с 3 уровня рядом с именем в профиле — значок 💞 */
  const mark=(box,c)=>{const pn=box.parentElement&&box.parentElement.querySelector('.pname');if(pn&&c.mark&&!pn.querySelector('.cpl-mk'))pn.insertAdjacentHTML('beforeend',' <span class="cpl-mk">💞</span>')};
  async function profile(box,id,own){
    box.innerHTML='';
    try{
      if(own){
        const s=await api('/couple/me');
        if(s.state==='active'){box.innerHTML=card(norm(s),true);mark(box,norm(s))}
        else if(s.state==='pending_in'){
          box.innerHTML=`<section class="cpl cpl-ask t-rose">${hearts}<div class="cpl-h"><span class="cpl-ic">${HR}</span><b>Предложение</b></div>
            <div class="cpl-b"><span class="cpl-av">${av(s.partner,'l')}</span><div class="cpl-t"><b class="cpl-n">${esc(s.partner.name)}</b><small>предлагает вам стать парой${s.since?' · вместе с '+fd(s.since):''}</small></div></div>
            <div class="cpl-btns"><button class="btn" data-ans="1" type="button">Согласиться 💞</button><button class="btn ghost" data-ans="0" type="button">Отказать</button></div></section>`;
          $$('[data-ans]',box).forEach(b=>b.onclick=async()=>{b.disabled=true;try{await post_('/couple/respond',{accept:b.dataset.ans==='1'});toast(b.dataset.ans==='1'?'Теперь вы пара 💞':'Предложение отклонено');profile(box,id,own)}catch(e){toast(e.message,1);b.disabled=false}})}
        else if(s.state==='pending_out'){
          box.innerHTML=`<section class="cpl cpl-ask t-rose" data-href="#/couple">${hearts}<div class="cpl-h"><span class="cpl-ic">${HR}</span><b>Моя пара</b>${IC.chev}</div>
            <div class="cpl-b"><span class="cpl-av">${av(s.partner,'l')}</span><div class="cpl-t"><b class="cpl-n">${esc(s.partner.name)}</b><small>ждём ответа на ваше предложение…</small></div></div></section>`}
        else{
          box.innerHTML=`<section class="cpl cpl-empty t-rose" data-href="#/couple">${hearts}<div class="cpl-h"><span class="cpl-ic">${HR}</span><b>Моя пара</b>${IC.chev}</div>
            <div class="cpl-b"><div class="cpl-t"><b class="cpl-n">Укажите свою половинку</b><small>Общий уровень, серия 🔥, задания, темы и подарки — вдвоём интереснее</small></div></div>
            <div class="cpl-btns"><button class="btn" type="button">Указать пару</button></div></section>`}
      }else{
        const r=await api('/couple/user?id='+id);
        if(r.couple){box.innerHTML=card(r.couple,false);mark(box,r.couple)}}
    }catch(e){}
    const cd=box.querySelector('.cpl[data-cp]');
    if(cd)cd.onclick=e=>{if(e.target.closest('[data-href]'))return;location.hash=cd.dataset.cp==='me'?'#/couple':'#/u/'+cd.dataset.pid};
  }

  /* ---------- экран пары ---------- */
  async function view(el){
    el.innerHTML=`${head('Моя пара',"","location.hash='#/me'")}<div id="cpv" class="cpv"></div>`;
    const box=$('#cpv',el);let s;
    try{s=await api('/couple/me')}catch(e){box.innerHTML=emptyBox('find',e.message);return}
    let sbusy=false;
    const act=async(fn,okMsg)=>{if(sbusy)return;sbusy=true;try{const old=s.level||0,r=await fn();s=r;
        if(r.gain)toast('+'+r.gain+' XP'+(r.streak_bonus?' · бонус за серию 🔥':''));else if(okMsg)toast(okMsg);
        if(r.level>old&&old){const b=(r.bonuses||[]).find(x=>x.lvl===r.level);toast('Новый уровень пары: '+r.level+(b?' · '+b.i+' '+b.t:'')+' 🎉')}
        draw()}catch(e){toast(e.message,1)}sbusy=false};

    const meAv=()=>av(S.me,'xl');
    const hero=()=>`<section class="cpv-hero t-${esc(s.theme||'rose')}${s.level>=5?' fx':''}${s.level>=s.max_level?' crown':''}">${hearts}
      <div class="cpv-pair"><span>${meAv()}</span><i class="cpv-heart">${HRF}</i><span>${av(s.partner,'xl')}</span></div>
      <div class="cpv-names"><b>${esc(S.me.name)}</b><u>&</u><b>${esc(s.partner.name)}</b></div>
      <div class="cpv-days"><b>${s.days}</b><small>${plural(s.days,'день','дня','дней')} вместе</small></div>
      <div class="cpv-since">с ${fd(s.since)}${s.status?` · <span>${esc(s.status)}</span>`:''}</div></section>`;

    const lvl=()=>{const max=s.lvl_need==null,pc=max?100:Math.min(100,Math.round(s.lvl_cur/s.lvl_need*100));
      return `<section class="cpv-card"><div class="cpv-row"><b>Уровень пары</b><span class="cpv-lv">${s.level}<small>/${s.max_level}</small></span></div>
        <div class="cpv-bar"><i style="width:${pc}%"></i></div>
        <small class="cpv-dim">${max?'Максимальный уровень — вы великолепны 👑':`${s.lvl_cur} из ${s.lvl_need} XP до ${s.level+1} уровня`}</small></section>`};

    const day=()=>`<section class="cpv-card cpv-day"><div class="cpv-row"><div><b>Мы вместе</b><small class="cpv-dim">Нажмите каждый день — серия 🔥 растёт, когда отметились оба</small></div>
      <div class="cpv-fire"><span>🔥</span><b>${s.streak}</b></div></div>
      <div class="cpv-ck"><span class="${s.checked.me?'on':''}">${s.checked.me?'✓':'○'} Вы</span><span class="${s.checked.partner?'on':''}">${s.checked.partner?'✓':'○'} ${esc(String(s.partner.name).split(' ')[0])}</span><span class="cpv-best">рекорд: ${s.best}</span></div>
      <button class="btn cpv-btn" id="cpCk" type="button"${s.checked.me?' disabled':''}>${s.checked.me?'Вы уже отметились сегодня':'🔥 Мы вместе  · +'+s.xp_checkin+' XP'}</button></section>`;

    const quests=()=>`<section class="cpv-card"><div class="cpv-row"><b>Задания дня</b><small class="cpv-dim">обновляются в полночь по МСК</small></div>
      ${s.quests.map(q=>`<div class="cpv-q${q.done?' done':''}${q.claimed?' got':''}"><span class="cpv-qi">${q.claimed?'✓':q.done?'🎁':'·'}</span><div class="t"><b>${esc(q.t)}</b><small>${esc(q.d)}</small></div>
        ${q.claimed?'<em>получено</em>':q.done?`<button class="btn sm" data-q="${q.k}" type="button">+${q.xp} XP</button>`:`<em>+${q.xp} XP</em>`}</div>`).join('')}
      <div class="cpv-hint"><button class="btn ghost sm" id="cpMsg" type="button">${sm('dm',17)}Написать</button><button class="btn ghost sm" id="cpGift" type="button">🎁 Подарить</button></div></section>`;

    const miles=()=>{const m=s.milestones;return `<section class="cpv-card"><div class="cpv-row"><b>Памятные даты</b></div>
      <div class="cpv-ms">${m.done.length?m.done.map(x=>`<span>🎉 ${esc(x.t)}</span>`).join(''):'<span class="dim">Первая — через неделю</span>'}</div>
      ${m.next?`<small class="cpv-dim">Ближайшая: «${esc(m.next.t)}» — через ${dn(m.next.left)}</small>`:'<small class="cpv-dim">Вы прошли все памятные даты — вы легенда 👑</small>'}</section>`};

    const bonus=()=>`<section class="cpv-card"><div class="cpv-row"><b>Бонусы уровней</b></div>
      ${s.bonuses.map(b=>`<div class="cpv-b${b.on?' on':''}"><span class="cpv-bi">${b.on?b.i:'🔒'}</span><div class="t"><b>${esc(b.t)}</b><small>${esc(b.d)}</small></div><em>Ур. ${b.lvl}</em></div>`).join('')}</section>`;

    const look=()=>`<section class="cpv-card"><div class="cpv-row"><b>Оформление</b></div>
      <div class="cpv-th">${s.themes.map(t=>`<button type="button" class="t-${t.k}${s.theme===t.k?' on':''}${t.on?'':' lock'}" data-th="${t.k}" aria-label="${esc(t.t)}"><i></i><span>${esc(t.t)}</span>${t.on?'':`<small>Ур. ${t.lvl}</small>`}</button>`).join('')}</div>
      <label class="cpv-lbl">Статус под именем ${s.level>=2?'':'<small>(с 2 уровня)</small>'}</label>
      <div class="cpv-st"><input class="inp" id="cpSt" maxlength="${s.status_max}" placeholder="Например: Вместе навсегда" value="${esc(s.status||'')}"${s.level>=2?'':' disabled'}><button class="btn sm" id="cpStB" type="button"${s.level>=2?'':' disabled'}>Сохранить</button></div>
      <label class="cpv-sw"><span>Скрыть карточку в профиле<small>Её будете видеть только вы двое</small></span><input type="checkbox" id="cpHid"${s.hidden?' checked':''}></label></section>`;

    const bye=()=>`<button class="btn ghost cpv-bye" id="cpBye" type="button">Расстаться</button>`;

    const draw=()=>{
      if(s.state==='active'){
        box.innerHTML=hero()+lvl()+day()+quests()+miles()+bonus()+look()+bye();
        $('#cpCk',box).onclick=()=>act(()=>post_('/couple/checkin',{}));
        $$('[data-q]',box).forEach(b=>b.onclick=()=>act(()=>post_('/couple/claim',{quest:b.dataset.q})));
        $$('[data-th]',box).forEach(b=>b.onclick=()=>{if(b.classList.contains('lock')){toast('Тема откроется на '+(s.themes.find(t=>t.k===b.dataset.th)||{}).lvl+' уровне',1);return}act(()=>post_('/couple/settings',{theme:b.dataset.th}),'Тема изменена')});
        const sb=$('#cpStB',box);if(sb)sb.onclick=()=>act(()=>post_('/couple/settings',{status:$('#cpSt',box).value}),'Статус сохранён');
        $('#cpHid',box).onchange=e=>act(()=>post_('/couple/settings',{hidden:e.target.checked}),e.target.checked?'Карточка скрыта':'Карточка видна всем');
        $('#cpMsg',box).onclick=()=>{location.hash='#/c/'+s.partner.id};
        $('#cpGift',box).onclick=()=>GIFT.pick(s.partner);
        $('#cpBye',box).onclick=async()=>{if(!await confirmBox('Расстаться с '+s.partner.name+'? Уровень, серия и бонусы пары пропадут.'))return;try{s=await post_('/couple/end',{});toast('Вы больше не пара');draw()}catch(e){toast(e.message,1)}}}
      else if(s.state==='pending_out'){
        box.innerHTML=`<section class="cpv-hero t-rose">${hearts}<div class="cpv-pair"><span>${meAv()}</span><i class="cpv-heart wait">${HR}</i><span>${av(s.partner,'xl')}</span></div>
          <div class="cpv-names"><b>Ждём ответа</b></div><div class="cpv-since">${esc(s.partner.name)} увидит предложение в уведомлениях и в чате</div></section>
          <button class="btn ghost cpv-bye" id="cpCancel" type="button">Отозвать предложение</button>`;
        $('#cpCancel',box).onclick=async()=>{try{s=await post_('/couple/end',{});draw()}catch(e){toast(e.message,1)}}}
      else if(s.state==='pending_in'){
        box.innerHTML=`<section class="cpv-hero t-rose">${hearts}<div class="cpv-pair"><span>${meAv()}</span><i class="cpv-heart">${HRF}</i><span>${av(s.partner,'xl')}</span></div>
          <div class="cpv-names"><b>${esc(s.partner.name)}</b></div><div class="cpv-since">предлагает вам стать парой${s.since?' · вместе с '+fd(s.since):''}</div></section>
          <div class="cpl-btns"><button class="btn" id="cpYes" type="button">Согласиться 💞</button><button class="btn ghost" id="cpNo" type="button">Отказать</button></div>`;
        $('#cpYes',box).onclick=()=>act(()=>post_('/couple/respond',{accept:true}),'Теперь вы пара 💞');
        $('#cpNo',box).onclick=()=>act(()=>post_('/couple/respond',{accept:false}),'Предложение отклонено')}
      else{
        box.innerHTML=`<section class="cpv-hero t-rose">${hearts}<div class="cpv-pair"><span>${meAv()}</span><i class="cpv-heart wait">${HR}</i><span class="cpv-q2">?</span></div>
          <div class="cpv-names"><b>Найдите свою пару</b></div><div class="cpv-since">Станьте парой — и откройте бонусы вдвоём</div></section>
          <section class="cpv-card"><div class="cpv-row"><b>Что вас ждёт</b></div>
          ${[['📈','Общий уровень пары','растёт от отметок, заданий и подарков'],['🔥','Серия «Мы вместе»','бонусы за 7, 30 и 100 дней подряд'],['🎨','Темы и статус карточки','золото, океан, ночь и летающие сердечки'],['🎁','Подарки друг другу','они появляются прямо в чате']].map(x=>`<div class="cpv-b on"><span class="cpv-bi">${x[0]}</span><div class="t"><b>${x[1]}</b><small>${x[2]}</small></div></div>`).join('')}</section>
          <section class="cpv-card"><div class="cpv-row"><b>Предложить пару</b></div>
          <input class="inp" id="cpWho" placeholder="@ник или exg/имя" autocapitalize="off" autocomplete="off">
          <label class="cpv-lbl">Мы вместе с <small>(необязательно)</small></label><input class="inp" id="cpSince" type="date" max="${new Date().toISOString().slice(0,10)}">
          <button class="btn cpv-btn" id="cpGo" type="button">Отправить предложение 💌</button></section>`;
        $('#cpGo',box).onclick=async()=>{const v=$('#cpWho',box).value.trim();if(!v){toast('Введите ник',1);return}const b=$('#cpGo',box);b.disabled=true;
          try{const r=await api('/resolve?name='+encodeURIComponent(v.replace(/^@/,'')));if(r.kind!=='user')throw new Error('Это не пользователь');
            s=await post_('/couple/propose',{to:r.id,since:$('#cpSince',box).value||''});toast('Предложение отправлено 💌');draw()}catch(e){toast(e.message,1);b.disabled=false}}}};
    draw()}

  return{profile,view,norm}
})();
const viewCouple=el=>CPL.view(el);

/* ---------- подарок в переписке ---------- */
const GM_ST={send:['Вы подарили','Вам подарили'],transfer:['Вы передали подарок','Вам передали подарок']};
function giftBubble(g,mine,meta){
  const b=g.backdrop||{c1:'#3b2f6b',c2:'#14102a'},l=(GM_ST[g.kind]||GM_ST.send)[mine?0:1];
  return `<div class="gmsg r-${esc(g.rarity)}${mine?' me':''}" data-gid="${g.id}" role="button" tabindex="0" style="--g1:${esc(b.c1)};--g2:${esc(b.c2)}"><div class="gm-top"><span>🎁</span>${l}</div>
    <div class="gm-img"><i class="gm-sp"></i><i class="gm-sp s2"></i><img data-bsrc="/forum/api/gifts/img/${esc(g.slug)}" alt="${esc(g.title)}"></div>
    <b class="gm-t">${esc(g.title)}</b><small class="gm-s">№ ${gnum(g.serial)} из ${gnum(g.supply)} · ${GR[g.rarity]||''}</small>
    ${g.note?`<div class="gm-n">«${esc(g.note)}»</div>`:''}<small class="gm-tm">${meta||''}</small></div>`}
document.addEventListener('click',e=>{const c=e.target.closest('.gmsg[data-gid]');if(!c)return;
  e.preventDefault();e.stopPropagation();e.stopImmediatePropagation();GIFT.show(+c.dataset.gid)},true);
document.addEventListener('keydown',e=>{if((e.key==='Enter'||e.key===' ')&&e.target.classList&&e.target.classList.contains('gmsg'))e.target.click()});
