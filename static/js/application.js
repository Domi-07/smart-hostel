(() => {
    const t = key => window.smartHostelTranslate ? window.smartHostelTranslate(key) : key;
    const form = document.getElementById('application-form');
    const status = document.getElementById('application-status');
    const note = document.getElementById('application-note');
    const comment = document.getElementById('admin-comment');
    const message = document.getElementById('application-message');
    const continueLink = document.getElementById('continue-link');
    const labels = { pending: 'Күтуде', approved: 'Қабылданды', rejected: 'Қабылданбады', used: 'Орналастырылды' };
    const request = async (url, options) => {
        const response = await fetch(url, { credentials: 'same-origin', ...options });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(window.smartHostelError(data.detail) || t('Сұрауды орындау мүмкін болмады.'));
        return data;
    };

    async function load() {
        const result = await request('/applications?area=student');
        const application = result.applications?.[0];
        form.hidden = Boolean(application && application.status !== 'rejected');
        status.textContent = application ? t(labels[application.status] || application.status) : t('Өтініш әлі берілмеген');
        status.className = 'status-badge' + (application?.status === 'approved' || application?.status === 'used' ? ' success' : application?.status === 'rejected' ? ' danger' : '');
        note.textContent = application?.student_note || '';
        comment.textContent = application?.admin_comment ? t('Әкімші пікірі') + ': ' + application.admin_comment : '';
        continueLink.hidden = !application || !['approved', 'used'].includes(application.status);
        continueLink.textContent = t(application?.status === 'used' ? 'Төлем бетіне өту' : 'Бөлме таңдау');
    }

    form.addEventListener('submit', async event => {
        event.preventDefault();
        const button = form.querySelector('button[type="submit"]');
        button.disabled = true;
        message.textContent = '';
        try {
            await request('/applications', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ student_note: document.getElementById('student-note').value.trim() })
            });
            message.classList.add('success');
            message.textContent = t('Өтініш жіберілді');
            await load();
        } catch (error) {
            message.classList.add('error');
            message.textContent = t(error.message);
        } finally {
            button.disabled = false;
        }
    });

    load().catch(error => {
        status.textContent = t(error.message || 'Өтініш мәртебесін жүктеу мүмкін болмады.');
        form.hidden = true;
    });
})();
