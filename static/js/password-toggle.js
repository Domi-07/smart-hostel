document.querySelectorAll('[data-password-toggle]').forEach(button => {
    button.addEventListener('click', () => {
        const input = document.getElementById(button.dataset.passwordToggle);
        if (!input) return;
        const visible = input.type === 'password';
        input.type = visible ? 'text' : 'password';
        button.setAttribute('aria-pressed', String(visible));
        button.dataset.i18n = visible ? 'Жасыру' : 'Көрсету';
        button.textContent = window.smartHostelTranslate ? window.smartHostelTranslate(button.dataset.i18n) : button.dataset.i18n;
    });
});
