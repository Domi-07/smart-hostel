(() => {
    const nativeFetch = window.fetch.bind(window);
    const path = window.location.pathname.replace(/\/$/, '') || '/';
    const area = document.body.dataset.portal || (path.startsWith('/admin') ? 'admin' : 'student');
    window.smartHostelArea = area;
    let redirected = false;
    window.fetch = async (...args) => {
        const response = await nativeFetch(...args);
        if (response.status === 401 && !redirected) {
            redirected = true;
            const params = new URLSearchParams(window.location.search);
            params.delete('user_id');
            const search = params.toString();
            const next = window.location.pathname + (search ? '?' + search : '');
            const login = area === 'admin' ? '/admin/login' : '/login';
            window.location.replace(login + '?next=' + encodeURIComponent(next));
        }
        return response;
    };
    const icons = {
        overview: '<rect x="3" y="3" width="7" height="7" rx="1"></rect><rect x="14" y="3" width="7" height="7" rx="1"></rect><rect x="14" y="14" width="7" height="7" rx="1"></rect><rect x="3" y="14" width="7" height="7" rx="1"></rect>',
        rooms: '<path d="M3 20V7l9-4 9 4v13"></path><path d="M7 20v-7h10v7M8 8h.01M12 8h.01M16 8h.01"></path>',
        students: '<path d="M16 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"></path><circle cx="10" cy="7" r="4"></circle><path d="M20 21v-2a4 4 0 0 0-3-3.87"></path>',
        bookings: '<path d="M8 3v4m8-4v4M4 9h16M5 5h14a1 1 0 0 1 1 1v14H4V6a1 1 0 0 1 1-1Z"></path><path d="m9 15 2 2 4-4"></path>',
        applications: '<path d="M8 4h11v17H5V7l3-3Z"></path><path d="M8 4v4H5m4 4h7m-7 4h7"></path>',
        payments: '<rect x="3" y="5" width="18" height="14" rx="2"></rect><path d="M3 10h18m-13 5h3"></path>',
        profile: '<circle cx="12" cy="8" r="4"></circle><path d="M5 21a7 7 0 0 1 14 0"></path>',
        notices: '<path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9"></path><path d="M10 21h4"></path>',
        support: '<path d="M4 5h16v11H9l-5 4z"></path><path d="M8 9h8m-8 4h5"></path>',
        reports: '<path d="M4 19V5m0 14h17"></path><path d="m7 15 4-4 3 3 6-7"></path><path d="M17 7h3v3"></path>',
        logout: '<path d="M10 17l5-5-5-5m5 5H3"></path><path d="M12 3h6a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-6"></path>'
    };
    const icon = name => '<svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + (icons[name] || '') + '</svg>';
    const adminLinks = [
        ['/admin', 'overview', 'Шолу'], ['/admin/rooms', 'rooms', 'Бөлмелер'],
        ['/admin/students', 'students', 'Студенттер'],
        ['/admin/applications', 'applications', 'Өтініштер'], ['/admin/discounts', 'payments', 'Жеңілдіктер'], ['/admin/payments', 'payments', 'Төлемдер'],
        ['/admin/reports', 'reports', 'Есептер'],
        ['/admin/support', 'support', 'Хабарландыру / қолдау']
    ];
    const studentLinks = [
        ['/student', 'overview', 'Басты бет'], ['/dormitories', 'rooms', 'Жатақханалар'],
        ['/my-applications', 'applications', 'Өтінімдер'], ['/student/payments', 'payments', 'Төлемдер'],
        ['/student/notifications', 'notices', 'Хабарламалар'], ['/student/support', 'support', 'Қолдау'],
        ['/student-profile', 'profile', 'Профиль']
    ];
    const links = area === 'admin' ? adminLinks : studentLinks;
    const nav = document.getElementById('portal-nav');
    if (nav) nav.innerHTML = links.map(([route, iconName, label]) => {
        const active = path === route || (route !== '/admin' && route !== '/student' && path.startsWith(route + '/'));
        const badge = route === '/admin/applications' ? '<span class="nav-count" id="pending-application-count" hidden></span>' : route === '/student/notifications' ? '<span class="nav-count" id="unread-notification-count" hidden></span>' : '';
        return '<a class="nav-link' + (active ? ' active' : '') + '" data-route="' + route + '" href="' + route + '"' + (active ? ' aria-current="page"' : '') + '>' + icon(iconName) + '<span data-i18n="' + label + '">' + label + '</span>' + badge + '</a>';
    }).join('');
    const footer = document.querySelector('.sidebar-footer');
    if (footer) {
        const profileRoute = area === 'admin' ? '/admin' : '/student-profile';
        footer.innerHTML = '<a class="user-chip" id="portal-user-chip" href="' + profileRoute + '" aria-label="Профиль"><span class="user-avatar" id="portal-user-avatar"></span><span id="portal-user-name">Профиль</span></a>' +
            '<div class="preferences-row"><span class="preference-pill" aria-label="Тілді ауыстыру"><button type="button" data-language-choice="kk" aria-label="Қазақша">ҚАЗ</button><button type="button" data-language-choice="ru" aria-label="Русский">РУС</button><button type="button" data-language-choice="en" aria-label="English">ENG</button></span>' +
            '<button class="theme-toggle" type="button" data-theme-toggle aria-label="Қараңғы режимі"></button><button class="icon-button logout-button" type="button" data-logout aria-label="Жүйеден шығу" data-i18n-aria-label="Жүйеден шығу">' + icon('logout') + '</button></div>';
    }
    const initials = name => name.trim().split(/\s+/).slice(0, 2).map(part => part[0] || '').join('').toLocaleUpperCase(window.smartHostelLocale ? window.smartHostelLocale() : 'kk-KZ');
    fetch('/me?area=' + encodeURIComponent(area), { credentials: 'same-origin' })
        .then(response => response.ok ? response.json() : null)
        .then(user => {
            if (!user) return;
            const shortName = user.full_name.trim().split(/\s+/)[0] || user.full_name;
            const name = document.getElementById('portal-user-name');
            const avatar = document.getElementById('portal-user-avatar');
            if (name) name.textContent = shortName;
            if (avatar) avatar.textContent = initials(user.full_name);
            document.querySelectorAll('[data-current-user]').forEach(element => { element.textContent = user.full_name; });
        }).catch(() => {});
    document.addEventListener('smart-hostel-applications-updated', event => {
        const badge = document.getElementById('pending-application-count');
        if (!badge) return;
        const count = Number(event.detail?.pending || 0);
        badge.hidden = count <= 0; badge.textContent = count > 99 ? '99+' : String(count);
    });
    if (area === 'admin') fetch('/admin/applications/data', { credentials: 'same-origin' })
        .then(response => response.ok ? response.json() : null)
        .then(data => {
            const count = (data?.applications || []).filter(item => ['pending', 'new', 'review'].includes(item.status)).length;
            const badge = document.getElementById('pending-application-count');
            if (badge && count > 0) { badge.textContent = count > 99 ? '99+' : String(count); badge.hidden = false; }
        }).catch(() => {});
    if (area === 'student') fetch('/student/notifications/data', { credentials: 'same-origin' })
        .then(response => response.ok ? response.json() : null)
        .then(data => {
            const count = Number(data?.unread_count || 0);
            const badge = document.getElementById('unread-notification-count');
            if (badge && count > 0) { badge.textContent = count > 99 ? '99+' : String(count); badge.hidden = false; }
        }).catch(() => {});
})();
