(() => {
  const {t, node, api, date, setText, message} = window.panelTools;
  const pendingStatuses = new Set(['pending', 'new', 'review']);
  let dashboard = null, applications = [], loadError = '';

  function currentApplicationsByStudent(rows) {
    const latest = new Map();
    const createdAt = item => {
      const value = String(item.created_at || '');
      // Preserve PostgreSQL microseconds while normalizing timezone offsets.
      const remainder = (value.match(/\.(\d+)/)?.[1] || '').padEnd(6, '0').slice(3, 6);
      return BigInt(Date.parse(value) || 0) * 1000n + BigInt(remainder);
    };
    for (const item of rows) {
      if (item.student_id == null || (item.kind === 'documents' && item.core_application_id == null)) continue;
      const key = String(item.student_id), previous = latest.get(key);
      // The document row already represents the latest core_application_id from
      // the server's lateral join; its document date must not compete with history.
      if (!previous || item.kind === 'documents') { latest.set(key, item); continue; }
      if (previous.kind === 'documents') continue;
      const timestamp = createdAt(item), previousTimestamp = createdAt(previous);
      if (timestamp > previousTimestamp || (timestamp === previousTimestamp && BigInt(item.id) > BigInt(previous.id))) latest.set(key, item);
    }
    return [...latest.values()];
  }

  function render() {
    setText('admin-date', window.formatPortalLongDate(new Date()));
    message('dashboard-error', loadError ? t(loadError) : '');
    if (!dashboard) {
      if (loadError) {
        setText('pending-heading', t('Деректер жүктелмеді'));
        document.getElementById('pending-applications').replaceChildren(node('p', t('Жаңарту түймесін басып, қайта көріңіз.'), 'admin-desk-empty'));
      }
      return;
    }
    const pending = applications.filter(item => pendingStatuses.has(item.status) && item.room_number == null);
    const rooms = dashboard.rooms || [], students = dashboard.students || [];
    const awaiting = currentApplicationsByStudent(applications)
      .filter(item => item.status === 'approved' && item.room_number == null).length;
    const occupancy = new Map();
    students.forEach(student => {
      if (student.room_id != null) occupancy.set(String(student.room_id), (occupancy.get(String(student.room_id)) || 0) + 1);
    });
    const vacancies = rooms.filter(room => ['available', 'occupied'].includes(room.status))
      .reduce((sum, room) => sum + Math.max(0, Number(room.capacity || 0) - (occupancy.get(String(room.id)) || 0)), 0);
    setText('pending-total', pending.length);
    setText('free-total', dashboard.operations?.vacant_places ?? vacancies);
    setText('resident-total', students.filter(student => student.room_id != null).length);
    setText('choice-total', awaiting);
    setText('pending-heading', pending.length ? t('{count} өтініш қарауды күтеді', {count: pending.length}) : t('Кезек қаралды'));
    setText('queue-status', t('Құжаттарды тексеру'));
    const list = document.getElementById('pending-applications');
    list.replaceChildren();
    if (!pending.length) list.append(node('p', t('Қарауды күткен өтініш жоқ. Жаңаларын осы жерден көресіз.'), 'admin-desk-empty'));
    pending.slice(0, 6).forEach(item => {
      const row = node('article', '', 'admin-desk-queue-row');
      const avatar = node('span', (item.full_name || '—').trim().split(/\s+/).slice(0, 2).map(part => part[0] || '').join('').toLocaleUpperCase(), 'admin-desk-avatar');
      avatar.setAttribute('aria-hidden', 'true');
      const copy = node('div', '', 'admin-desk-queue-copy');
      copy.append(node('strong', item.full_name || '—'), node('small', [date(item.created_at), item.email].filter(Boolean).join(' · ')));
      const review = node('a', t('Қарау'), 'button secondary small');
      review.href = '/admin/applications?application=' + encodeURIComponent(item.id);
      review.setAttribute('aria-label', t('{name}: өтінішті қарау', {name: item.full_name || item.id}));
      row.append(avatar, copy, review); list.append(row);
    });
    const pendingSummary = document.getElementById('pending-summary');
    pendingSummary.hidden = pending.length === 0;
    setText('pending-summary', t('{shown} / {total} өтініш көрсетілді', {shown: Math.min(6, pending.length), total: pending.length}));
    document.dispatchEvent(new CustomEvent('smart-hostel-applications-updated', {detail: {pending: pending.length}}));
  }

  async function load() {
    const refresh = document.getElementById('refresh-dashboard');
    refresh.disabled = true; document.getElementById('admin-desk').setAttribute('aria-busy', 'true');
    loadError = ''; message('dashboard-error', '');
    try {
      const [data, appData] = await Promise.all([api('/admin-dashboard'), api('/admin/applications/data')]);
      dashboard = data; applications = appData.applications || [];
    } catch (error) { loadError = error.status ? error.message : 'Сервермен байланыс орнамады. Қайта көріңіз.'; }
    finally {
      refresh.disabled = false; document.getElementById('admin-desk').setAttribute('aria-busy', 'false');
      render();
    }
  }
  document.getElementById('refresh-dashboard').addEventListener('click', load);
  document.addEventListener('preferenceschange', render);
  render(); load();
})();
