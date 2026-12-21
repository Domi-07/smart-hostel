(() => {
    const form = document.getElementById('hostel-application-form');
    if (!form) return;
    const isReapplication = new URLSearchParams(window.location.search).get('reapply') === '1';
    const categoryDocument = document.getElementById('category-document');
    const categoryInput = document.getElementById('category-document-input');
    const categoryTitle = document.getElementById('category-document-title');
    const categoryHelp = document.getElementById('category-document-help');
    const guardianSubmission = document.getElementById('guardian-submission');
    const powerOfAttorneyDocument = document.getElementById('power-of-attorney-document');
    const powerOfAttorneyInput = document.getElementById('power-of-attorney-input');
    const message = document.getElementById('application-message');
    const submit = document.getElementById('application-submit');
    const nextStep = document.getElementById('application-step-next');
    const backStep = document.getElementById('application-step-back');
    const review = document.getElementById('application-review');
    const existingState = document.getElementById('application-existing-state');
    const backLink = document.getElementById('application-back-link');
    let profile = null;
    let activeStep = 1;
    const categoryDocumentMap = {
        orphan: ['doc_orphan', 'Жетімдік немесе қамқоршылықты растайтын құжат', 'Ата-анасының қайтыс болуы туралы куәлік немесе қамқоршылық құжаты'],
        disability: ['doc_disability', 'Мүгедектігі туралы анықтама', 'Студенттің мүгедектігін растайтын анықтама'],
        family_disability: ['doc_disability', 'Отбасы мәртебесін растайтын құжат', 'Мүгедектігі бар бала туралы анықтама және туыстықты растайтын құжат'],
        other_city: ['doc_residence', 'Тұрақты мекенжайды растайтын құжат', 'Басқа елді мекеннен келгенін растайтын құжат'],
        statutory: ['doc_status', 'Әлеуметтік мәртебені растайтын құжат', 'Таңдалған әлеуметтік санатқа қатысты құжат']
    };
    const selectedCategory = () => form.querySelector('input[name="category"]:checked')?.value || '';
    const categoryLabel = () => form.querySelector('input[name="category"]:checked')?.closest('.priority-option')?.querySelector('strong')?.textContent || '—';
    const setStep = step => {
        const previousStep = activeStep;
        activeStep = Math.max(1, Math.min(3, step));
        form.querySelectorAll('[data-application-step]').forEach(section => {
            section.hidden = Number(section.dataset.applicationStep) !== activeStep;
        });
        form.querySelectorAll('[data-application-marker]').forEach(marker => {
            const markerStep = Number(marker.dataset.applicationMarker);
            marker.classList.toggle('active', markerStep === activeStep);
            marker.classList.toggle('complete', markerStep < activeStep);
            if (markerStep === activeStep) marker.setAttribute('aria-current', 'step');
            else marker.removeAttribute('aria-current');
        });
        backStep.hidden = activeStep === 1;
        nextStep.hidden = activeStep === 3;
        submit.hidden = activeStep !== 3;
        if (activeStep === 3) renderReview();
        const heading = form.querySelector(`[data-application-step="${activeStep}"] h2`);
        if (heading && activeStep !== previousStep) heading.scrollIntoView({ behavior: 'smooth', block: 'start' });
    };
    const validateStep = step => {
        const section = form.querySelector(`[data-application-step="${step}"]`);
        const fields = [...section.querySelectorAll('input, select, textarea')].filter(field => !field.disabled);
        for (const field of fields) {
            if (!field.checkValidity()) {
                field.reportValidity();
                return false;
            }
        }
        if (step === 2 && [...section.querySelectorAll('input[type="file"]')]
            .filter(field => !field.disabled && field.files?.length)
            .some(field => field.files[0].size > 5 * 1024 * 1024)) {
            message.textContent = 'Әр файлдың көлемі 5 МБ-тан аспауы керек.';
            message.classList.add('error');
            return false;
        }
        return true;
    };
    function renderReview() {
        const data = new FormData(form);
        const maskedIin = String(data.get('iin') || '').replace(/\d(?=\d{4})/g, '•');
        const rows = [
            ['Аты-жөні', data.get('full_name') || '—'], ['Email', data.get('email') || '—'],
            ['Телефон', data.get('phone') || '—'], ['ЖСН', maskedIin || '—'],
            ['Оқу орны', data.get('university') || '—'], ['Бағдарлама', data.get('program') || '—'],
            ['Курс', data.get('study_year') ? `${data.get('study_year')}-курс` : '—'],
            ['Тұрақты қала', data.get('origin_city') || '—'], ['Өтініш санаты', categoryLabel()],
            ['Жеке куәлік', data.get('doc_identity')?.name || 'Файл тіркелмеген'],
            ['Мүлік туралы анықтама', data.get('doc_property')?.name || 'Файл тіркелмеген'],
            ['Ата-ана/өкіл', guardianSubmission.value === 'remote' ? 'Басқа елді мекенде' : guardianSubmission.value === 'present' ? 'Бірге келеді' : '—']
        ];
        if (categoryInput.files?.[0]) rows.push(['Санатты растайтын құжат', categoryInput.files[0].name]);
        if (powerOfAttorneyInput.files?.[0]) rows.push(['Сенімхат', powerOfAttorneyInput.files[0].name]);
        review.replaceChildren();
        rows.forEach(([label, value]) => {
            const item = document.createElement('div');
            const caption = document.createElement('small');
            const content = document.createElement('strong');
            caption.textContent = label;
            content.textContent = value;
            item.append(caption, content);
            review.append(item);
        });
    }
    const fileLabel = input => {
        const label = input.closest('.document-upload')?.querySelector('em');
        if (label) label.textContent = input.files?.[0]?.name || 'Файл таңдау';
    };
    const updateCategoryDocument = () => {
        const config = categoryDocumentMap[selectedCategory()];
        categoryDocument.hidden = !config;
        categoryInput.disabled = !config;
        categoryInput.required = Boolean(config);
        categoryInput.name = config?.[0] || 'doc_status';
        categoryTitle.textContent = config?.[1] || 'Санатты растайтын құжат';
        categoryHelp.textContent = config?.[2] || 'Таңдалған санатқа қажет';
        categoryInput.value = '';
        fileLabel(categoryInput);
    };
    const updatePowerOfAttorney = () => {
        const remote = guardianSubmission.value === 'remote';
        powerOfAttorneyDocument.hidden = !remote;
        powerOfAttorneyInput.disabled = !remote;
        powerOfAttorneyInput.required = remote;
        if (!remote) powerOfAttorneyInput.value = '';
        fileLabel(powerOfAttorneyInput);
    };
    form.querySelectorAll('input[name="category"]').forEach(input => input.addEventListener('change', updateCategoryDocument));
    guardianSubmission.addEventListener('change', updatePowerOfAttorney);
    form.querySelectorAll('input[type="file"]').forEach(input => input.addEventListener('change', () => fileLabel(input)));
    nextStep.addEventListener('click', () => {
        message.className = 'application-message';
        message.textContent = '';
        if (validateStep(activeStep)) setStep(activeStep + 1);
    });
    backStep.addEventListener('click', () => setStep(activeStep - 1));
    form.elements.iin.addEventListener('input', event => { event.target.value = event.target.value.replace(/\D/g, '').slice(0, 12); });

    const loadProfile = async () => {
        try {
            const response = await fetch('/hostel-application-profile', { credentials: 'same-origin' });
            const data = await response.json();
            if (!response.ok) throw new Error(window.smartHostelError(data.detail) || 'Профиль деректерін жүктеу мүмкін болмады.');
            profile = data;
            const canResubmitAfterStay = data.application_status === 'approved'
                && data.core_application_status === 'used'
                && data.room_id == null
                && !data.has_active_booking;
            if (data.application_status && data.application_status !== 'rejected' && !canResubmitAfterStay) {
                form.hidden = true;
                existingState.hidden = false;
                document.getElementById('application-existing-title').textContent = data.application_status === 'approved' ? 'Өтініш мақұлданды' : 'Өтініш қаралуда';
                document.getElementById('application-existing-message').textContent = data.application_status === 'approved'
                    ? 'Бөлмені таңдау үшін жеке кабинетке өтіңіз.'
                    : 'Өтініш мәртебесін жеке кабинеттен бақылай аласыз.';
                backLink.href = '/student';
                return;
            }
            if (isReapplication) {
                document.querySelector('.application-intro-copy h1').textContent = 'Өтінішті түзетіп, қайта жіберіңіз';
                document.querySelector('.application-intro-copy > p').textContent = 'Алдыңғы өтініш қабылданбады. Мәліметтер мен құжаттарды тексеріп, жаңартылған өтінішті қайта жіберіңіз.';
            }
            form.elements.full_name.value = data.full_name || '';
            form.elements.email.value = data.email || '';
            form.elements.phone.value = data.phone || '';
            backLink.href = '/student';
            submit.disabled = false;
        } catch (error) {
            message.textContent = error.message || 'Алдымен жүйеге кіріңіз.';
            message.classList.add('error');
            backLink.href = '/login?next=/apply';
        }
    };

    form.addEventListener('submit', async event => {
        event.preventDefault();
        message.className = 'application-message';
        message.textContent = '';
        if (!profile) {
            message.textContent = 'Аккаунт деректері жүктелгенше күте тұрыңыз.';
            return;
        }
        if (!validateStep(3)) return;
        const invalidField = [...form.querySelectorAll('input, select, textarea')].find(field => !field.disabled && !field.checkValidity());
        if (invalidField) {
            const section = invalidField.closest('[data-application-step]');
            if (section) setStep(Number(section.dataset.applicationStep));
            invalidField.reportValidity();
            return;
        }
        const files = [...form.querySelectorAll('input[type="file"]')].filter(input => !input.disabled && input.files?.length);
        if (files.some(input => input.files[0].size > 5 * 1024 * 1024)) {
            message.textContent = 'Әр файлдың көлемі 5 МБ-тан аспауы керек.';
            message.classList.add('error');
            return;
        }
        submit.disabled = true;
        submit.innerHTML = 'Жіберіліп жатыр…';
        message.textContent = 'Құжаттар қауіпсіз түрде жіберіліп жатыр.';
        let submittedSuccessfully = false;
        try {
            const formData = new FormData(form);
            formData.set('consent', form.elements.consent.checked ? 'true' : 'false');
            const response = await fetch('/hostel-applications', { method: 'POST', body: formData, credentials: 'same-origin' });
            const result = await response.json();
            if (!response.ok) throw new Error(window.smartHostelError(result.detail) || 'Өтінішті жіберу мүмкін болмады. Мәліметтерді тексеріңіз.');
            submittedSuccessfully = true;
            form.querySelectorAll('input, select, textarea, button').forEach(control => { control.disabled = true; });
            form.reset();
            updateCategoryDocument();
            updatePowerOfAttorney();
            form.querySelectorAll('input[type="file"]').forEach(fileLabel);
            message.className = 'application-message success';
            message.textContent = `${isReapplication ? 'Қайта жіберілген өтініш' : 'Өтініш'} өңдеуге жіберілді. Өтініш нөмірі: ${result.application_id}. ${result.priority ? 'Басымдық санаты ретінде қаралады.' : 'Жалпы кезекке жіберілді.'}`;
            submit.textContent = 'Жеке кабинетке өту…';
            window.setTimeout(() => window.location.assign('/student'), 800);
        } catch (error) {
            message.textContent = error.message || 'Сервермен байланыс орнамады. Қайталап көріңіз.';
            message.classList.add('error');
        } finally {
            submit.disabled = submittedSuccessfully;
            if (!submittedSuccessfully) submit.innerHTML = 'Өтінішті жіберу <span aria-hidden="true">→</span>';
        }
    });
    updateCategoryDocument();
    updatePowerOfAttorney();
    setStep(1);
    loadProfile();
})();
