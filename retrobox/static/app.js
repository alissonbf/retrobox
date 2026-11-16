// Envia formularios via fetch e troca o HTML do alvo (sem dependencias externas).
async function send(form, url, target) {
  const btn = form.querySelector('button[type=submit]');
  if (btn && url === form.action) { btn.disabled = true; btn.setAttribute('aria-busy', 'true'); }
  try {
    const res = await fetch(url, { method: 'POST', body: new FormData(form), headers: { 'X-Fragment': '1' } });
    target.innerHTML = await res.text();
  } catch (e) {
    target.innerHTML = '<div class="rb-alert rb-alert--danger" role="alert"><strong class="rb-alert__title">Sem conexão</strong>Falha de conexão com o app: ' + e + '</div>';
  } finally {
    if (btn && btn.isConnected) { btn.removeAttribute('aria-busy'); btn.disabled = false; }
  }
}

document.addEventListener('submit', (ev) => {
  const form = ev.target;
  if (!form.dataset.target) return;
  ev.preventDefault();
  if (form.id === 'apply') {
    // grava: substitui a area inteira de resultado
    send(form, form.action, document.querySelector('#result'));
  } else {
    send(form, form.action, document.querySelector(form.dataset.target));
  }
});

// Ao mudar nome/emulador/opcoes, recalcula a previa do que vai mudar.
let timer;
document.addEventListener('input', (ev) => {
  const form = ev.target.form;
  if (!form || !form.dataset.review) return;
  clearTimeout(timer);
  timer = setTimeout(async () => {
    const res = await fetch(form.dataset.review, { method: 'POST', body: new FormData(form), headers: { 'X-Fragment': '1' } });
    const html = await res.text();
    const tmp = document.createElement('div');
    tmp.innerHTML = html;
    // troca so a lista de mudancas e o botao, preservando o foco no campo
    const cur = form.querySelector('[data-plan-box]');
    const neu = tmp.querySelector('[data-plan-box]');
    if (cur && neu) cur.replaceWith(neu);
  }, 300);
});

// "Marcar todos visiveis" em listas com checkbox
document.addEventListener('click', (ev) => {
  const name = ev.target.dataset && ev.target.dataset.checkAll;
  if (!name) return;
  const boxes = [...ev.target.form.querySelectorAll(`input[type=checkbox][name="${name}"]`)];
  const all = boxes.every((b) => b.checked);
  boxes.forEach((b) => { b.checked = !all; });
});

// Formularios demorados (conversao de midia): mostra que esta trabalhando
document.addEventListener('submit', (ev) => {
  const form = ev.target;
  if (!form.hasAttribute('data-busy')) return;
  const btn = form.querySelector('button[type=submit]');
  if (btn) { btn.setAttribute('aria-busy', 'true'); btn.textContent = form.dataset.busy; }
});

// Tema: sistema -> claro -> escuro, guardado neste navegador.
(() => {
  const btn = document.querySelector('[data-theme-cycle]');
  if (!btn) return;
  const names = { '': 'sistema', light: 'claro', dark: 'escuro' };
  const order = ['', 'light', 'dark'];
  const root = document.documentElement;
  const show = () => { btn.querySelector('[data-theme-label]').textContent = names[root.dataset.theme || '']; };
  show();
  btn.addEventListener('click', () => {
    const next = order[(order.indexOf(root.dataset.theme || '') + 1) % order.length];
    if (next) root.dataset.theme = next; else delete root.dataset.theme;
    try { if (next) localStorage.setItem('rb-theme', next); else localStorage.removeItem('rb-theme'); } catch (e) {}
    show();
  });
})();
