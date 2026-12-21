(() => {
  const target=document.getElementById('room-detail-state');
  const error=document.getElementById('room-detail-error');
  const id=window.location.pathname.split('/').filter(Boolean).pop();
  const money=value=>new Intl.NumberFormat(window.smartHostelLocale ? window.smartHostelLocale() : 'kk-KZ',{style:'currency',currency:'KZT',maximumFractionDigits:0}).format(Number(value||0));
  const node=(tag,cls,text)=>{const el=document.createElement(tag);if(cls)el.className=cls;if(text!=null)el.textContent=text;return el;};
  fetch('/catalog/rooms/'+encodeURIComponent(id),{credentials:'same-origin'}).then(r=>r.json().then(data=>({ok:r.ok,data}))).then(({ok,data})=>{
    if(!ok)throw new Error(window.smartHostelError(data.detail) ||'Бөлме табылмады');
    const room=data.room;target.replaceChildren();
    const body=node('div','room-detail-content');body.append(node('span','eyebrow','QONYS.KZ · БӨЛМЕ МӘЛІМЕТІ'),node('h1','',`Бөлме №${room.room_number}`),node('p','',`${room.floor}-қабаттағы бөлме. Бұл мәліметтер әкімші енгізген бөлме жазбасынан алынды.`));
    body.append(node('div','room-detail-price',money(room.price)+' / ай'));
    const facts=node('div','room-facts');[['Қабат',`${room.floor}-қабат`],['Сыйымдылығы',`${room.capacity} орын`],['Қолжетімді орын',`${room.available_places} орын`],['Статус',Number(room.available_places)>0?'Қолжетімді':'Бос орын жоқ']].forEach(([label,value])=>{const x=node('span','',label);x.append(node('strong','',value));facts.append(x);});body.append(facts);
    body.append(node('div','room-detail-note','Нақты мекенжай, фото галереясы мен бөлме жабдықтары дерекқорда сақталмайды; бұл бетте олар туралы болжамды ақпарат көрсетілмейді.'));
    if(Number(room.available_places)>0){const apply=node('a','button primary','Өтінім беру');apply.href='/apply';body.append(apply);}else body.append(node('p','status-label status-pending','Қазір бос орын жоқ'));
    target.append(body);
  }).catch(err=>{target.replaceChildren();error.hidden=false;error.textContent=err.message;});
})();
