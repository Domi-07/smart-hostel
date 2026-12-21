(() => {
  const $ = id => document.getElementById(id);
  const t = key => window.smartHostelTranslate ? window.smartHostelTranslate(key) : key;
  const {request, money, date} = window.adminTools;
  const svgNS = 'http://www.w3.org/2000/svg';
  const locale = () => window.smartHostelLocale ? window.smartHostelLocale() : 'kk-KZ';
  let loadSequence = 0;

  function addSvg(parent, tag, attrs = {}, text = '') {
    const el = document.createElementNS(svgNS, tag);
    Object.entries(attrs).forEach(([key, value]) => el.setAttribute(key, String(value)));
    if (text) el.textContent = text;
    parent.append(el);
    return el;
  }

  function renderChart(id, rows, valueKey, isMoney = false) {
    const target = $(id);
    target.replaceChildren();
    const svg = document.createElementNS(svgNS, 'svg');
    svg.setAttribute('viewBox', '0 0 760 250');
    svg.setAttribute('role', 'presentation');
    const left = 42, right = 738, top = 30, baseline = 205;
    const height = baseline - top;
    const values = rows.map(row => Number(row[valueKey] || 0));
    const maximum = Math.max(0, ...values);
    [0, .5, 1].forEach(fraction => {
      const y = baseline - height * fraction;
      addSvg(svg, 'line', {x1:left, y1:y, x2:right, y2:y, class:'chart-grid-line'});
    });
    const slot = (right - left) / Math.max(rows.length, 1);
    rows.forEach((row, index) => {
      const value = values[index];
      const center = left + slot * (index + .5);
      const barHeight = maximum ? Math.max(2, value / maximum * height) : 2;
      const labelDate = new Date(`${row.month}-01T12:00:00`);
      const monthLabel = labelDate.toLocaleDateString(locale(), {month:'short'});
      const formatted = isMoney
        ? new Intl.NumberFormat(locale(), {notation:'compact', maximumFractionDigits:1}).format(value) + ' ₸'
        : new Intl.NumberFormat(locale()).format(value);
      const rect = addSvg(svg, 'rect', {
        x:center - Math.min(36, slot * .46) / 2, y:baseline - barHeight,
        width:Math.min(36, slot * .46), height:barHeight, class:'chart-bar', rx:5,
      });
      addSvg(rect, 'title', {}, `${monthLabel}: ${formatted}`);
      addSvg(svg, 'text', {x:center, y:Math.max(top - 8, baseline - barHeight - 7), class:'chart-value'}, formatted);
      addSvg(svg, 'text', {x:center, y:baseline + 24, class:'chart-month'}, monthLabel);
    });
    target.setAttribute('aria-label', t('Бұл кезеңдегі айлық деректер графигі'));
    target.append(svg);
  }

  function renderRooms(rows) {
    const body = $('room-payment-rows');
    body.replaceChildren();
    const empty = rows.length === 0;
    $('room-payment-empty').hidden = !empty;
    rows.forEach(room => {
      const tr = document.createElement('tr');
      [room.room_number || t('Бөлмесі көрсетілмеген'),
       new Intl.NumberFormat(locale()).format(Number(room.payments_count || 0)),
       money(room.paid_amount), money(room.test_amount)].forEach(value => {
        const td = document.createElement('td'); td.textContent = String(value); tr.append(td);
      });
      body.append(tr);
    });
    const total = rows.reduce((sum, room) => sum + Number(room.paid_amount || 0), 0);
    $('room-payment-total').textContent = money(total);
  }

  function renderMonthly(rows) {
    const body = $('monthly-report-rows');
    body.replaceChildren();
    rows.forEach(row => {
      const tr = document.createElement('tr');
      const month = new Date(`${row.month}-01T12:00:00`).toLocaleDateString(locale(), {month:'long', year:'numeric'});
      [month, new Intl.NumberFormat(locale()).format(Number(row.registrations || 0)),
       new Intl.NumberFormat(locale()).format(Number(row.applications || 0)),
       money(row.payments_amount), money(row.real_amount), money(row.test_amount),
       new Intl.NumberFormat(locale()).format(Number(row.payments_count || 0)),
       new Intl.NumberFormat(locale()).format(Number(row.test_count || 0))]
        .forEach(value => { const td = document.createElement('td'); td.textContent = String(value); tr.append(td); });
      body.append(tr);
    });
  }

  function render(data) {
    $('report-registrations').textContent = new Intl.NumberFormat(locale()).format(data.totals.registrations);
    $('report-applications').textContent = new Intl.NumberFormat(locale()).format(data.totals.applications);
    $('report-real-revenue').textContent = money(data.totals.real_amount);
    $('report-test-revenue').textContent = money(data.totals.test_amount);
    $('report-payment-count').textContent = new Intl.NumberFormat(locale()).format(data.totals.payments_count);
    $('report-test-count').textContent = new Intl.NumberFormat(locale()).format(data.totals.test_count);
    const range = `${t('Есеп кезеңі')}: ${date(data.start)} — ${date(data.end)}`;
    $('report-range').textContent = range;
    $('report-print-range').textContent = range;
    renderChart('registrations-chart', data.monthly, 'registrations');
    renderChart('applications-chart', data.monthly, 'applications');
    renderChart('income-chart', data.monthly, 'payments_amount', true);
    renderMonthly(data.monthly);
    renderRooms(data.rooms || []);
  }

  async function load() {
    const sequence = ++loadSequence;
    const period = $('report-period').value;
    const year = $('report-year').value;
    const params = new URLSearchParams({period, year});
    $('admin-reports').setAttribute('aria-busy', 'true');
    $('refresh-report').disabled = true;
    $('export-excel').disabled = true;
    $('export-pdf').disabled = true;
    $('report-error').hidden = true;
    $('report-error').textContent = '';
    $('report-range').textContent = t('Есеп деректері жүктелуде…');
    try {
      const data = await request('/admin/reports/data?' + params.toString());
      if (sequence !== loadSequence) return;
      render(data);
    } catch (error) {
      if (sequence !== loadSequence) return;
      $('report-error').textContent = t(error.message || 'Есеп деректері жүктелмеді. Қайта көріңіз.');
      $('report-error').hidden = false;
    } finally {
      if (sequence === loadSequence) {
        $('admin-reports').setAttribute('aria-busy', 'false');
        $('refresh-report').disabled = false;
        $('export-excel').disabled = false;
        $('export-pdf').disabled = false;
      }
    }
  }

  function updateExport() {
    const params = new URLSearchParams({
      period:$('report-period').value,
      year:$('report-year').value,
      lang:document.documentElement.lang === 'ru' ? 'ru' : document.documentElement.lang === 'en' ? 'en' : 'kk',
    });
    window.location.assign('/admin/reports/export.xlsx?' + params.toString());
  }

  const currentYear = new Date().getFullYear();
  for (let year = currentYear; year >= Math.max(2020, currentYear - 10); year--) {
    const option = document.createElement('option'); option.value = String(year); option.textContent = String(year);
    $('report-year').append(option);
  }
  $('report-period').addEventListener('change', () => {
    $('report-year-wrap').hidden = $('report-period').value !== 'year';
    load();
  });
  $('report-year').addEventListener('change', load);
  $('refresh-report').addEventListener('click', load);
  $('export-excel').addEventListener('click', updateExport);
  $('export-pdf').addEventListener('click', () => window.print());
  document.addEventListener('preferenceschange', () => { if (loadSequence) load(); });
  load();
})();
