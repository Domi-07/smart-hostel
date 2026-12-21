(() => {
  const t = (key, values) => window.smartHostelTranslate ? window.smartHostelTranslate(key, values) : key;
  const node = (tag, text = '', className = '') => Object.assign(document.createElement(tag), {textContent: text, className});
  const api = async (url, options = {}) => {
    let response;
    try { response = await fetch(url, {credentials: 'same-origin', ...options}); }
    catch { throw new Error(t('Сервермен байланыс орнамады. Қайта көріңіз.')); }
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      const error = new Error(t(window.smartHostelError?.(data.detail) || 'Сұрауды орындау мүмкін болмады.'));
      error.status = response.status; throw error;
    }
    return data;
  };
  const money = value => value == null ? '—' : Number(value).toLocaleString(window.smartHostelLocale ? window.smartHostelLocale() : 'kk-KZ', {maximumFractionDigits: 2}) + ' ₸';
  const date = value => {
    if (!value) return '—';
    const parsed = new Date(/^\d{4}-\d{2}-\d{2}$/.test(value) ? value + 'T12:00:00' : value);
    return Number.isNaN(parsed.getTime()) ? '—' : parsed.toLocaleDateString(window.smartHostelLocale ? window.smartHostelLocale() : 'kk-KZ');
  };
  const today = () => { const now = new Date(); return new Date(now - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10); };
  const setText = (id, text) => { const element = document.getElementById(id); if (element) element.textContent = text; };
  const message = (id, text) => { const element = document.getElementById(id); element.textContent = text || ''; element.hidden = !text; };
  document.querySelectorAll('[data-close-modal]').forEach(button => button.addEventListener('click', () => {
    const modal = button.closest('.modal-overlay'); if (modal && modal.dataset.busy !== 'true') modal.hidden = true;
  }));
  window.panelTools = {t, node, api, money, date, today, setText, message};
})();
