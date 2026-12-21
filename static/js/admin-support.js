(() => {
    const messageBox = document.getElementById("admin-support-message");
    const ticketRows = document.getElementById("support-ticket-rows");
    const announcementList = document.getElementById("admin-announcement-list");
    const ticketCategories = {
        plumbing: "Сантехника", furniture: "Жиһаз", electrical: "Электр жабдығы", other: "Басқа мәселе"
    };
    const ticketStatuses = { new: "Жаңа", in_progress: "Қаралуда", resolved: "Орындалды" };
    const setMessage = (value, isError = false) => {
        messageBox.textContent = value || "";
        messageBox.classList.toggle("error", isError);
    };
    const formatDate = value => {
        const date = value ? new Date(value) : null;
        return date && !Number.isNaN(date.getTime())
            ? new Intl.DateTimeFormat(window.smartHostelLocale ? window.smartHostelLocale() : 'kk-KZ', { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }).format(date)
            : "—";
    };
    const api = async (path, options = {}) => {
        const response = await fetch(path, {
            credentials: "same-origin",
            ...options,
            headers: { "Content-Type": "application/json", ...(options.headers || {}) }
        });
        const data = await response.json();
        if (!response.ok) throw new Error(window.smartHostelError(data.detail) || "Сұрауды орындау мүмкін болмады.");
        return data;
    };
    const emptyMessage = (container, text) => {
        const empty = document.createElement("p");
        empty.className = "empty-state";
        empty.textContent = text;
        container.replaceChildren(empty);
    };

    function renderAnnouncements(items) {
        announcementList.replaceChildren();
        if (!items.length) return emptyMessage(announcementList, "Әзірге хабарландыру жарияланбаған.");
        for (const item of items) {
            const card = document.createElement("article");
            card.className = `admin-announcement-card${item.published ? "" : " is-hidden"}`;
            const title = document.createElement("h4");
            title.textContent = item.title;
            const body = document.createElement("p");
            body.textContent = item.body;
            const meta = document.createElement("div");
            meta.className = "admin-announcement-meta";
            const date = document.createElement("small");
            date.textContent = `${item.importance === "important" ? "Маңызды · " : ""}${formatDate(item.created_at)}`;
            const visibility = document.createElement("span");
            visibility.className = item.published ? "badge success" : "badge";
            visibility.textContent = item.published ? "Жарияланған" : "Жасырын";
            meta.append(date, visibility);
            const button = document.createElement("button");
            button.className = "button secondary small";
            button.type = "button";
            button.dataset.announcementId = item.id;
            button.dataset.published = String(item.published);
            button.textContent = item.published ? "Жасыру" : "Қайта жариялау";
            card.append(title, body, meta, button);
            announcementList.appendChild(card);
        }
    }

    function renderTickets(items) {
        ticketRows.replaceChildren();
        document.getElementById("ticket-count").textContent = `${items.length} өтінім`;
        if (!items.length) {
            const row = document.createElement("tr");
            const cell = document.createElement("td");
            cell.colSpan = 5;
            cell.className = "empty-state";
            cell.textContent = "Әзірге қолдау өтінімі жоқ.";
            row.appendChild(cell);
            ticketRows.appendChild(row);
            return;
        }
        for (const item of items) {
            const row = document.createElement("tr");
            const studentCell = document.createElement("td");
            studentCell.className = "ticket-student";
            const name = document.createElement("strong");
            name.textContent = item.full_name || "Аккаунт жойылған";
            const contact = document.createElement("small");
            contact.textContent = [item.phone, item.email, item.room_number ? `Бөлме ${item.room_number}` : ""].filter(Boolean).join(" · ");
            studentCell.append(name, contact);

            const category = document.createElement("td");
            category.textContent = ticketCategories[item.category] || item.category;
            const description = document.createElement("td");
            description.className = "ticket-message";
            description.textContent = item.message;
            const date = document.createElement("td");
            date.className = "ticket-date";
            date.textContent = formatDate(item.created_at);
            const statusCell = document.createElement("td");
            const select = document.createElement("select");
            select.className = "ticket-status";
            select.dataset.ticketId = item.id;
            select.setAttribute("aria-label", `${item.full_name || "Студент"} өтінімінің мәртебесі`);
            for (const [value, label] of Object.entries(ticketStatuses)) {
                const option = document.createElement("option");
                option.value = value;
                option.textContent = label;
                option.selected = item.status === value;
                select.appendChild(option);
            }
            statusCell.appendChild(select);
            row.append(studentCell, category, description, date, statusCell);
            ticketRows.appendChild(row);
        }
    }

    async function load() {
        const data = await api("/admin/support/data");
        document.getElementById("application-deadline").value = data.settings.application_deadline || "";
        document.getElementById("next-payment-date-admin").value = data.settings.next_payment_date || "";
        renderAnnouncements(data.announcements || []);
        renderTickets(data.tickets || []);
    }

    document.getElementById("portal-settings-form").addEventListener("submit", async event => {
        event.preventDefault();
        const button = document.getElementById("settings-submit");
        button.disabled = true;
        setMessage("");
        try {
            await api("/admin/portal-settings", {
                method: "PUT",
                body: JSON.stringify({
                    application_deadline: document.getElementById("application-deadline").value || null,
                    next_payment_date: document.getElementById("next-payment-date-admin").value || null
                })
            });
            setMessage("Мерзімдер сақталды. Студенттің басты беті жаңартылды.");
        } catch (error) {
            setMessage(error.message || "Мерзімдерді сақтау мүмкін болмады.", true);
        } finally {
            button.disabled = false;
        }
    });

    document.getElementById("announcement-form").addEventListener("submit", async event => {
        event.preventDefault();
        const button = document.getElementById("announcement-submit");
        button.disabled = true;
        setMessage("");
        try {
            await api("/admin/announcements", {
                method: "POST",
                body: JSON.stringify({
                    title: document.getElementById("announcement-title").value.trim(),
                    body: document.getElementById("announcement-body").value.trim(),
                    importance: document.getElementById("announcement-importance").value
                })
            });
            event.target.reset();
            await load();
            setMessage("Хабарландыру студенттердің басты бетіне жарияланды.");
        } catch (error) {
            setMessage(error.message || "Хабарландыру жарияланбады.", true);
        } finally {
            button.disabled = false;
        }
    });

    announcementList.addEventListener("click", async event => {
        const button = event.target.closest("[data-announcement-id]");
        if (!button) return;
        button.disabled = true;
        setMessage("");
        try {
            await api(`/admin/announcements/${encodeURIComponent(button.dataset.announcementId)}/visibility`, {
                method: "PATCH",
                body: JSON.stringify({ published: button.dataset.published !== "true" })
            });
            await load();
            setMessage("Хабарландыру мәртебесі жаңартылды.");
        } catch (error) {
            setMessage(error.message || "Хабарландыру мәртебесін өзгерту мүмкін болмады.", true);
            button.disabled = false;
        }
    });

    ticketRows.addEventListener("change", async event => {
        const select = event.target.closest("[data-ticket-id]");
        if (!select) return;
        select.disabled = true;
        setMessage("");
        try {
            await api(`/admin/support/tickets/${encodeURIComponent(select.dataset.ticketId)}/status`, {
                method: "PATCH",
                body: JSON.stringify({ status: select.value })
            });
            setMessage("Өтінім мәртебесі жаңартылды.");
        } catch (error) {
            setMessage(error.message || "Өтінім мәртебесін жаңарту мүмкін болмады.", true);
        } finally {
            select.disabled = false;
        }
    });

    load().catch(error => {
        emptyMessage(announcementList, "Хабарландыруларды жүктеу мүмкін болмады.");
        const row = document.createElement("tr");
        const cell = document.createElement("td");
        cell.colSpan = 5;
        cell.className = "empty-state";
        cell.textContent = "Өтінімдер тізімін жүктеу мүмкін болмады.";
        row.appendChild(cell);
        ticketRows.replaceChildren(row);
        setMessage(error.message || "Әкімші деректерін жүктеу мүмкін болмады.", true);
    });
})();
