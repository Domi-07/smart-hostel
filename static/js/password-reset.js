(() => {
    const $ = id => document.getElementById(id);
    const form = $('password-reset-form');
    const message = $('reset-message');
    const send = $('send-reset-code');
    const verification = $('reset-verification');
    let verifiedEmail = '';
    $('reset-code').addEventListener('input', event => { event.target.value = event.target.value.replace(/\D/g, '').slice(0, 6); });
    send.addEventListener('click', async () => {
        const email = $('reset-email');
        if (!email.reportValidity()) return;
        send.disabled = true;
        message.className = 'form-message';
        message.textContent = 'Сұрау жіберіліп жатыр…';
        try {
            const response = await fetch('/password-reset/send-code', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ email: email.value.trim() })
            });
            const data = await response.json().catch(() => ({}));
            if (!response.ok) throw new Error(window.smartHostelError(data.detail) || 'Код сұрауын жіберу мүмкін болмады.');
            verifiedEmail = email.value.trim().toLowerCase();
            verification.hidden = false;
            message.textContent = 'Егер аккаунт осы email-ге тіркелген болса, код келеді. Спам бумасын да тексеріңіз.';
        } catch (error) {
            message.classList.add('error');
            message.textContent = error.message || 'Сервермен байланыс орнамады.';
        } finally { send.disabled = false; }
    });
    form.addEventListener('submit', async event => {
        event.preventDefault();
        if (!verifiedEmail) { message.classList.add('error'); message.textContent = 'Алдымен email растау кодын сұраңыз.'; return; }
        const newPassword = $('reset-new-password').value;
        if (!verification.reportValidity()) return;
        if (new TextEncoder().encode(newPassword).length > 72) {
            message.className = 'form-message error';
            message.textContent = 'Құпиясөз 72 байттан аспауы керек.';
            return;
        }
        if (newPassword !== $('reset-confirm-password').value) {
            message.className = 'form-message error';
            message.textContent = 'Жаңа құпиясөздер бірдей емес.';
            return;
        }
        const button = $('reset-submit');
        button.disabled = true;
        message.className = 'form-message';
        message.textContent = 'Құпиясөз жаңартылып жатыр…';
        try {
            const response = await fetch('/password-reset/verify', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ email: verifiedEmail, code: $('reset-code').value, new_password: newPassword })
            });
            const data = await response.json().catch(() => ({}));
            if (!response.ok) throw new Error(window.smartHostelError(data.detail) || 'Құпиясөзді жаңарту мүмкін болмады.');
            message.className = 'form-message success';
            message.textContent = 'Құпиясөз жаңартылды. Енді жаңа құпиясөзбен кіріңіз.';
            verification.hidden = true;
            send.hidden = true;
            const link = document.createElement('a');
            link.className = 'button secondary full-width';
            link.href = '/login';
            link.textContent = 'Кіру бетіне өту';
            form.append(link);
        } catch (error) {
            message.className = 'form-message error';
            message.textContent = error.message || 'Сервермен байланыс орнамады.';
        } finally { button.disabled = false; }
    });
})();
