(() => {
  const {t, node, api, money, date, setText, message} = window.panelTools;
  const $ = id => document.getElementById(id);
  let data = null, rooms = [], selected = null, loading = false, saving = false, roomsLoading = false, roomsLoaded = false;
  const labels = {pending:'Қаралуда', approved:'Мақұлданды', rejected:'Толықтыру қажет', used:'Бөлме таңдалды'};
  const hasStay = () => Boolean(data?.booking_id && data.booking_status === 'active');
  const canChoose = () => data?.application_status === 'approved' && !data.room_id && !hasStay();
  const quote = room => room.amount_due ?? room.price;

  function progress(current, complete = false) {
    document.querySelectorAll('[data-progress-step]').forEach(item => {
      const index = Number(item.dataset.progressStep);
      item.classList.toggle('is-done', complete || index < current);
      item.classList.toggle('is-current', !complete && index === current);
      if (!complete && index === current) item.setAttribute('aria-current', 'step'); else item.removeAttribute('aria-current');
    });
  }
  function action(title, description, label, href, status) {
    setText('next-title', t(title)); setText('next-description', t(description));
    setText('student-status', t(status));
    $('next-link').hidden = !href;
    if (href) { $('next-link').href = href; $('next-link').textContent = t(label); }
    $('refresh-dashboard').className = 'button ' + (href ? 'secondary' : 'primary');
  }
  function renderAnnouncements() {
    const list = $('student-announcements'); list.replaceChildren();
    const rows = data.announcements || [];
    if (!rows.length) { list.append(node('p', t('Жаңа хабарландыру жоқ.'), 'desk-muted')); return; }
    rows.slice(0, 2).forEach(row => { const item = node('article', '', 'desk-notice'); item.append(node('small', date(row.created_at)),node('h3', row.title),node('p', row.body)); list.append(item); });
  }
  function render() {
    if (!data) return;
    const status = data.application_status, active = hasStay(), paid = Boolean(data.payment_complete);
    setText('today-date', window.formatPortalLongDate(new Date())); setText('student-name', data.full_name || '');
    setText('summary-application', t(status === 'used' && !active && !data.room_id ? 'Тұру аяқталды' : labels[status] || 'Жіберілмеген'));
    setText('summary-room', data.room_number ? t('Бөлме №{number}', {number:data.room_number}) : t('Таңдалмаған'));
    setText('summary-payment', active ? money(paid ? 0 : data.price) : '—');
    setText('application-date', data.application_created_at ? date(data.application_created_at) : '');
    setText('application-note', data.application_created_at ? t('Өтініш жіберілген күн') + ': ' + date(data.application_created_at) : t('Алғашқы қадам — құжаттармен өтініш беру.'));
    $('admin-comment').hidden = !data.application_comment; setText('admin-comment', data.application_comment || '');
    ['apply-state','waiting-state','rejected-state','room-choice-state','stay-state','legacy-stay-state'].forEach(id => $(id).hidden = true);
    if (active) {
      progress(4, paid); $('stay-state').hidden = false;
      action(paid ? 'Орналасуың рәсімделді' : 'Бөлмең таңдалды', paid ? 'Төленбеген сома жоқ. Тұру мәліметтері төменде көрсетілген.' : 'Таңдаған бөлмең саған бекітілді. Келесі қадам — төлем.', paid ? 'Төлемдерді көру' : 'Төлемге өту', paid ? '/student/payments' : '/payment?booking_id=' + encodeURIComponent(data.booking_id), paid ? 'Дайын' : 'Төлем күтіп тұр');
      setText('stay-room', t('Бөлме №{number}', {number:data.room_number}));
      setText('stay-base', money(data.base_amount ?? data.price)); setText('stay-discount', Number(data.discount_percent || 0) + '%');
      setText('stay-payment-note', Number(data.price) === 0 ? t('Сома жеңілдікпен толық өтелді. Төлем талап етілмейді.') : paid ? t('Төлем қабылданды. Түбіртектер төлемдер бөлімінде.') : t('Төлем режимі төлем бетінде көрсетіледі. Sandbox режимінде нақты ақша алынбайды.'));
    } else if (data.room_id) {
      progress(3); $('legacy-stay-state').hidden = false;
      action('Бөлме саған бекітілген', 'Тұру мәліметтерін әкімшімен нақтыла.', 'Қолдауға жазу', '/student/support', 'Бөлме таңдалды');
    } else if (canChoose()) {
      progress(3); $('room-choice-state').hidden = false;
      action('Енді бөлмеңді өзің таңда', 'Өтінішің мақұлданды. Төмендегі бос бөлмелердің бірін таңдап, тұру күнін раста.', 'Бос бөлмелерді көру', '#action-card', 'Мақұлданды');
      renderRooms();
    } else if (status === 'pending') {
      progress(2); $('waiting-state').hidden = false;
      action('Әкімші шешімін күтеміз', 'Құжаттарың тексеріліп жатыр. Мәртебені осы жерден жаңарта аласың.', '', '', 'Қаралуда');
    } else if (status === 'rejected') {
      progress(1); $('rejected-state').hidden = false;
      setText('rejection-comment', data.application_comment || t('Мәліметтерді тексеріп, өтінішті қайта жібер.'));
      action('Өтінішіңді толықтыр', 'Әкімші ескертуін оқып, қажетті деректерді түзет.', 'Өтінішті түзету', '/apply?reapply=1', 'Толықтыру қажет');
    } else if (status === 'used') {
      progress(1); $('apply-state').hidden = false;
      action('Қайта өтініш бер', 'Алдыңғы тұру кезеңі аяқталды. Жаңа кезеңге өтініш жібере аласың.', 'Өтініш беру', '/apply?reapply=1', 'Тұру аяқталды');
    } else {
      progress(1); $('apply-state').hidden = false;
      action('Жатақханаға өтініш бер', 'Байланыс деректерің мен құжаттарыңды жібер. Мақұлданғаннан кейін бөлмені өзің таңдайсың.', 'Өтініш беру', '/apply', 'Жіберілмеген');
    }
    setText('action-title', t(canChoose() ? 'Бос бөлмелер' : active ? 'Тұру мәліметтері' : 'Орналасу барысы'));
    renderAnnouncements();
    if (selected) renderQuote();
  }
  function filters() {
    [['room-floor-filter','floor','Барлық қабат'],['room-capacity-filter','capacity','Барлық сыйымдылық']].forEach(([id,key,label]) => {
      const previous = $(id).value;
      const all = node('option', t(label)); all.value = '';
      $(id).replaceChildren(all);
      [...new Set(rooms.map(room => Number(room[key])))].sort((a,b)=>a-b).forEach(value => { const option = node('option', key === 'floor' ? t('{floor}-қабат',{floor:value}) : t('{count} орындық бөлме',{count:value})); option.value = String(value); $(id).append(option); });
      $(id).value = [...$(id).options].some(option => option.value === previous) ? previous : '';
    });
  }
  function renderRooms() {
    filters();
    const list = $('available-rooms'); list.replaceChildren(); list.setAttribute('aria-busy', String(roomsLoading));
    if (roomsLoading) { list.append(node('p',t('Бөлмелер жүктеліп жатыр…'),'desk-empty')); return; }
    if (!roomsLoaded) { list.append(node('p',t('Бөлмелерді жүктеу үшін «Жаңарту» батырмасын бас.'),'desk-empty')); return; }
    const shown = rooms.filter(room => (!$('room-floor-filter').value || Number(room.floor) === Number($('room-floor-filter').value)) && (!$('room-capacity-filter').value || Number(room.capacity) === Number($('room-capacity-filter').value)));
    if (!shown.length) { list.append(node('p',t(rooms.length ? 'Сүзгіге сай бөлме жоқ. Басқа сүзгіні таңда.' : 'Қазір бос орын жоқ. Кейінірек жаңартып көр немесе қолдауға жаз.'),'desk-empty')); return; }
    shown.forEach(room => {
      const card = node('article','','desk-room');
      const top = node('div','','desk-room-top'); top.append(node('h3',t('Бөлме №{number}',{number:room.room_number})),node('span',t('{count} бос орын',{count:room.available_places}),'desk-availability'));
      const price = node('strong',money(quote(room)),'desk-room-price');
      const button = node('button',t('Осы бөлмені таңдау'),'button secondary'); button.type = 'button'; button.disabled = saving;
      button.addEventListener('click',()=>openChoice(room));
      card.append(top,node('p',t('{floor}-қабат',{floor:room.floor})+' · '+t('{count} орындық бөлме',{count:room.capacity})),price,node('small',t('/ ай')));
      if (Number(room.discount_percent)>0) card.append(node('small',t('Негізгі баға')+': '+money(room.base_amount ?? room.price)+' · '+Number(room.discount_percent)+'% '+t('жеңілдік')));
      card.append(button); list.append(card);
    });
  }
  async function loadRooms() {
    if (roomsLoading || !canChoose()) return;
    roomsLoading = true; $('refresh-rooms').disabled = true; message('room-error',''); renderRooms();
    try { rooms = await api('/available-rooms'); if (!Array.isArray(rooms)) throw new Error(t('Бөлмелерді жүктеу мүмкін болмады.')); roomsLoaded = true; }
    catch(error) { rooms = []; roomsLoaded = false; message('room-error',error.message); }
    finally { roomsLoading=false; $('refresh-rooms').disabled=false; renderRooms(); }
  }
  function renderQuote() {
    setText('selected-room-label',t('Бөлме №{number}',{number:selected.room_number})+' · '+t('{floor}-қабат',{floor:selected.floor}));
    setText('choice-base',money(selected.base_amount ?? selected.price)); setText('choice-discount',Number(selected.discount_percent || 0)+'%'); setText('choice-total',money(quote(selected)));
  }
  function openChoice(room) {
    selected = room; renderQuote(); message('choice-error','');
    $('room-choice-modal').hidden=false;
  }
  async function load() {
    if (loading || saving) return;
    loading = true; $('refresh-dashboard').disabled=true; $('student-desk').setAttribute('aria-busy','true'); message('dashboard-error','');
    try { data = await api('/student-dashboard'); if (!canChoose()) { $('room-choice-modal').hidden=true; selected=null; } render(); if (canChoose()) await loadRooms(); }
    catch(error) { message('dashboard-error',error.message); if (!data) { $('next-link').hidden=true; setText('next-title',t('Кабинетті жүктей алмадық')); setText('next-description',t('Қайта жаңартып көр. Өтінішті қайта жіберудің қажеті жоқ.')); } }
    finally { loading=false; $('refresh-dashboard').disabled=false; $('student-desk').setAttribute('aria-busy','false'); }
  }
  $('room-choice-form').addEventListener('submit',async event => {
    event.preventDefault(); if (!selected || saving) return;
    saving=true; let conflict=''; $('room-choice-modal').dataset.busy='true'; $('confirm-room').disabled=true; message('choice-error','');
    try {
      const booking = await api('/bookings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({room_id:Number(selected.id)})});
      if (!booking.id) throw new Error(t('Орналасу деректері табылмады.'));
      if (booking.amount_due != null && Number(booking.amount_due) === 0) {
        window.location.assign('/student');
      } else {
        window.location.assign('/payment?booking_id=' + encodeURIComponent(booking.id));
      }
      return;
    } catch(error) {
      message('choice-error',error.message);
      if ([403,409].includes(error.status)) { $('room-choice-modal').hidden=true; selected=null; conflict=error.message; }
      else return;
    } finally { saving=false; $('room-choice-modal').dataset.busy='false'; $('confirm-room').disabled=false; }
    await load();
    if (conflict) message('dashboard-error',conflict);
  });
  $('room-floor-filter').addEventListener('change',renderRooms); $('room-capacity-filter').addEventListener('change',renderRooms);
  $('refresh-rooms').addEventListener('click',loadRooms); $('refresh-dashboard').addEventListener('click',load);
  document.addEventListener('preferenceschange',render);
  load();
})();
