(() => {
    const pad = value => String(value).padStart(2, '0');

    function format(value, includeTime = false) {
        if (value == null || value === '') return '';
        const input = String(value);
        const dateOnly = input.match(/^(\d{4})-(\d{2})-(\d{2})$/);
        let date;

        if (dateOnly) {
            const [, year, month, day] = dateOnly;
            const check = new Date(Date.UTC(Number(year), Number(month) - 1, Number(day)));
            if (check.getUTCFullYear() !== Number(year) || check.getUTCMonth() + 1 !== Number(month) || check.getUTCDate() !== Number(day)) return '';
            return `${day}.${month}.${year}`;
        }

        date = value instanceof Date ? value : new Date(input);
        if (Number.isNaN(date.getTime())) return '';
        const label = `${pad(date.getDate())}.${pad(date.getMonth() + 1)}.${date.getFullYear()}`;
        const hasTime = value instanceof Date || /[T ]\d{2}:\d{2}/.test(input);
        return includeTime && hasTime
            ? `${label} ${pad(date.getHours())}:${pad(date.getMinutes())}`
            : label;
    }

    window.QonysDate = Object.freeze({ format });
})();