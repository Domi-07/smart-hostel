const form = document.getElementById('register-form');
const message = document.getElementById('message');
const sendButton = document.getElementById('send-code');
const t = key => window.smartHostelTranslate ? window.smartHostelTranslate(key) : key;
let emailForCode = '';
sendButton.addEventListener('click', async () => {
    const password = document.getElementById('password').value;
    const confirm = document.getElementById('password-confirm');
    confirm.setCustomValidity(confirm.value === password ? '' : 'Құпиясөздер бірдей емес.');
    const registrationFields = document.getElementById('registration-fields');
    for (const field of registrationFields.querySelectorAll('input')) {
        if (!field.checkValidity()) { field.reportValidity(); return; }
    }
    if (new TextEncoder().encode(password).length > 72) { message.textContent = t('Құпиясөз 72 байттан аспауы керек'); return; }
    sendButton.disabled = true;
    message.textContent = t('Код жіберіліп жатыр...');
    try {
        const response = await fetch('/register/send-code', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                full_name: document.getElementById('full-name').value,
                email: document.getElementById('email').value,
                phone: document.getElementById('phone').value,
                password
            })
        });
        const data = await response.json();
        if (!response.ok) { message.textContent = t(window.smartHostelError(data.detail) || 'Код жіберілмеді. Деректеріңізді тексеріңіз.'); return; }
        emailForCode = document.getElementById('email').value.trim().toLowerCase();
        document.getElementById('registration-fields').hidden = true;
        document.getElementById('verification-fields').hidden = false;
        message.textContent = t('Растау коды email-ге жіберілді');
    } catch { message.textContent = t('Сервермен байланыс орнамады'); }
    finally { sendButton.disabled = false; }
});
document.getElementById('password-confirm').addEventListener('input', event => {
    event.target.setCustomValidity(event.target.value === document.getElementById('password').value ? '' : 'Құпиясөздер бірдей емес.');
});
document.getElementById('password').addEventListener('input', () => {
    const confirm = document.getElementById('password-confirm');
    confirm.setCustomValidity(confirm.value && confirm.value !== document.getElementById('password').value ? 'Құпиясөздер бірдей емес.' : '');
});
form.addEventListener('submit', async event => {
    event.preventDefault();
    const code = document.getElementById('code').value.trim();
    try {
        const response = await fetch('/register/verify', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ email: emailForCode, code })
        });
        const data = await response.json();
        if (!response.ok) { message.textContent = t(window.smartHostelError(data.detail) || 'Растау коды қате немесе мерзімі өткен.'); return; }
        window.location.assign('/student');
    } catch { message.textContent = t('Сервермен байланыс орнамады'); }
});
