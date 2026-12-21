(() => {
  const state = { rooms: [], search: '', floor: 'all', price: 'all', availability: 'all', sort: 'recommended' };
  const $ = id => document.getElementById(id);
  const money = value => new Intl.NumberFormat(window.smartHostelLocale ? window.smartHostelLocale() : 'kk-KZ', { style: 'currency', currency: 'KZT', maximumFractionDigits: 0 }).format(Number(value || 0));
  const node = (tag, cls, text) => { const el = document.createElement(tag); if (cls) el.className = cls; if (text != null) el.textContent = text; return el; };
  function card(room) {
    const article = node('article', 'catalog-room-card');
    const open = Number(room.available_places) > 0;
    const body = node('div', 'catalog-room-copy');
    const statusText = room.status === 'maintenance' ? 'Жөндеуде' : open ? 'Бос орын бар' : 'Бос орын жоқ';
    const heading = node('div', 'catalog-room-heading');
    heading.append(node('h3', '', `Бөлме №${room.room_number}`), node('span', 'room-availability' + (open ? '' : ' full'), open ? `${room.available_places} бос орын` : 'Бос орын жоқ'));
    body.append(heading, node('p', '', `${room.floor}-қабат · ${statusText}`));
    const facts = node('div', 'room-facts');
    [['Айлық баға', money(room.price)], ['Сыйымдылығы', `${room.capacity} орын`], ['Бос орын', `${room.available_places} орын`], ['Қабат', `${room.floor}-қабат`]].forEach(([label, value]) => { const item = node('span', '', label); item.append(node('strong', '', value)); facts.append(item); });
    const actions = node('div', 'catalog-room-actions');
    const detail = node('a', 'button secondary', 'Толығырақ'); detail.href = `/dormitories/${encodeURIComponent(room.id)}`; actions.append(detail);
    if (open) { const apply = node('a', 'button primary', 'Өтінім беру'); apply.href = '/apply'; actions.append(apply); }
    body.append(facts, actions); article.append(body); return article;
  }
  function render() {
    let rows = state.rooms.filter(room => {
      const match = `бөлме ${room.room_number} ${room.floor} қабат`.toLocaleLowerCase().includes(state.search);
      const availabilityMatch = state.availability === 'all' || (state.availability === 'available' ? Number(room.available_places) > 0 : Number(room.available_places) <= 0);
      return match && availabilityMatch && (state.floor === 'all' || String(room.floor) === state.floor) && (state.price === 'all' || Number(room.price) <= Number(state.price));
    });
    if (state.sort === 'price-asc') rows.sort((a,b) => Number(a.price)-Number(b.price));
    if (state.sort === 'price-desc') rows.sort((a,b) => Number(b.price)-Number(a.price));
    if (state.sort === 'spaces-desc') rows.sort((a,b) => Number(b.available_places)-Number(a.available_places));
    $('catalog-count').textContent = `${rows.length} бөлме көрсетілді`;
    const grid = $('catalog-room-grid'); grid.replaceChildren();
    if (!rows.length) { grid.append(node('p','empty-state','Сүзгіге сай бөлме табылмады. Сүзгіні өзгертіп көріңіз.')); return; }
    rows.forEach(room => grid.append(card(room)));
  }
  function bind() {
    $('catalog-search').addEventListener('input', e => { state.search = e.target.value.trim().toLocaleLowerCase(); render(); });
    $('catalog-floor').addEventListener('change', e => { state.floor = e.target.value; render(); });
    $('catalog-price').addEventListener('change', e => { state.price = e.target.value; render(); });
    $('catalog-availability').addEventListener('change', e => { state.availability = e.target.value; render(); });
    $('catalog-sort').addEventListener('change', e => { state.sort = e.target.value; render(); });
    $('catalog-clear').addEventListener('click', () => { $('catalog-search').value=''; $('catalog-floor').value='all'; $('catalog-price').value='all'; $('catalog-availability').value='all'; $('catalog-sort').value='recommended'; state.search='';state.floor='all';state.price='all';state.availability='all';state.sort='recommended';render(); });
  }
  fetch('/catalog/rooms', { credentials:'same-origin' }).then(r => { if(!r.ok) throw new Error('Каталог жүктелмеді'); return r.json(); }).then(data => {
    state.rooms = data.rooms || [];
    $('catalog-total-rooms').textContent = Number(data.stats?.room_count || 0).toLocaleString(window.smartHostelLocale ? window.smartHostelLocale() : 'kk-KZ');
    $('catalog-total-spaces').textContent = Number(data.stats?.available_places || 0).toLocaleString(window.smartHostelLocale ? window.smartHostelLocale() : 'kk-KZ');
    const floors = [...new Set(state.rooms.map(room => Number(room.floor)))].sort((a,b)=>a-b);
    floors.forEach(floor => { const option=document.createElement('option'); option.value=String(floor); option.textContent=`${floor}-қабат`; $('catalog-floor').append(option); });
    bind(); render();
  }).catch(error => { $('catalog-error').hidden=false; $('catalog-error').textContent=error.message; $('catalog-room-grid').replaceChildren(node('p','empty-state','Каталогты қазір жүктеу мүмкін болмады. Кейінірек қайталап көріңіз.')); $('catalog-count').textContent='Дерек қолжетімсіз'; });
})();
