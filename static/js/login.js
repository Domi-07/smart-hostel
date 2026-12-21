const form = document.getElementById('login-form');
const message = document.getElementById('message');
const t = key => window.smartHostelTranslate ? window.smartHostelTranslate(key) : key;
const emailInput = document.getElementById('email');
const rememberEmail = document.getElementById('remember-email');
try {
    const rememberedEmail = localStorage.getItem('qonys-login-email');
    if (rememberedEmail) { emailInput.value = rememberedEmail; rememberEmail.checked = true; }
} catch {}
rememberEmail.addEventListener('change', () => {
    if (!rememberEmail.checked) { try { localStorage.removeItem('qonys-login-email'); } catch {} }
});
form.addEventListener('submit', async event => {
    event.preventDefault();
    message.textContent = t('Кіру тексеріліп жатыр...');
    const button = form.querySelector('button[type="submit"]');
    button.disabled = true;
    try {
        const response = await fetch('/login', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ email: document.getElementById('email').value, password: document.getElementById('password').value })
        });
        const data = await response.json();
        if (!response.ok) { message.textContent = t(window.smartHostelError(data.detail) || 'Кіру мүмкін болмады. Деректеріңізді тексеріңіз.'); return; }
        try {
            if (rememberEmail.checked) localStorage.setItem('qonys-login-email', emailInput.value.trim());
            else localStorage.removeItem('qonys-login-email');
        } catch {}
        const requestedNext = new URLSearchParams(window.location.search).get('next');
        const next = requestedNext && requestedNext.startsWith('/') && !requestedNext.startsWith('//')
            ? new URL(requestedNext, window.location.origin) : null;
        const allowed = next && next.origin === window.location.origin &&
            ['/student', '/student-profile', '/my-applications', '/student/payments', '/student/notifications', '/student/support', '/apply', '/payment'].includes(next.pathname);
        const destination = allowed ? next : new URL('/student', window.location.origin);
        destination.searchParams.delete('user_id');
        window.location.assign(destination.pathname + destination.search);
    } catch {
        message.textContent = t('Сервермен байланыс орнамады');
    } finally { button.disabled = false; }
});
