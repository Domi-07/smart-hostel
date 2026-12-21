(() => {
    const t = key => window.smartHostelTranslate ? window.smartHostelTranslate(key) : key;
    const request = async (url, options = {}) => {
        const response = await fetch(url, { credentials: 'same-origin', ...options });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(window.smartHostelError(data.detail) || t('Сұрауды орындау мүмкін болмады.'));
        return data;
    };
    const money = value => window.formatPriceKzt(value);
    const date = value => {
        if (!value) return '—';
        const parsed = new Date(value);
        return Number.isNaN(parsed.getTime()) ? String(value) : parsed.toLocaleDateString(window.smartHostelLocale ? window.smartHostelLocale() : 'kk-KZ');
    };
    const statusLabel = value => {
        const labels = {
            available: 'Бос', occupied: 'Толған', maintenance: 'Жөндеуде',
            active: 'Белсенді', cancelled: 'Бас тартылған', pending: 'Күтуде',
            approved: 'Қабылданды', rejected: 'Қабылданбады', used: 'Орналастырылды',
            paid: 'Төленді', failed: 'Өтпеді', new: 'Жаңа', in_progress: 'Қаралуда', resolved: 'Шешілді'
        };
        return t(labels[value] || value || '—');
    };
    const setMessage = (element, value, kind = '') => {
        element.textContent = t(value || '');
        element.className = 'form-message' + (kind ? ' ' + kind : '');
    };
    const statusBadge = value => {
        const badge = document.createElement('span');
        badge.className = 'status-badge' + (value === 'paid' || value === 'approved' || value === 'available' ? ' success' : value === 'failed' || value === 'rejected' || value === 'cancelled' ? ' danger' : '');
        badge.textContent = statusLabel(value);
        return badge;
    };
    const td = (row, value) => {
        const cell = document.createElement('td');
        cell.textContent = value == null || value === '' ? '—' : String(value);
        row.append(cell);
        return cell;
    };
    const openModal = id => { document.getElementById(id).hidden = false; };
    const closeModals = () => { document.querySelectorAll('.modal-overlay').forEach(modal => { modal.hidden = true; }); };
    document.querySelectorAll('[data-close-modal]').forEach(button => button.addEventListener('click', closeModals));
    document.querySelectorAll('.modal-overlay').forEach(modal => modal.addEventListener('click', event => { if (event.target === modal) modal.hidden = true; }));
    window.adminTools = { request, money, date, statusLabel, statusBadge, setMessage, td, openModal, closeModals, translate: t };
})();
