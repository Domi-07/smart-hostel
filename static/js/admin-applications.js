(() => {
    const {request: api, money, translate: t} = window.adminTools;
    const $ = id => document.getElementById(id);
    const node = (tag, text, className = '') => Object.assign(document.createElement(tag), {textContent: text, className});
    const labels = {pending:'Күтуде', new:'Жаңа', review:'Қаралуда', approved:'Қабылданды', rejected:'Қабылданбады', used:'Орналастырылды'};
    const categories = {orphan:'Жетім немесе қамқорлықсыз қалған студент', disability:'Мүгедектігі бар студент', family_disability:'Мүгедектігі бар баланы тәрбиелеп отырған отбасы', other_city:'Басқа қаладан келген студент', statutory:'Әлеуметтік санат', general:'Жалпы санат'};
    const documentLabels = {identity:'Жеке куәлік', property:'Тұрғын үй анықтамасы', orphan:'Мәртебе құжаты', disability:'Мүгедектік анықтамасы', residence:'Тұратын жер анықтамасы', status:'Әлеуметтік мәртебе', power_of_attorney:'Сенімхат'};
    let applications = [], selected = null, decision = null, rooms = [], percent = 0;
    const localToday = () => { const now = new Date(); return new Date(now - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10); };

    function render() {
        const term = $('application-search').value.trim().toLocaleLowerCase();
        const filter = $('application-status-filter').value;
        const shown = applications.filter(item => (filter === 'all' || item.status === filter) &&
            `${item.full_name || ''} ${item.email || ''} ${item.iin || ''}`.toLocaleLowerCase().includes(term));
        $('application-count').textContent = ` · ${shown.length}`;
        const body = $('application-rows'); body.replaceChildren();
        if (!shown.length) {
            const row = document.createElement('tr'), cell = node('td', t(applications.length ? 'Сүзгіге сай өтініш табылмады.' : 'Жіберілген өтініштер әзірге жоқ.'), 'empty-state');
            cell.colSpan = 6; row.append(cell); body.append(row); return;
        }
        shown.forEach(item => {
            const row = document.createElement('tr');
            const name = node('td', item.full_name || '—'); name.append(node('small', `№${item.id}`, 'application-meta'));
            const email = node('td', item.email || '—');
            const created = node('td', item.created_at ? new Date(item.created_at).toLocaleDateString(window.smartHostelLocale ? window.smartHostelLocale() : 'kk-KZ') : '—');
            const status = document.createElement('td');
            status.append(node('span', t(labels[item.status] || item.status), 'status-badge' + (item.status === 'used' || item.status === 'approved' ? ' success' : item.status === 'rejected' ? ' danger' : '')));
            if (item.room_number) status.append(node('small', `Бөлме №${item.room_number}`, 'application-meta'));
            const details = node('td', t(categories[item.category_key] || item.category_key));
            if (Number(item.discount_percent) > 0) details.append(node('small', `Жеңілдік: ${item.discount_percent}%`, 'application-meta'));
            if (item.admin_comment || item.student_note) details.append(node('small', item.admin_comment || item.student_note, 'application-meta'));
            if (item.kind === 'documents') {
                const links = node('div', '', 'application-document-links');
                (Array.isArray(item.documents_json) ? item.documents_json : []).forEach(document => {
                    const link = node('a', t(documentLabels[document.key] || document.key));
                    link.href = `/admin/applications/${encodeURIComponent(item.id)}/documents/${encodeURIComponent(document.key)}`;
                    link.target = '_blank'; link.rel = 'noopener'; link.title = document.name; links.append(link);
                });
                if (!links.childElementCount) links.append(node('small', 'Құжат тіркелмеген'));
                details.append(links);
            }
            const actions = document.createElement('td'), group = node('div', '', 'application-actions');
            if (!item.student_id) group.append(node('small', 'Студент аккаунтымен байланысы жоқ. Деректерін реттеңіз.'));
            else if (['pending','new','review','approved'].includes(item.status) && !item.room_number) {
                if (item.kind === 'documents' && item.status === 'new') group.append(decisionButton(item, 'review', 'Қарауға алу'));
                group.append(decisionButton(item, 'approved', 'Мақұлдау және орналастыру'), decisionButton(item, 'rejected', 'Қабылдамау'));
            } else group.textContent = '—';
            actions.append(group); row.append(name, email, created, status, details, actions); body.append(row);
        });
    }

    function updateQuote() {
        const room = rooms.find(item => Number(item.id) === Number($('decision-room').value));
        if (!room) { $('placement-quote').textContent = rooms.length ? 'Соманы көру үшін бөлмені таңдаңыз.' : 'Қазір бос бөлме жоқ. Бөлмелер бөлімінде орын қосыңыз.'; return; }
        const due = Math.round(Number(room.price) * (100 - percent)) / 100;
        $('placement-quote').textContent = `Айлық баға: ${money(room.price)} · Жеңілдік: ${percent}% · Төленетін сома: ${money(due)}`;
    }

    function decisionButton(item, next, label) {
        const button = node('button', t(label), 'button small ' + (next === 'approved' ? 'primary' : 'secondary')); button.type = 'button';
        button.addEventListener('click', async () => {
            selected = item; decision = next;
            $('decision-applicant').textContent = `${item.full_name} · ${item.email}`;
            const title = next === 'approved' ? 'Өтінішті мақұлдау және бөлме бекіту' : next === 'rejected' ? 'Өтінішті қабылдамау' : 'Өтінішті қарауға алу';
            $('decision-title').dataset.i18n = title; $('decision-title').textContent = t(title);
            $('decision-comment').value = ''; $('decision-error').textContent = '';
            $('decision-placement').hidden = next !== 'approved'; $('save-decision').disabled = next === 'approved';
            $('decision-modal').hidden = false;
            if (next !== 'approved') return;
            rooms = []; $('decision-room').replaceChildren(node('option', 'Жүктелуде...'));
            $('decision-check-in').min = localToday(); $('decision-check-in').value = localToday(); $('decision-check-out').value = '';
            try {
                const [catalog, discounts] = await Promise.all([api('/catalog/rooms'), api('/admin/category-discounts')]);
                if (selected !== item || $('decision-modal').hidden) return;
                percent = Number(discounts.categories.find(category => category.key === item.category_key)?.discount_percent || 0);
                rooms = (catalog.rooms || []).filter(room => Number(room.available_places) > 0 && ['available','occupied'].includes(room.status));
                const placeholder = node('option', 'Бөлмені таңдаңыз'); placeholder.value = ''; $('decision-room').replaceChildren(placeholder);
                rooms.forEach(room => { const option = node('option', `№${room.room_number} · ${room.floor}-қабат · ${room.available_places} бос орын · ${money(room.price)}`); option.value = room.id; $('decision-room').append(option); });
                $('save-decision').disabled = !rooms.length; updateQuote();
            } catch (error) { $('decision-error').textContent = error.message; }
        });
        return button;
    }

    async function load() {
        $('application-message').textContent = ''; $('reload-applications').disabled = true;
        try {
            applications = (await api('/admin/applications/data')).applications || []; render();
            document.dispatchEvent(new CustomEvent('smart-hostel-applications-updated', {detail:{pending:applications.filter(item => ['pending','new','review'].includes(item.status)).length}}));
        }
        catch (error) { $('application-rows').replaceChildren(); $('application-message').textContent = error.message; $('application-count').textContent = ' · Жүктеу қатесі'; }
        finally { $('reload-applications').disabled = false; }
    }
    $('application-search').addEventListener('input', render);
    $('application-status-filter').addEventListener('change', render);
    $('reload-applications').addEventListener('click', load);
    $('decision-room').addEventListener('change', updateQuote);
    $('save-decision').addEventListener('click', async () => {
        if (!selected) return;
        const data = {comment: $('decision-comment').value};
        if (decision === 'approved') {
            if (![...$('decision-placement').querySelectorAll('input, select')].every(input => input.reportValidity())) return;
            data.room_id = Number($('decision-room').value); data.check_in = $('decision-check-in').value; data.check_out = $('decision-check-out').value || null;
        }
        $('save-decision').disabled = true; $('decision-error').textContent = '';
        try {
            if (selected.kind === 'documents') await api(`/admin/applications/${encodeURIComponent(selected.id)}/status`, {method:'PATCH', headers:{'Content-Type':'application/json'}, body:JSON.stringify({...data, status:decision})});
            else await api(`/applications/${encodeURIComponent(selected.id)}/decide`, {method:'PUT', headers:{'Content-Type':'application/json'}, body:JSON.stringify({...data, decision})});
            $('decision-modal').hidden = true; await load();
        } catch (error) { $('decision-error').textContent = error.message; }
        finally { $('save-decision').disabled = false; }
    });
    load();
})();
