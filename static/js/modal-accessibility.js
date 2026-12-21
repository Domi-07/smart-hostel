(() => {
    let activeModal = null;
    let returnFocus = null;
    const focusable = modal => [...modal.querySelectorAll('a[href], button, input, select, textarea, [tabindex]')]
        .filter(element => !element.disabled && element.tabIndex >= 0 && element.getClientRects().length);
    const sync = () => {
        const modal = [...document.querySelectorAll('.modal-overlay')].find(element => !element.hidden);
        if (modal === activeModal) return;
        if (activeModal) {
            document.body.classList.remove('modal-open');
            if (returnFocus?.isConnected) returnFocus.focus();
        }
        activeModal = modal || null;
        if (!modal) return;
        returnFocus = document.activeElement;
        document.body.classList.add('modal-open');
        const dialog = modal.querySelector('[role="dialog"]') || modal;
        dialog.tabIndex = -1;
        (focusable(modal)[0] || dialog).focus();
    };
    new MutationObserver(sync).observe(document.body, {attributes: true, subtree: true, attributeFilter: ['hidden']});
    document.addEventListener('keydown', event => {
        if (!activeModal) return;
        if (event.key === 'Escape') {
            activeModal.hidden = true;
            event.preventDefault();
        } else if (event.key === 'Tab') {
            const items = focusable(activeModal);
            const first = items[0], last = items[items.length - 1];
            if (!first) { event.preventDefault(); return; }
            if (event.shiftKey && (document.activeElement === first || !activeModal.contains(document.activeElement))) {
                last.focus(); event.preventDefault();
            } else if (!event.shiftKey && (document.activeElement === last || !activeModal.contains(document.activeElement))) {
                first.focus(); event.preventDefault();
            }
        }
    });
    sync();
})();
