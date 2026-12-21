(() => {
    const {request: api, money} = window.adminTools;
    const form = document.getElementById('discount-form'), grid = document.getElementById('discount-grid');
    const message = document.getElementById('discount-message'), save = document.getElementById('save-discounts');
    const node = (tag, text, className = '') => Object.assign(document.createElement(tag), {textContent:text, className});
    async function load() {
        try {
            const data = await api('/admin/category-discounts'); grid.replaceChildren();
            data.categories.forEach(category => {
                const card = node('article', '', 'discount-card'); card.append(node('h2', category.label));
                const label = node('label', 'Жеңілдік пайызы', 'field'); label.htmlFor = `discount-${category.key}`;
                const input = document.createElement('input'); Object.assign(input, {id:label.htmlFor, name:category.key, type:'number', min:'0', max:'100', step:'0.01', required:true, value:category.discount_percent});
                const control = node('span', '', 'discount-input'); control.append(input, node('span', '%')); label.append(control);
                const preview = node('p', '', 'discount-preview');
                const update = () => { preview.textContent = `Мысалы, 50 000 ₸ → ${money(50000 * (100 - Number(input.value || 0)) / 100)}`; };
                input.addEventListener('input', update); update(); card.append(label, preview); grid.append(card);
            }); save.disabled = false;
        } catch (error) { message.textContent = error.message; message.classList.add('error'); }
    }
    form.addEventListener('submit', async event => {
        event.preventDefault(); if (!form.reportValidity()) return;
        save.disabled = true; message.textContent = ''; message.className = 'form-message';
        const discounts = Object.fromEntries([...grid.querySelectorAll('input')].map(input => [input.name, input.value]));
        try { const data = await api('/admin/category-discounts', {method:'PUT', headers:{'Content-Type':'application/json'}, body:JSON.stringify({discounts})}); message.textContent = data.message; message.classList.add('success'); }
        catch (error) { message.textContent = error.message; message.classList.add('error'); }
        finally { save.disabled = false; }
    });
    load();
})();
