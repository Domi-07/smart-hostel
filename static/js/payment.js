(() => {
    const t = key => window.smartHostelTranslate ? window.smartHostelTranslate(key) : key;
    const params = new URLSearchParams(window.location.search);
    const bookingId = Number(params.get('booking_id'));
    const form = document.getElementById('payment-form');
    const message = document.getElementById('payment-message');
    const button = document.getElementById('pay-button');
    const numberInput = document.getElementById('card-number');
    const holderInput = document.getElementById('card-holder');
    const expiryInput = document.getElementById('card-expiry');
    const cvvInput = document.getElementById('card-cvv');
    let idempotencyKey = '';
    button.textContent = t('Төлем жасау');

    const api = async (url, options = {}) => {
        const response = await fetch(url, { credentials: 'same-origin', ...options });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(window.smartHostelError(data.detail) || t('Сұрауды орындау мүмкін болмады.'));
        return data;
    };
    const key = () => window.crypto?.randomUUID
        ? window.crypto.randomUUID()
        : 'sh-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 18);
    const money = amount => window.formatPriceKzt(amount);
    const digits = value => value.replace(/\D/g, '');
    const brand = value => {
        if (/^4/.test(value)) return 'VISA';
        if (/^(5[1-5]|2[2-7])/.test(value)) return 'MASTERCARD';
        if (/^220[0-4]/.test(value)) return 'MIR';
        return 'CARD';
    };
    const luhnValid = value => {
        if (!/^\d{12,19}$/.test(value)) return false;
        let total = 0;
        [...value].reverse().forEach((digit, index) => {
            let number = Number(digit);
            if (index % 2 === 1) { number *= 2; if (number > 9) number -= 9; }
            total += number;
        });
        return total % 10 === 0;
    };
    const setButtonLabel = retry => {
        const amount = document.getElementById('amount').dataset.amount;
        if (!amount) return;
        button.textContent = t(retry ? 'Қайта көру' : 'Төлем жасау') + ' · ' + amount;
    };
    const showPaid = data => {
        document.getElementById('payment-entry').hidden = true;
        document.getElementById('payment-success').hidden = false;
        document.getElementById('success-details').textContent = data.receipt_number
            ? t('Төлем қабылданды') + ' · ' + data.receipt_number
            : t('Төлем қабылданды');
        const receiptLink = document.getElementById('receipt-link');
        if (data.payment_id) receiptLink.href = '/receipts/' + encodeURIComponent(data.payment_id);
        else receiptLink.hidden = true;
    };

    numberInput.addEventListener('input', () => {
        const value = digits(numberInput.value).slice(0, 19);
        numberInput.value = value.replace(/(.{4})/g, '$1 ').trim();
        const last4 = value.slice(-4).padStart(4, '•');
        document.getElementById('card-number-preview').textContent = '•••• •••• •••• ' + last4;
        document.getElementById('card-brand-preview').textContent = brand(value);
    });
    holderInput.addEventListener('input', () => {
        document.getElementById('card-holder-preview').textContent = holderInput.value.trim().toUpperCase() || 'CARD HOLDER';
    });
    expiryInput.addEventListener('input', () => {
        const value = digits(expiryInput.value).slice(0, 4);
        expiryInput.value = value.length > 2 ? value.slice(0, 2) + '/' + value.slice(2) : value;
        document.getElementById('card-expiry-preview').textContent = expiryInput.value || 'MM/YY';
    });

    async function load() {
        if (!Number.isInteger(bookingId) || bookingId <= 0) throw new Error(t('Орналасу деректері табылмады.'));
        const data = await api('/payment-details?booking_id=' + encodeURIComponent(bookingId));
        document.getElementById('amount').textContent = money(data.amount);
        document.getElementById('payment-rate-breakdown').textContent = Number(data.discount_percent) > 0 ? `Бастапқы баға: ${money(data.base_amount)} · Жеңілдік: ${data.discount_percent}%` : '';
        if (Number(data.amount) === 0) { document.getElementById('payment-entry').hidden = true; message.textContent = 'Жеңілдікпен толық өтелді. Төлем қажет емес.'; return; }
        document.getElementById('amount').dataset.amount = money(data.amount);
        setButtonLabel(false);
        document.getElementById('room-number').textContent = data.room_number || '—';
        document.getElementById('room-floor').textContent = data.floor == null ? '—' : data.floor;
        if (data.payment_complete) {
            showPaid({ payment_id: data.payment_id, receipt_number: data.receipt_number });
            return;
        }
        idempotencyKey = key();
    }

    form.addEventListener('submit', async event => {
        event.preventDefault();
        if (!form.reportValidity()) return;
        const cardNumber = digits(numberInput.value);
        if (!luhnValid(cardNumber)) {
            message.textContent = t('Карта нөмірін тексеріңіз.');
            return;
        }
        if (!/^\d{2}\/\d{2}$/.test(expiryInput.value)) {
            message.textContent = t('Жарамдылық мерзімін MM/YY форматында енгізіңіз.');
            return;
        }
        const [monthText, yearText] = expiryInput.value.split('/');
        const month = Number(monthText);
        const year = 2000 + Number(yearText);
        const now = new Date();
        if (month < 1 || month > 12 || year < now.getFullYear() || (year === now.getFullYear() && month < now.getMonth() + 1)) {
            message.textContent = t('Картаның жарамдылық мерзімі өтіп кеткен.');
            return;
        }

        button.disabled = true;
        message.textContent = t('Төлем өңделіп жатыр...');
        try {
            const data = await api('/payments/pay', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    booking_id: bookingId,
                    card_number: cardNumber,
                    holder: holderInput.value.trim(),
                    expiry: expiryInput.value,
                    cvv: digits(cvvInput.value),
                    idempotency_key: idempotencyKey || (idempotencyKey = key())
                })
            });
            if (data.status === 'paid') {
                showPaid(data);
                return;
            }
            message.textContent = t(window.smartHostelError(data.detail) || 'Төлем өтпеді. Карта деректерін тексеріп, қайта көріңіз.');
            idempotencyKey = key();
            cvvInput.value = '';
            setButtonLabel(true);
        } catch (error) {
            message.textContent = t(error.message || 'Төлем орындалмады. Қайталап көріңіз.');
            cvvInput.value = '';
            setButtonLabel(true);
        } finally {
            button.disabled = false;
        }
    });

    load().catch(error => {
        message.textContent = t(error.message || 'Төлем деректерін жүктеу мүмкін болмады.');
        button.disabled = true;
    });
})();
