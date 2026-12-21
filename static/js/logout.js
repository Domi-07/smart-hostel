(() => {
    document.addEventListener('click', async event => {
        const button = event.target.closest('[data-logout]');
        if (!button) return;
        button.disabled = true;
        const path = window.smartHostelArea === 'admin' ? '/admin/logout' : '/logout';
        try { await fetch(path, { method: 'POST', credentials: 'same-origin' }); }
        catch { /* The cookie may already have expired. */ }
        window.location.assign(window.smartHostelArea === 'admin' ? '/admin/login' : '/login');
    });
})();