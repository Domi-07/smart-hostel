const form = document.getElementById('admin-login-form');
const message = document.getElementById('message');
const t = key => window.smartHostelTranslate ? window.smartHostelTranslate(key) : key;
form.addEventListener('submit', async event => {
    event.preventDefault();
    const button = form.querySelector('button[type="submit"]');
    button.disabled = true;
    message.textContent = t('Кіру тексеріліп жатыр...');
    try {
        const response = await fetch('/admin/login', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ email: document.getElementById('email').value, password: document.getElementById('password').value })
        });
        const data = await response.json();
        if (!response.ok) { message.textContent = t(window.smartHostelError(data.detail) || 'Email немесе құпиясөз қате'); return; }
        const requestedNext = new URLSearchParams(window.location.search).get('next');
        const next = requestedNext && requestedNext.startsWith('/') && !requestedNext.startsWith('//')
            ? new URL(requestedNext, window.location.origin) : null;
        const allowed = next && next.origin === window.location.origin && next.pathname.startsWith('/admin') && next.pathname !== '/admin/login';
        const destination = allowed ? next : new URL('/admin', window.location.origin);
        destination.searchParams.delete('user_id');
        window.location.assign(destination.pathname + destination.search);
    } catch { message.textContent = t('Сервермен байланыс орнамады'); }
    finally { button.disabled = false; }
});