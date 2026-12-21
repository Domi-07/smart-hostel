(() => {
    const { request, money, statusBadge, setMessage, translate: t } = window.adminTools;
    const body = document.getElementById('payment-rows');
    let payments = [];
    function render() {
        const term = document.getElementById('payment-search').value.trim().toLocaleLowerCase();
        const filter = document.getElementById('payment-status-filter').value;
        const list = payments.filter(payment => (filter === 'all' || payment.status === filter) &&
            [payment.full_name, payment.room_number, payment.booking_id, payment.receipt_number].join(' ').toLocaleLowerCase().includes(term));
        body.replaceChildren();
        list.forEach(payment => {
            const row = document.createElement('tr');
            window.adminTools.td(row, payment.full_name);
            window.adminTools.td(row, payment.booking_id);
            window.adminTools.td(row, payment.room_number);
            window.adminTools.td(row, money(payment.amount));
            window.adminTools.td(row, payment.card_brand ? payment.card_brand + ' •••• ' + payment.card_last4 : '—');
            window.adminTools.td(row, window.adminTools.date(payment.paid_at || payment.payment_date));
            const state = document.createElement('td'); state.append(statusBadge(payment.status)); if (payment.is_test || payment.provider === 'sandbox') { const test = document.createElement('small'); test.textContent = ' · ' + t('Сынақ төлемі'); state.append(test); } row.append(state);
            const receiptCell = document.createElement('td');
            if (payment.status === 'paid' && payment.receipt_number) {
                const link = document.createElement('a'); link.href = '/receipts/' + encodeURIComponent(payment.id); link.className = 'button secondary small'; link.textContent = t('Чек'); receiptCell.append(link);
            } else receiptCell.textContent = '—';
            row.append(receiptCell); body.append(row);
        });
        if (!body.children.length) {
            const row = document.createElement('tr'); const cell = document.createElement('td');
            cell.colSpan = 8; cell.className = 'empty-state'; cell.textContent = t('Төлем жазбалары табылмады.'); row.append(cell); body.append(row);
        }
    }
    async function load() { payments = await request('/payments?area=admin'); render(); }
    document.getElementById('payment-search').addEventListener('input', render);
    document.getElementById('payment-status-filter').addEventListener('change', render);
    load().catch(error => setMessage(document.getElementById('payment-list-message'), error.message, 'error'));
})();
