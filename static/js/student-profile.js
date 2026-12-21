(() => {
    const t = key => window.smartHostelTranslate ? window.smartHostelTranslate(key) : key;
    const form = document.getElementById('student-profile-form');
    const message = document.getElementById('profile-message');
    const saveButton = document.getElementById('profile-save');
    const locale = () => window.smartHostelLocale ? window.smartHostelLocale() : 'kk-KZ';
    const money = value => window.formatPriceKzt(value);
    const date = value => {
        if (!value) return '—';
        const parsed = new Date(value + 'T00:00:00Z');
        return Number.isNaN(parsed.getTime()) ? '—' : new Intl.DateTimeFormat(locale(), { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' }).format(parsed);
    };
    const statuses = {
        covered: 'Жеңілдікпен толық өтелді',
        pending: 'Күтуде', approved: 'Қабылданды', rejected: 'Қабылданбады', used: 'Орналастырылды',
        active: 'Белсенді', cancelled: 'Бас тартылған', paid: 'Төленді', failed: 'Қабылданбады',
        available: 'Бос', occupied: 'Толған', maintenance: 'Жөндеуде'
    };
    const put = (id, value) => { document.getElementById(id).textContent = value ?? '—'; };

    async function loadProfile() {
        const response = await fetch('/student-profile-data', { credentials: 'same-origin' });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(window.smartHostelError(data.detail) || t('Профиль деректерін жүктеу мүмкін болмады.'));
        const student = data.student || {};
        const room = data.room;
        const booking = data.booking;
        const submitted = data.submitted_application || {};
        put('profile-name', student.full_name || '—');
        put('profile-email', student.email || '—');
        put('email', student.email || '—');
        put('profile-iin', submitted.iin_last4 ? '••••••••' + submitted.iin_last4 : 'Өтінімде көрсетілмеген');
        put('profile-university', submitted.university || 'Өтінімде көрсетілмеген');
        put('profile-program', submitted.program || 'Өтінімде көрсетілмеген');
        put('profile-study-year', submitted.study_year ? submitted.study_year + '-курс' : 'Өтінімде көрсетілмеген');
        put('profile-origin-city', submitted.origin_city || 'Өтінімде көрсетілмеген');
        document.getElementById('edit-full-name').value = student.full_name || '';
        document.getElementById('edit-phone').value = student.phone || '';
        put('application-status', t(statuses[data.application_status] || data.application_status || 'Өтініш әлі берілмеген'));
        put('room-number', room ? room.room_number : t('Бөлме бекітілмеген'));
        put('floor', room?.floor == null ? '—' : room.floor);
        put('capacity', room?.capacity == null ? '—' : room.capacity);
        put('room-status', room ? t(statuses[room.room_status] || room.room_status || '—') : '—');
        put('room-price', room?.price == null ? '—' : money(room.price));
        put('check-in-date', date(booking?.check_in));
        put('check-out-date', date(booking?.check_out));
        put('booking-status', t(statuses[booking?.booking_status] || (booking ? booking.booking_status : 'Бөлме бекітілмеген')));
        put('payment-status', t(statuses[data.payment_status] || data.payment_status || 'Төлем жоқ'));
        const receipt = document.getElementById('profile-receipt');
        receipt.hidden = data.payment_status !== 'paid' || !data.payment_id;
        if (!receipt.hidden) receipt.href = '/receipts/' + encodeURIComponent(data.payment_id);
    }

    form.addEventListener('submit', async event => {
        event.preventDefault();
        if (!form.reportValidity()) return;
        message.className = 'form-message';
        message.textContent = '';
        saveButton.disabled = true;
        try {
            const response = await fetch('/student-profile-data', {
                method: 'PUT',
                credentials: 'same-origin',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    full_name: document.getElementById('edit-full-name').value.trim(),
                    phone: document.getElementById('edit-phone').value.trim()
                })
            });
            const result = await response.json().catch(() => ({}));
            if (!response.ok) throw new Error(window.smartHostelError(result.detail) || t('Профильді сақтау мүмкін болмады.'));
            message.classList.add('success');
            message.textContent = t('Профиль деректері жаңартылды.');
            await loadProfile();
        } catch (error) {
            message.classList.add('error');
            message.textContent = t(error.message || 'Сервермен байланыс орнамады. Қайталап көріңіз.');
        } finally {
            saveButton.disabled = false;
        }
    });

    const passwordForm = document.getElementById('student-password-form');
    const passwordMessage = document.getElementById('password-message');
    const passwordSave = document.getElementById('password-save');
    passwordForm.addEventListener('submit', async event => {
        event.preventDefault();
        const currentPassword = document.getElementById('current-password').value;
        const newPassword = document.getElementById('new-password').value;
        const confirmPassword = document.getElementById('confirm-password').value;
        passwordMessage.className = 'form-message';
        passwordMessage.textContent = '';
        if (!passwordForm.reportValidity()) return;
        if (new TextEncoder().encode(newPassword).length > 72) {
            passwordMessage.classList.add('error');
            passwordMessage.textContent = 'Жаңа құпиясөз 72 байттан аспауы керек.';
            return;
        }
        if (newPassword !== confirmPassword) {
            passwordMessage.classList.add('error');
            passwordMessage.textContent = 'Жаңа құпиясөздер бірдей емес.';
            return;
        }
        passwordSave.disabled = true;
        try {
            const response = await fetch('/student-profile-password', {
                method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ current_password: currentPassword, new_password: newPassword })
            });
            const result = await response.json().catch(() => ({}));
            if (!response.ok) throw new Error(window.smartHostelError(result.detail) || 'Құпиясөзді жаңарту мүмкін болмады.');
            passwordForm.reset();
            passwordMessage.classList.add('success');
            passwordMessage.textContent = 'Құпиясөз жаңартылды.';
        } catch (error) {
            passwordMessage.classList.add('error');
            passwordMessage.textContent = error.message || 'Сервермен байланыс орнамады.';
        } finally { passwordSave.disabled = false; }
    });

    loadProfile().catch(error => {
        put('profile-name', t(error.message || 'Профильді жүктеу мүмкін болмады.'));
        message.classList.add('error');
        message.textContent = t(error.message || 'Профиль деректерін жүктеу мүмкін болмады.');
        form.querySelectorAll('input, button').forEach(control => { control.disabled = true; });
    });
})();
