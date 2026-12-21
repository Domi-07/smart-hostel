(() => {
    const tools = window.adminTools;
    const { request, money, statusLabel, statusBadge, setMessage, openModal, closeModals, translate: t } = tools;
    const body = document.getElementById('room-rows');
    let rooms = [];
    let students = [];
    let bookings = [];
    let roomToEdit = null;
    let roomToDelete = null;

    function filteredRooms() {
        const term = document.getElementById('room-search').value.trim().toLocaleLowerCase();
        const filter = document.getElementById('room-status-filter').value;
        return rooms.filter(room => (filter === 'all' || room.status === filter) && String(room.room_number).toLocaleLowerCase().includes(term));
    }
    function render() {
        body.replaceChildren();
        for (const room of filteredRooms()) {
            const row = document.createElement('tr');
            const occupied = students.filter(student => Number(student.room_id) === Number(room.id)).length;
            tools.td(row, room.room_number);
            tools.td(row, room.floor);
            tools.td(row, occupied + ' / ' + room.capacity);
            tools.td(row, money(room.price));
            const statusCell = document.createElement('td');
            statusCell.append(statusBadge(room.status));
            row.append(statusCell);
            const actions = document.createElement('td');
            actions.className = 'row-actions';
            const edit = document.createElement('button');
            edit.type = 'button'; edit.className = 'button secondary small'; edit.textContent = t('Өзгерту');
            edit.addEventListener('click', () => startEdit(room));
            const remove = document.createElement('button');
            remove.type = 'button'; remove.className = 'button secondary small'; remove.textContent = t('Өшіру');
            remove.addEventListener('click', () => startDelete(room));
            actions.append(edit, remove);
            row.append(actions);
            body.append(row);
        }
        if (!body.children.length) {
            const row = document.createElement('tr');
            const cell = document.createElement('td');
            cell.colSpan = 6; cell.className = 'empty-state'; cell.textContent = t('Бөлмелер табылмады.');
            row.append(cell); body.append(row);
        }
    }
    function startEdit(room) {
        roomToEdit = room;
        document.getElementById('edit-room-number').value = room.room_number;
        document.getElementById('edit-room-floor').value = room.floor;
        document.getElementById('edit-room-capacity').value = room.capacity;
        document.getElementById('edit-room-price').value = room.price;
        document.getElementById('edit-room-status').value = room.status;
        setMessage(document.getElementById('edit-room-message'), '');
        openModal('room-edit-modal');
    }
    function startDelete(room) {
        roomToDelete = room;
        const count = bookings.filter(booking => Number(booking.room_id) === Number(room.id)).length;
        const occupied = students.filter(student => Number(student.room_id) === Number(room.id)).length;
        document.getElementById('room-delete-copy').textContent = t('Бөлме') + ' ' + room.room_number + '. ' + t('Тұрғындар') + ': ' + occupied + '. ' + t('Бронь тарихы') + ': ' + count + '.';
        setMessage(document.getElementById('delete-room-message'), '');
        openModal('room-delete-modal');
    }
    async function load() {
        [rooms, students, bookings] = await Promise.all([request('/rooms'), request('/students'), request('/bookings')]);
        render();
    }

    document.getElementById('room-search').addEventListener('input', render);
    document.getElementById('room-status-filter').addEventListener('change', render);
    document.getElementById('create-room-form').addEventListener('submit', async event => {
        event.preventDefault();
        const form = event.currentTarget;
        if (!form.reportValidity()) return;
        const button = form.querySelector('button[type="submit"]');
        button.disabled = true;
        try {
            await request('/rooms', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({
                room_number: document.getElementById('new-room-number').value.trim(),
                floor: Number(document.getElementById('new-room-floor').value),
                capacity: Number(document.getElementById('new-room-capacity').value),
                price: Number(document.getElementById('new-room-price').value),
                status: document.getElementById('new-room-status').value
            }) });
            form.reset();
            setMessage(document.getElementById('create-room-message'), 'Бөлме қосылды.', 'success');
            await load();
        } catch (error) { setMessage(document.getElementById('create-room-message'), error.message, 'error'); }
        finally { button.disabled = false; }
    });
    document.getElementById('room-edit-form').addEventListener('submit', async event => {
        event.preventDefault();
        if (!roomToEdit) return;
        const button = event.currentTarget.querySelector('button[type="submit"]'); button.disabled = true;
        try {
            await request('/rooms/' + encodeURIComponent(roomToEdit.id), { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({
                room_number: document.getElementById('edit-room-number').value.trim(),
                floor: Number(document.getElementById('edit-room-floor').value),
                capacity: Number(document.getElementById('edit-room-capacity').value),
                price: Number(document.getElementById('edit-room-price').value),
                status: document.getElementById('edit-room-status').value || null
            }) });
            closeModals(); await load();
        } catch (error) { setMessage(document.getElementById('edit-room-message'), error.message, 'error'); }
        finally { button.disabled = false; }
    });
    document.getElementById('confirm-room-delete').addEventListener('click', async event => {
        if (!roomToDelete) return;
        const button = event.currentTarget; button.disabled = true;
        try {
            await request('/rooms/' + encodeURIComponent(roomToDelete.id), { method: 'DELETE' });
            closeModals(); await load();
        } catch (error) { setMessage(document.getElementById('delete-room-message'), error.message, 'error'); }
        finally { button.disabled = false; }
    });
    load().catch(error => setMessage(document.getElementById('room-list-message'), error.message, 'error'));
})();
