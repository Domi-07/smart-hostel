(() => {
    const { request, statusBadge, setMessage, openModal, closeModals, translate: t } = window.adminTools;
    const rows = document.getElementById('booking-rows');
    let bookings = [];
    let students = [];
    let rooms = [];
    let selectedBooking = null;
    const byId = (list, id) => list.find(item => Number(item.id) === Number(id));
    function render() {
        const term = document.getElementById('booking-search').value.trim().toLocaleLowerCase();
        const filter = document.getElementById('booking-status-filter').value;
        const list = bookings.filter(booking => {
            const student = byId(students, booking.student_id);
            const room = byId(rooms, booking.room_id);
            const text = [booking.id, student?.full_name, student?.email, room?.room_number].join(' ').toLocaleLowerCase();
            return (filter === 'all' || booking.status === filter) && text.includes(term);
        });
        rows.replaceChildren();
        list.forEach(booking => {
            const row = document.createElement('tr');
            const student = byId(students, booking.student_id);
            const room = byId(rooms, booking.room_id);
            window.adminTools.td(row, booking.id);
            const studentCell = document.createElement('td');
            const name = document.createElement('strong'); name.textContent = student?.full_name || '—';
            const email = document.createElement('div'); email.className = 'history-meta'; email.textContent = student?.email || '';
            studentCell.append(name, email); row.append(studentCell);
            window.adminTools.td(row, room?.room_number || booking.room_id);
            window.adminTools.td(row, window.adminTools.date(booking.check_in));
            window.adminTools.td(row, window.adminTools.date(booking.check_out));
            const statusCell = document.createElement('td'); statusCell.append(statusBadge(booking.status)); row.append(statusCell);
            const actionCell = document.createElement('td');
            if (booking.status === 'active') {
                const button = document.createElement('button'); button.type = 'button'; button.className = 'button secondary small'; button.textContent = t('Броньды тоқтату');
                button.addEventListener('click', () => {
                    selectedBooking = booking;
                    document.getElementById('cancel-booking-copy').textContent = t('Бронь №') + ' ' + booking.id + ' · ' + (student?.full_name || '') + ' · ' + t('Бөлме') + ' ' + (room?.room_number || '—');
                    setMessage(document.getElementById('cancel-booking-message'), ''); openModal('cancel-booking-modal');
                }); actionCell.append(button);
            } else actionCell.textContent = '—';
            row.append(actionCell); rows.append(row);
        });
        if (!rows.children.length) {
            const row = document.createElement('tr'); const cell = document.createElement('td');
            cell.colSpan = 7; cell.className = 'empty-state'; cell.textContent = t('Броньдар табылмады.'); row.append(cell); rows.append(row);
        }
    }
    async function load() {
        [bookings, students, rooms] = await Promise.all([request('/bookings'), request('/students'), request('/rooms')]); render();
    }
    document.getElementById('booking-search').addEventListener('input', render);
    document.getElementById('booking-status-filter').addEventListener('change', render);
    document.getElementById('confirm-cancel-booking').addEventListener('click', async event => {
        if (!selectedBooking) return;
        const button = event.currentTarget; button.disabled = true;
        try {
            await request('/bookings/' + encodeURIComponent(selectedBooking.id) + '/cancel', { method: 'PUT' });
            closeModals(); await load();
        } catch (error) { setMessage(document.getElementById('cancel-booking-message'), error.message, 'error'); }
        finally { button.disabled = false; }
    });
    load().catch(error => setMessage(document.getElementById('booking-list-message'), error.message, 'error'));
})();
