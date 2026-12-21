document.getElementById('room-create-form').addEventListener('submit', async event => {
    event.preventDefault();
    const portal = window.adminPortal;
    const form = event.currentTarget;
    const message = document.getElementById('room-result');
    const button = form.querySelector('button[type="submit"]');
    message.textContent = '';
    message.classList.remove('error');
    button.disabled = true;
    try {
        const response = await fetch('/rooms?user_id=' + encodeURIComponent(portal.userId), {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                room_number: document.getElementById('room-number').value.trim(),
                floor: Number(document.getElementById('room-floor').value),
                capacity: Number(document.getElementById('room-capacity').value),
                price: Number(document.getElementById('room-price').value),
                status: 'available'
            })
        });
        const data = await response.json();
        if (!response.ok) throw new Error(window.smartHostelError(data.detail) || 'Бөлмені қосу мүмкін болмады');
        form.reset();
        message.textContent = 'Бөлме сәтті қосылды.';
    } catch (error) {
        message.textContent = error.message;
        message.classList.add('error');
    } finally { button.disabled = false; }
});
