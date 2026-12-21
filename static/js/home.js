(() => {
  const t = (key, values) => window.smartHostelTranslate(key, values);
  const money = value => Number(value).toLocaleString(window.smartHostelLocale ? window.smartHostelLocale() : 'kk-KZ', { maximumFractionDigits: 0 }) + ' ₸';
  const node = (tag, className, text) => {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text != null) element.textContent = text;
    return element;
  };
  const list = document.getElementById('featured-rooms');
  const note = document.getElementById('home-stats-note');
  let catalog = null;
  let failed = false;
  let loading = false;

  function roomCard(room) {
    const card = node('article', 'featured-room-card');
    const body = node('div', 'featured-room-copy');
    const heading = node('div', 'room-heading');
    heading.append(node('h3', '', t('Бөлме №{number}', { number: room.room_number })),
      node('span', 'room-availability', t('{count} бос орын', { count: room.available_places })));
    const facts = node('p', 'room-facts-line');
    facts.textContent = t('{floor}-қабат', { floor: room.floor }) + ' · ' + t('{count} орындық бөлме', { count: room.capacity });
    const price = node('div', 'room-price');
    const validPrice = room.price != null && Number.isFinite(Number(room.price));
    price.append(node('small', '', t('Айлық төлем')), node('strong', '', validPrice ? money(room.price) : '—'), node('span', '', t('/ ай')));
    const link = node('a', 'button secondary', t('Толығырақ'));
    link.href = `/dormitories/${encodeURIComponent(room.id)}`;
    link.append(node('span', 'room-link-arrow', '↗'));
    body.append(heading, facts, price, link);
    card.append(body);
    return card;
  }

  function render() {
    if (loading) {
      list.replaceChildren(node('p', 'empty-state', t('Бөлмелер жүктеліп жатыр…')));
      note.textContent = t('Деректер жүктелуде…');
      return;
    }
    if (failed) {
      const state = node('div', 'empty-state');
      const retry = node('button', 'button secondary', t('Қайта жүктеу'));
      retry.type = 'button';
      retry.addEventListener('click', loadRooms);
      state.append(node('p', '', t('Бөлме мәліметін жүктей алмадық. Қайта көріңіз.')), retry);
      list.replaceChildren(state);
      note.textContent = t('Бөлме мәліметін жүктей алмадық. Қайта көріңіз.');
      return;
    }
    if (!catalog) return;
    const stats = catalog.stats || {};
    document.getElementById('home-room-count').textContent = Number(stats.room_count || 0).toLocaleString(window.smartHostelLocale ? window.smartHostelLocale() : 'kk-KZ');
    document.getElementById('home-space-count').textContent = Number(stats.available_places || 0).toLocaleString(window.smartHostelLocale ? window.smartHostelLocale() : 'kk-KZ');
    const rooms = Array.isArray(catalog.rooms) ? catalog.rooms : [];
    const prices = rooms.filter(room => room.price != null && Number.isFinite(Number(room.price)) && Number(room.price) >= 0).map(room => Number(room.price));
    document.getElementById('home-price-count').textContent = prices.length ? money(Math.min(...prices)) : '—';
    note.textContent = t('Каталогтағы ағымдағы деректер');
    const available = rooms.filter(room => Number(room.available_places) > 0).slice(0, 3);
    list.replaceChildren(...(available.length ? available.map(roomCard) : [node('p', 'empty-state', t('Қазір бос бөлме жоқ. Каталогты кейінірек тексеріп көр.'))]));
  }

  async function loadRooms() {
    if (loading) return;
    loading = true;
    failed = false;
    list.setAttribute('aria-busy', 'true');
    render();
    try {
      const response = await fetch('/catalog/rooms', { credentials: 'same-origin' });
      if (!response.ok) throw new Error('Catalog request failed');
      catalog = await response.json();
      if (!catalog || typeof catalog !== 'object' || Array.isArray(catalog)) throw new Error('Invalid catalog');
    } catch {
      failed = true;
    } finally {
      loading = false;
      list.setAttribute('aria-busy', 'false');
      render();
    }
  }

  document.addEventListener('preferenceschange', render);
  loadRooms();
})();
