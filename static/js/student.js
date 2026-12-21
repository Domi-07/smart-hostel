(() => {
    const t = key => window.smartHostelTranslate ? window.smartHostelTranslate(key) : key;
    const $ = id => document.getElementById(id);
    const money = value => window.formatPriceKzt(value);
    const api = async url => { const response = await fetch(url, {credentials:'same-origin'}); const data = await response.json(); if (!response.ok) throw new Error(window.smartHostelError(data.detail)); return data; };
    const node = (tag, text, className = '') => Object.assign(document.createElement(tag), {textContent:text, className});
    const date = value => value ? new Date(value).toLocaleDateString(window.smartHostelLocale ? window.smartHostelLocale() : 'kk-KZ') : '—';
    const labels = {paid:'Төленді', pending:'Күтуде', failed:'Өтпеді'};
    function step(number, complete = false) {
        const done = complete ? 3 : number - 1;
        $('progress-count').textContent = `${done} / 3`; $('current-step-number').textContent = `${number} / 3`;
        for (let index = 1; index <= 3; index++) {
            const item = $(`roadmap-step-${index}`); item.classList.toggle('done', index <= done); item.classList.toggle('current', index === number && !complete);
            item.querySelector('[data-step-status]').textContent = t(index <= done ? 'Орындалды' : index === number ? 'Қазір' : 'Кезекте');
        }
        const titles = ['Өтініш жіберу', 'Өтінішті қарау және бөлме бекіту', 'Төлем'];
        const descriptions = ['Құжаттарыңызды тіркеп, жатақханаға өтініш жіберіңіз.', 'Өтінішіңізді әкімші қарап, мақұлдағанда бөлмені бекітеді.', 'Бекітілген бөлме бойынша төлемді аяқтаңыз.'];
        $('current-step-title').textContent = t(complete ? 'Орналасу рәсімделді' : titles[number - 1]);
        $('current-step-description').textContent = t(complete ? 'Өтініш мақұлданып, бөлме бекітілді. Төленбеген сома жоқ.' : descriptions[number - 1]);
        $('step-card-head').className = 'step-card-head' + (number === 2 ? ' amber' : number === 3 ? ' green' : '');
    }
    function history(rows) {
        const list = $('payment-history'); list.replaceChildren();
        if (!rows.length) { list.append(node('p', t('Төлемдер әзірге жоқ.'), 'empty-state')); return; }
        rows.forEach(payment => {
            const row = node('div', '', 'history-row'), copy = node('div', '');
            copy.append(node('strong', money(payment.amount)), node('div', date(payment.paid_at || payment.payment_date), 'history-meta'));
            row.append(copy, node('span', t(labels[payment.status] || payment.status), 'status-badge' + (payment.status === 'paid' ? ' success' : payment.status === 'failed' ? ' danger' : '')));
            if (payment.status === 'paid' && payment.receipt_number) { const link = node('a', t('Чекті ашу'), 'button secondary small'); link.href = `/receipts/${encodeURIComponent(payment.id)}`; row.append(link); }
            list.append(row);
        });
    }
    function announcements(rows) {
        const list = $('student-announcements'); list.replaceChildren();
        if (!rows.length) { list.append(node('p', t('Әкімші әзірге хабарландыру жарияламаған.'), 'empty-state')); return; }
        rows.slice(0, 3).forEach(item => { const card = node('article', '', 'announcement-history-card'); card.append(node('h3', item.title), node('span', date(item.created_at), 'history-date'), node('p', item.body)); list.append(card); });
    }
    async function load() {
        const [data, appData, payments] = await Promise.all([api('/student-dashboard'), api('/applications?area=student'), api('/payments?area=student')]);
        const applications = appData.applications || [], application = applications[0], status = application?.status;
        const active = data.booking_id && data.booking_status === 'active';
        const paid = Boolean(data.payment_complete), due = active && !paid ? Number(data.price || 0) : 0;
        $('today-date').textContent = window.formatPortalLongDate(new Date()); $('student-name').textContent = data.full_name;
        $('student-application-count').textContent = applications.length;
        $('student-approved-count').textContent = applications.filter(item => ['approved','used'].includes(item.status)).length;
        $('student-room-summary').textContent = data.room_number ? `№${data.room_number}` : 'Әлі бекітілмеген';
        $('student-due-summary').textContent = money(due); $('student-payment-reminder').hidden = due <= 0;
        $('student-payment-reminder-text').textContent = `Бекітілген бөлме бойынша ${money(due)} төлем күтіп тұр.`;
        history(payments); announcements(data.announcements || []);
        ['document-application-link','waiting-state','rejected-state','payment-state','placement-note'].forEach(id => { $(id).hidden = true; });
        if (active) {
            step(3, paid); $('payment-state').hidden = false;
            $('payment-room').textContent = data.room_number || '—'; $('payment-period').textContent = `${date(data.check_in)} — ${data.check_out ? date(data.check_out) : 'мерзімсіз'}`;
            $('payment-amount').textContent = money(data.price);
            $('payment-status').textContent = Number(data.price) === 0 ? 'Жеңілдікпен толық өтелді' : t(paid ? 'Төленді' : 'Күтуде');
            $('student-rate-breakdown').textContent = Number(data.discount_percent) > 0 ? `Айлық баға: ${money(data.base_amount)} · Жеңілдік: ${data.discount_percent}%` : '';
            $('pay-link').hidden = paid; $('pay-link').href = `/payment?booking_id=${encodeURIComponent(data.booking_id)}`;
        } else if (data.room_id) { step(2); $('placement-note').hidden = false; }
        else if (status === 'pending' || status === 'approved') { step(2); $('waiting-state').hidden = false; $('application-date').textContent = date(application.created_at); }
        else if (status === 'rejected') { step(1); $('rejected-state').hidden = false; $('rejection-comment').textContent = application.admin_comment || 'Өтінішіңіз қабылданбады. Мәліметтерді толықтырып, қайта жіберіңіз.'; }
        else { step(1); $('document-application-link').hidden = false; }
        $('my-room').textContent = data.room_number || '—'; $('monthly-amount').textContent = data.price == null ? '—' : money(data.price);
    }
    $('resubmit-application').addEventListener('click', () => window.location.assign('/apply?reapply=1'));
    load().catch(error => { $('application-message').textContent = error.message || 'Жеке кабинетті жүктеу мүмкін болмады.'; });
})();
