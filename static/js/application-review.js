(() => {
  const {t, node, api, date, setText, message} = window.panelTools;
  const $ = id => document.getElementById(id);
  const pending = new Set(['pending', 'new', 'review']);
  const categories = {orphan:'Жетім немесе қамқорлықсыз қалған студент', disability:'Мүгедектігі бар студент', family_disability:'Мүгедектігі бар баланы тәрбиелеп отырған отбасы', other_city:'Басқа қаладан келген студент', statutory:'Әлеуметтік санат', general:'Жалпы санат'};
  const documentLabels = {identity:'Жеке куәлік', property:'Тұрғын үй анықтамасы', orphan:'Мәртебе құжаты', disability:'Мүгедектік анықтамасы', residence:'Тұратын жер анықтамасы', status:'Әлеуметтік мәртебе', power_of_attorney:'Сенімхат'};
  const keyOf = item => `${item.kind}:${item.id}`;
  const placed = item => item.status === 'used' || item.room_number != null;
  const actionable = item => item && pending.has(item.status) && !placed(item) && item.student_id != null;
  const statusLabel = item => placed(item) ? 'Орналастырылды' : ({new:'Жаңа', review:'Қаралуда', pending:'Күтуде', approved:'Бөлме таңдауын күтеді', rejected:'Қабылданбады'}[item.status] || 'Белгісіз мәртебе');
  let applications = [], selectedKey = null, loading = false, saving = false, loaded = false;
  let pageError = '', decisionError = '', notice = '';
  const drafts = new Map();
  const requestedId = new URLSearchParams(location.search).get('application');
  if (requestedId) $('application-status-filter').value = 'all';
  const selected = () => applications.find(item => keyOf(item) === selectedKey);

  function shownApplications() {
    const term = $('application-search').value.trim().toLocaleLowerCase();
    const filter = $('application-status-filter').value;
    return applications.filter(item => {
      const matches = filter === 'all' || (filter === 'pending' ? pending.has(item.status) && !placed(item) :
        filter === 'used' ? placed(item) : filter === 'approved' ? item.status === 'approved' && !placed(item) : item.status === filter);
      return matches && `${item.full_name || ''} ${item.email || ''} ${item.iin || ''}`.toLocaleLowerCase().includes(term);
    });
  }
  function rememberDraft() {
    if (selectedKey) drafts.set(selectedKey, {decision: $('decision-status').value, reason: $('rejection-reason').value, comment: $('decision-comment').value});
  }
  function selectItem(item) {
    if (saving || loading) return;
    rememberDraft(); selectedKey = item ? keyOf(item) : null; decisionError = ''; notice = '';
    const draft = drafts.get(selectedKey);
    $('decision-status').value = draft?.decision || 'approved';
    $('rejection-reason').value = draft?.reason || '';
    $('decision-comment').value = draft?.comment || '';
    updateUrl(); render();
  }
  function updateUrl() {
    const url = new URL(location.href), item = selected();
    if (item) url.searchParams.set('application', item.id); else url.searchParams.delete('application');
    history.replaceState(null, '', url.pathname + url.search + url.hash);
  }
  function badge(item) {
    return node('span', t(statusLabel(item)), 'desk-status' + (placed(item) || item.status === 'approved' ? ' success' : item.status === 'rejected' ? ' danger' : ''));
  }
  function fact(list, label, value) {
    if (value == null || value === '') return;
    const row = node('div'); row.append(node('dt', t(label)), node('dd', String(value))); list.append(row);
  }
  function renderList() {
    const items = shownApplications(), list = $('application-list');
    const term = $('application-search').value.trim();
    const filter = $('application-status-filter').value;
    list.replaceChildren();
    setText('application-count', loaded ? t('{shown} / {total} өтініш көрсетілді', {shown: items.length, total: applications.length}) : t('Өтініштер жүктелуде…'));
    setText('review-pending-count', loaded ? t('Кезекте: {count}', {count: applications.filter(item => pending.has(item.status) && !placed(item)).length}) : '');
    if (!loaded && !pageError) list.append(node('p', t('Өтініштер жүктелуде…'), 'admin-desk-empty'));
    else if (!items.length) {
      if (pageError && !loaded) list.append(node('p', t('Жаңарту түймесін басып, қайта көріңіз.'), 'admin-desk-empty'));
      else {
        const empty = node('div', '', 'admin-desk-empty-state');
        if (!applications.length) {
          empty.append(node('span', '✓', 'admin-desk-empty-icon'), node('strong', t('Әзірге өтініш жоқ.')),
            node('p', t('Жаңа өтініш түскенде осында көрінеді.')));
        } else if (filter === 'pending' && !term) {
          empty.append(node('span', '✓', 'admin-desk-empty-icon'), node('strong', t('Қарауды күтетін өтініш жоқ.')),
            node('p', t('Өтініштер қаралған сайын кезек тазарады.')));
          const showAll = node('button', t('Барлық өтініштерді көру'), 'button secondary small'); showAll.type = 'button';
          showAll.addEventListener('click', () => { $('application-status-filter').value = 'all'; render(); });
          empty.append(showAll);
        } else {
          empty.append(node('strong', t('Сүзгіге сай өтініш табылмады.')));
          if (filter !== 'all' || term) {
            const showAll = node('button', t('Барлық өтініштерді көру'), 'button secondary small'); showAll.type = 'button';
            showAll.addEventListener('click', () => { $('application-status-filter').value = 'all'; $('application-search').value = ''; render(); });
            empty.append(showAll);
          }
        }
        list.append(empty);
      }
    }
    items.forEach(item => {
      const button = node('button', '', 'admin-desk-list-item'); button.type = 'button';
      button.setAttribute('aria-pressed', String(keyOf(item) === selectedKey));
      button.disabled = saving || loading;
      button.append(node('strong', item.full_name || '—'), node('small', item.email || '—'), node('small', date(item.created_at)), badge(item));
      button.addEventListener('click', () => selectItem(item)); list.append(button);
    });
  }
  function renderDetail() {
    const item = selected(), detail = $('selected-detail'); detail.replaceChildren();
    $('decision-form').hidden = !actionable(item);
    if (!item) { detail.append(node('p', t('Қарау үшін тізімнен өтінішті таңдаңыз.'), 'desk-muted')); return; }
    const header = node('div', '', 'admin-desk-detail-head'), title = node('div');
    title.append(node('h2', item.full_name || '—'), node('small', `№${item.id} · ${date(item.created_at)}`));
    header.append(title, badge(item)); detail.append(header);
    const facts = node('dl', '', 'desk-facts admin-desk-summary-facts');
    fact(facts, 'Өтініштегі санат', t(categories[item.category_key] || item.category_key || 'Жалпы санат'));
    if (item.priority_group != null) fact(facts, 'Кезек тобы', item.priority_group);
    if (item.room_number != null) fact(facts, 'Бөлме', `№${item.room_number}`);
    detail.append(facts);
    const extra = document.createElement('details'); extra.className = 'admin-desk-extra';
    extra.append(node('summary', t('Қосымша мәліметтер')));
    const extraFacts = node('dl', '', 'desk-facts admin-desk-extra-facts');
    fact(extraFacts, 'Email', item.email); fact(extraFacts, 'Телефон', item.phone); fact(extraFacts, 'ЖСН', item.iin);
    fact(extraFacts, 'Оқу орны', item.university); fact(extraFacts, 'Білім беру бағдарламасы', item.program);
    fact(extraFacts, 'Курс', item.study_year); fact(extraFacts, 'Қала', item.origin_city);
    extra.append(extraFacts);
    if (item.guardian_submission === 'present') extra.append(node('p', t('Ата-ана немесе заңды өкіл құжаттарды ұсыну кезінде бірге келеді.'), 'desk-note'));
    if (item.guardian_submission === 'remote') extra.append(node('p', t('Ата-ана немесе заңды өкіл басқа елді мекенде болады. Нотариалды сенімхатты тексеріңіз.'), 'desk-note'));
    if (item.student_note) extra.append(node('p', t('Студент пікірі') + ': ' + item.student_note, 'desk-note'));
    detail.append(extra);
    detail.append(node('h3', t('Құжаттар')));
    const documents = node('ul', '', 'admin-desk-documents');
    if (item.kind === 'documents') (Array.isArray(item.documents_json) ? item.documents_json : []).forEach(document => {
      if (!document || typeof document.key !== 'string') return;
      const row = node('li'), link = node('a'), copy = node('span');
      copy.append(node('strong', t(documentLabels[document.key] || 'Құжат')), node('small', document.name || document.key));
      link.href = `/admin/applications/${encodeURIComponent(item.id)}/documents/${encodeURIComponent(document.key)}`;
      link.title = document.name || document.key;
      link.target = '_blank'; link.rel = 'noopener noreferrer';
      link.append(copy, node('span', '↗')); link.lastChild.setAttribute('aria-hidden', 'true'); row.append(link); documents.append(row);
    });
    if (documents.childElementCount) detail.append(documents);
    else detail.append(node('p', t(item.kind === 'documents' ? 'Құжат тіркелмеген.' : 'Бұл бұрынғы өтініште тіркелген құжаттар жоқ.'), 'desk-muted'));
    detail.append(node('p', t('Өтініштегі санатты растайтын құжаттарды тексеріңіз. Санаттың көрсетілуі оның расталғанын білдірмейді.'), 'desk-note'));
    if (item.admin_comment) { detail.append(node('h3', t('Әкімші пікірі')), node('p', item.admin_comment, 'desk-note')); }
    if (!actionable(item)) {
      const explanation = placed(item) ? 'Студент орналастырылды. Бұл өтініш бойынша шешімді өзгертуге болмайды.' :
        item.status === 'approved' ? 'Өтініш мақұлданды. Студент өз кабинетінде бос бөлмені таңдайды.' :
        item.status === 'rejected' ? 'Өтініш қабылданбады. Шешім мен себебі студент кабинетінде көрсетіледі.' :
        item.student_id == null ? 'Өтініш студент аккаунтымен байланыстырылмаған. Алдымен аккаунт деректерін реттеңіз.' : 'Бұл мәртебеде шешімді өзгертуге болмайды.';
      detail.append(node('p', t(explanation), 'desk-note'));
    }
  }
  function renderDecision() {
    const rejected = $('decision-status').value === 'rejected';
    const reason = $('rejection-reason').value;
    $('decision-approval-note').hidden = rejected;
    $('rejection-reason-wrap').hidden = !rejected;
    $('rejection-reason').required = rejected;
    const needsComment = rejected && reason === 'other';
    setText('comment-label', t(rejected ? needsComment ? 'Бас тарту себебін түсіндіріңіз' : 'Қосымша түсіндірме (міндетті емес)' : 'Пікір (міндетті емес)'));
    $('decision-comment').required = needsComment;
    $('decision-comment').setAttribute('aria-required', String(needsComment));
    setText('comment-help', t(rejected ? needsComment ? 'Студентке жіберілетін бас тарту себебін жазыңыз.' : 'Таңдалған себеп студентке хабарлама болып жіберіледі.' : 'Пікір студент кабинетінде көрсетіледі.'));
    setText('save-decision', t(saving ? 'Сақталуда…' : rejected ? 'Бас тарту' : 'Мақұлдау'));
    $('save-decision').disabled = saving || loading || !actionable(selected());
    message('decision-error', decisionError ? t(decisionError) : '');
  }
  function render() {
    document.querySelector('.admin-desk-review-grid')?.classList.toggle('is-empty', loaded && shownApplications().length === 0);
    message('application-error', pageError ? t(pageError) : '');
    message('application-notice', notice ? t(notice) : '');
    renderList(); renderDetail(); renderDecision();
    ['application-search','application-status-filter','reload-applications','decision-status','rejection-reason','decision-comment'].forEach(id => { $(id).disabled = saving || loading; });
    $('admin-desk').setAttribute('aria-busy', String(saving || loading));
  }
  async function load() {
    if (saving || loading) return;
    rememberDraft(); loading = true; pageError = ''; render();
    try {
      applications = (await api('/admin/applications/data')).applications || [];
      if (!selected()) {
        const item = (!loaded && requestedId ? applications.find(row => String(row.id) === requestedId) : null) || shownApplications()[0];
        selectedKey = item ? keyOf(item) : null;
        const draft = drafts.get(selectedKey);
        $('decision-status').value = draft?.decision || 'approved'; $('rejection-reason').value = draft?.reason || ''; $('decision-comment').value = draft?.comment || '';
        decisionError = '';
      }
      loaded = true; updateUrl();
      document.dispatchEvent(new CustomEvent('smart-hostel-applications-updated', {detail: {pending: applications.filter(item => pending.has(item.status) && !placed(item)).length}}));
    } catch (error) { pageError = error.status ? error.message : 'Сервермен байланыс орнамады. Қайта көріңіз.'; }
    finally { loading = false; render(); }
  }
  $('application-search').addEventListener('input', render);
  $('application-status-filter').addEventListener('change', render);
  $('reload-applications').addEventListener('click', load);
  $('decision-status').addEventListener('change', () => { decisionError = ''; rememberDraft(); renderDecision(); });
  $('rejection-reason').addEventListener('change', () => { decisionError = ''; rememberDraft(); renderDecision(); });
  $('decision-comment').addEventListener('input', () => { rememberDraft(); if (decisionError) { decisionError = ''; renderDecision(); } });
  $('decision-form').addEventListener('submit', async event => {
    event.preventDefault(); const item = selected();
    if (saving || loading || !actionable(item)) return;
    const decision = $('decision-status').value, comment = $('decision-comment').value.trim();
    const reasonCode = $('rejection-reason').value;
    if (decision === 'rejected' && !reasonCode) { decisionError = 'Бас тарту себебін таңдаңыз'; renderDecision(); $('rejection-reason').focus(); return; }
    if (decision === 'rejected' && reasonCode === 'other' && !comment) { decisionError = 'Бас тарту себебін жазыңыз'; renderDecision(); $('decision-comment').focus(); return; }
    rememberDraft(); saving = true; decisionError = ''; notice = ''; render();
    try {
      const url = item.kind === 'documents' ? `/admin/applications/${encodeURIComponent(item.id)}/status` : `/applications/${encodeURIComponent(item.id)}/decide`;
      const reasonData = {reason_code: decision === 'rejected' ? reasonCode : null, language: document.documentElement.lang === 'ru' ? 'ru' : document.documentElement.lang === 'en' ? 'en' : 'kk'};
      const result = await api(url, {method: item.kind === 'documents' ? 'PATCH' : 'PUT', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(item.kind === 'documents' ? {status: decision, comment, ...reasonData} : {decision, comment, ...reasonData})});
      // Preserve the terminal result even if the following network refresh fails.
      item.status = decision; item.admin_comment = result.admin_comment || comment; drafts.delete(keyOf(item));
      $('decision-comment').value = ''; $('rejection-reason').value = ''; notice = decision === 'approved' ? 'Өтініш мақұлданды. Студент енді бөлмені өзі таңдай алады.' : 'Өтініш қабылданбады. Себебі студентке көрсетіледі.';
      saving = false; await load();
    } catch (error) {
      decisionError = error.status ? error.message : 'Сервермен байланыс орнамады. Қайта көріңіз.';
      // A concurrent decision may have made the application terminal; refresh it before another attempt.
      if (error.status === 409) { saving = false; await load(); }
    } finally { saving = false; render(); }
  });
  document.addEventListener('preferenceschange', render);
  load();
})();
