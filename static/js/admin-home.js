(() => {
    const t = key => window.smartHostelTranslate ? window.smartHostelTranslate(key) : key;
    const money = value => window.formatPriceKzt(value);
    const api = async (url, options = {}) => {
        const response = await fetch(url, { credentials: 'same-origin', ...options });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(window.smartHostelError(data.detail) || 'Сұрауды орындау мүмкін болмады.');
        return data;
    };
    const initials = name => (name || '').trim().split(/\s+/).slice(0, 2).map(part => part[0] || '').join('').toLocaleUpperCase(window.smartHostelLocale ? window.smartHostelLocale() : 'kk-KZ');
    let roomToEdit = null;

    function makeAvatar(name, index) {
        const avatar = document.createElement('span');
        avatar.className = 'user-avatar';
        avatar.textContent = initials(name);
        avatar.classList.add(index % 2 ? 'avatar-tint-amber' : 'avatar-tint-indigo');
        return avatar;
    }
    function showModal(id) { document.getElementById(id).hidden = false; }
    function closeModal(element) { element.closest('.modal-overlay').hidden = true; }
    document.querySelectorAll('[data-close-modal]').forEach(button => button.addEventListener('click', () => closeModal(button)));
    document.querySelectorAll('.modal-overlay').forEach(overlay => overlay.addEventListener('click', event => {
        if (event.target === overlay) overlay.hidden = true;
    }));

    function renderRooms(rooms, students) {
        const map = document.getElementById('admin-room-map');
        map.replaceChildren();
        const occupancy = new Map();
        students.forEach(student => { if (student.room_id != null) occupancy.set(Number(student.room_id), (occupancy.get(Number(student.room_id)) || 0) + 1); });
        const floors = [...new Set(rooms.map(room => Number(room.floor)))].sort((a, b) => b - a);
        floors.forEach(floor => {
            const row = document.createElement('div');
            row.className = 'room-floor-row';
            const label = document.createElement('strong');
            label.className = 'room-floor-label';
            label.textContent = t('Қабат') + ' ' + floor;
            const tiles = document.createElement('div');
            tiles.className = 'room-floor-tiles';
            rooms.filter(room => Number(room.floor) === floor).sort((a, b) => String(a.room_number).localeCompare(String(b.room_number), undefined, { numeric: true })).forEach(room => {
                const count = occupancy.get(Number(room.id)) || 0;
                const capacity = Number(room.capacity) || 0;
                const tile = document.createElement('button');
                tile.type = 'button';
                tile.className = 'room-tile ' + (count >= capacity ? 'full' : capacity > 0 && count / capacity >= .75 ? 'partial' : 'open');
                if (room.status === 'maintenance') tile.classList.add('maintenance');
                tile.setAttribute('aria-label', t('Бөлме') + ' ' + room.room_number + ', ' + count + ' / ' + capacity);
                const number = document.createElement('strong');
                number.textContent = room.room_number;
                const countLabel = document.createElement('small');
                countLabel.textContent = count + ' / ' + capacity;
                tile.append(number, countLabel);
                tile.addEventListener('click', () => openRoomEditor(room));
                tiles.append(tile);
            });
            row.append(label, tiles);
            map.append(row);
        });
        if (!floors.length) {
            const p = document.createElement('p');
            p.className = 'empty-state';
            p.textContent = t('Дерек табылмады');
            map.append(p);
        }
    }
    function openRoomEditor(room) {
        roomToEdit = room;
        document.getElementById('edit-room-number').value = room.room_number;
        document.getElementById('edit-room-floor').value = room.floor;
        document.getElementById('edit-room-capacity').value = room.capacity;
        document.getElementById('edit-room-price').value = room.price;
        document.getElementById('edit-room-status').value = room.status;
        document.getElementById('room-edit-message').textContent = '';
        showModal('room-modal');
    }
    function renderPending(applications) {
        const pending = applications.filter(item => ['pending', 'new', 'review'].includes(item.status));
        document.getElementById('pending-total').textContent = pending.length;
        const oldest = pending.length ? Math.max(0, Math.floor((Date.now() - new Date(pending[0].created_at).getTime()) / 86400000)) : 0;
        document.getElementById('oldest-days').textContent = oldest;
        const avatars = document.getElementById('pending-avatars');
        avatars.replaceChildren();
        pending.slice(0, 4).forEach((item, index) => avatars.append(makeAvatar(item.full_name, index)));
        const list = document.getElementById('new-applications');
        list.replaceChildren();
        if (!pending.length) {
            const empty = document.createElement('p');
            empty.className = 'empty-state';
            empty.textContent = t('Жаңа өтініштер әзірге жоқ.');
            list.append(empty);
            return;
        }
        pending.slice(0, 5).forEach((item, index) => {
            const row = document.createElement('div');
            row.className = 'new-application-row';
            row.append(makeAvatar(item.full_name, index));
            const copy = document.createElement('div');
            const name = document.createElement('strong');
            name.textContent = item.full_name;
            const meta = document.createElement('div');
            meta.className = 'new-application-meta';
            meta.textContent = new Date(item.created_at).toLocaleDateString(window.smartHostelLocale ? window.smartHostelLocale() : 'kk-KZ') + ' · ' + (item.email || '');
            copy.append(name, meta);
            const actions = document.createElement('div');
            actions.className = 'row-actions';
            const review = document.createElement('a'); review.className = 'button secondary small'; review.href = '/admin/applications'; review.textContent = t('Қарау'); actions.append(review);
            row.append(copy, actions);
            list.append(row);
        });
    }
    function monthBuckets() {
        const formatter = new Intl.DateTimeFormat(window.smartHostelLocale ? window.smartHostelLocale() : 'kk-KZ', { month: 'short' });
        const now = new Date();
        return Array.from({ length: 6 }, (_, index) => {
            const date = new Date(now.getFullYear(), now.getMonth() - 5 + index, 1);
            return { key: `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}`, label: formatter.format(date) };
        });
    }
    function renderTrendChart(containerId, rows, dateField, valueField = null) {
        const container = document.getElementById(containerId);
        const buckets = monthBuckets();
        const totals = new Map(buckets.map(bucket => [bucket.key, 0]));
        rows.forEach(row => {
            if (!row[dateField]) return;
            const date = new Date(row[dateField]);
            if (Number.isNaN(date.getTime())) return;
            const key = `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}`;
            if (totals.has(key)) totals.set(key, totals.get(key) + (valueField ? Number(row[valueField] || 0) : 1));
        });
        const values = buckets.map(bucket => totals.get(bucket.key));
        const maximum = Math.max(...values, 0);
        container.replaceChildren();
        if (!rows.length || values.every(value => value === 0)) {
            const empty = document.createElement('span');
            empty.className = 'trend-empty';
            empty.textContent = t('Соңғы 6 айда дерек жоқ');
            container.append(empty);
            return;
        }
        buckets.forEach((bucket, index) => {
            const amount = values[index];
            const column = document.createElement('div');
            column.className = 'trend-bar-column';
            const value = document.createElement('small');
            value.className = 'trend-value';
            value.textContent = valueField ? new Intl.NumberFormat(window.smartHostelLocale ? window.smartHostelLocale() : 'kk-KZ', { notation: 'compact', maximumFractionDigits: 1 }).format(amount) + ' ₸' : String(amount);
            const track = document.createElement('span');
            track.className = 'trend-bar-track';
            const bar = document.createElement('span');
            bar.className = 'trend-bar';
            bar.style.height = maximum ? `${Math.max(4, amount / maximum * 100)}%` : '3px';
            bar.title = `${bucket.label}: ${value.textContent}`;
            track.append(bar);
            const label = document.createElement('small');
            label.className = 'trend-bar-label';
            label.textContent = bucket.label;
            column.setAttribute('aria-label', `${bucket.label}: ${value.textContent}`);
            column.append(value, track, label);
            container.append(column);
        });
    }
    document.getElementById('room-edit-form').addEventListener('submit', async event => {
        event.preventDefault();
        if (!roomToEdit) return;
        const button = event.currentTarget.querySelector('button[type="submit"]');
        button.disabled = true;
        try {
            await api('/rooms/' + encodeURIComponent(roomToEdit.id), {
                method: 'PUT', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    room_number: document.getElementById('edit-room-number').value,
                    floor: Number(document.getElementById('edit-room-floor').value),
                    capacity: Number(document.getElementById('edit-room-capacity').value),
                    price: Number(document.getElementById('edit-room-price').value),
                    status: document.getElementById('edit-room-status').value
                })
            });
            document.getElementById('room-modal').hidden = true;
            await load();
        } catch (error) { document.getElementById('room-edit-message').textContent = t(error.message); }
        finally { button.disabled = false; }
    });

    async function load() {
        const [data, appData, user] = await Promise.all([
            api('/admin-dashboard'), api('/admin/applications/data'), api('/me?area=admin')
        ]);
        document.getElementById('admin-name').textContent = user.full_name;
        document.getElementById('admin-date').textContent = window.formatPortalLongDate(new Date());
        const rooms = data.rooms || [];
        const students = data.students || [];
        const payments = data.payments || [];
        const realPaidPayments = payments.filter(row => row.status === 'paid' && row.is_test !== true && row.provider !== 'sandbox');
        const applications = appData.applications || [];
        document.getElementById('stats-students').textContent = students.length;
        document.getElementById('stats-rooms').textContent = rooms.length;
        document.getElementById('stats-applications').textContent = applications.length;
        const eligibleRooms = rooms.filter(room => ['available', 'occupied'].includes(room.status));
        const eligibleRoomIds = new Set(eligibleRooms.map(room => Number(room.id)));
        const capacity = eligibleRooms.reduce((sum, room) => sum + Number(room.capacity || 0), 0);
        const occupied = students.filter(student => student.room_id != null && eligibleRoomIds.has(Number(student.room_id))).length;
        document.getElementById('stats-vacancies').textContent = Number(data.operations?.vacant_places ?? Math.max(capacity - occupied, 0));
        document.getElementById('stats-paid').textContent = money(realPaidPayments.reduce((sum, row) => sum + Number(row.amount || 0), 0));
        const free = Math.max(capacity - occupied, 0);
        const percent = capacity ? Math.round(occupied / capacity * 100) : 0;
        document.getElementById('occupied-total').textContent = occupied;
        document.getElementById('free-total').textContent = free;
        document.getElementById('capacity-total').textContent = capacity;
        document.getElementById('occupancy-percent').textContent = percent + '%';
        document.getElementById('occupancy-ring').style.strokeDashoffset = String(283 - 283 * percent / 100);
        renderRooms(rooms, students);
        renderTrendChart('chart-applications', applications, 'created_at');
        renderTrendChart('chart-students', students, 'created_at');
        renderTrendChart('chart-payments', realPaidPayments.map(row => ({ ...row, chart_date: row.paid_at || row.payment_date })), 'chart_date', 'amount');
        renderPending(applications);
    }
    load().catch(error => {
        const list = document.getElementById('new-applications');
        list.textContent = t(error.message || 'Деректер жүктелмеді.');
    });
})();
