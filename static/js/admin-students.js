(() => {
    const { request, statusBadge, setMessage, openModal, closeModals, translate: t } = window.adminTools;
    const rows = document.getElementById('student-rows');
    let students = [];
    let bookings = [];
    let rooms = [];
    let selectedStudent = null;

    function studentBooking(studentId) {
        return bookings.find(item => Number(item.student_id) === Number(studentId) && item.status === 'active');
    }
    function render() {
        const term = document.getElementById('student-search').value.trim().toLocaleLowerCase();
        const filter = document.getElementById('student-room-filter').value;
        const list = students.filter(student => {
            const matches = (String(student.full_name || '').toLocaleLowerCase() + ' ' + String(student.email || '').toLocaleLowerCase()).includes(term);
            const assigned = student.room_id != null;
            return matches && (filter === 'all' || filter === 'assigned' && assigned || filter === 'none' && !assigned);
        });
        rows.replaceChildren();
        list.forEach(student => {
            const row = document.createElement('tr');
            const booking = studentBooking(student.id);
            const roomRecord = rooms.find(item => Number(item.id) === Number(student.room_id));
            const room = student.room_id == null ? t('Бөлме бекітілмеген') : roomRecord?.room_number || String(student.room_id);
            const info = document.createElement('td');
            const name = document.createElement('strong'); name.textContent = student.full_name || '—';
            info.append(name); row.append(info);
            window.adminTools.td(row, student.email);
            window.adminTools.td(row, student.phone);
            window.adminTools.td(row, room);
            const statusCell = document.createElement('td');
            if (booking) statusCell.append(statusBadge(booking.status));
            else if (student.room_id != null) {
                const missing = document.createElement('span'); missing.className = 'status-badge'; missing.textContent = t('Бронь жазбасы жоқ'); statusCell.append(missing);
            } else statusCell.textContent = '—';
            row.append(statusCell);
            const actions = document.createElement('td');
            if (student.room_id != null || booking) {
                const button = document.createElement('button');
                button.type = 'button'; button.className = 'button secondary small'; button.textContent = t('Тұруды аяқтау');
                button.addEventListener('click', () => {
                    selectedStudent = student;
                    document.getElementById('evict-copy').textContent = (student.full_name || t('Студент')) + ' · ' + t('Бөлме') + ' ' + room;
                    setMessage(document.getElementById('evict-message'), '');
                    openModal('evict-modal');
                });
                actions.append(button);
            } else {
                actions.textContent = t('Әрекет қажет емес');
            }
            row.append(actions); rows.append(row);
        });
        if (!rows.children.length) {
            const row = document.createElement('tr'); const cell = document.createElement('td');
            cell.colSpan = 6; cell.className = 'empty-state'; cell.textContent = t('Студенттер табылмады.'); row.append(cell); rows.append(row);
        }
    }
    async function load() {
        [students, bookings, rooms] = await Promise.all([request('/students'), request('/bookings'), request('/rooms')]);
        render();
    }
    document.getElementById('student-search').addEventListener('input', render);
    document.getElementById('student-room-filter').addEventListener('change', render);
    document.getElementById('confirm-evict').addEventListener('click', async event => {
        if (!selectedStudent) return;
        const button = event.currentTarget; button.disabled = true;
        try {
            await request('/admin/students/' + encodeURIComponent(selectedStudent.id) + '/evict', { method: 'POST' });
            closeModals(); await load();
        } catch (error) { setMessage(document.getElementById('evict-message'), error.message, 'error'); }
        finally { button.disabled = false; }
    });
    load().catch(error => setMessage(document.getElementById('student-list-message'), error.message, 'error'));
})();
