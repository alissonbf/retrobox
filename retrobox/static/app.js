// Comportamentos do RetroBox. A navegacao e os formularios sao do htmx (hx-boost no <body>).
//
// Este arquivo carrega UMA vez (no <head>, com defer). O htmx troca o conteudo do <body> a cada
// clique, entao tudo aqui escuta no `document` (delegacao de eventos) em vez de ligar em cada
// elemento: os elementos novos funcionam sem precisar ligar de novo.

// Enviando um formulario: o botao fica desabilitado e mostra "carregando" (aria-busy) ate a resposta,
// para nao enviar duas vezes. So reabilita o que ele mesmo desabilitou (um botao bloqueado por erro continua).
document.addEventListener('htmx:beforeRequest', (ev) => {
  const form = ev.detail.elt.closest && ev.detail.elt.closest('form');
  const btn = form && form.querySelector('button[type=submit]');
  if (!btn || btn.disabled) return;
  btn.disabled = true;
  btn.dataset.rbBusy = '1';
  btn.setAttribute('aria-busy', 'true');
});
document.addEventListener('htmx:afterRequest', (ev) => {
  const form = ev.detail.elt.isConnected && ev.detail.elt.closest && ev.detail.elt.closest('form');
  const btn = form && form.querySelector('button[type=submit][data-rb-busy]');
  if (!btn) return;
  btn.disabled = false;
  delete btn.dataset.rbBusy;
  btn.removeAttribute('aria-busy');
});

// Sem conexao com o app (servidor parado): avisa no lugar de ficar parado.
document.addEventListener('htmx:sendError', () => {
  const main = document.querySelector('.rb-main');
  if (main) main.insertAdjacentHTML('afterbegin',
    '<div class="rb-alert rb-alert--danger" role="alert"><strong class="rb-alert__title">Sem conexão</strong>' +
    'O app não respondeu. Ele ainda está rodando?</div>');
});

// Ao mudar nome/emulador/opcoes na revisao de uma ROM, recalcula a previa do que vai mudar.
let timer;
document.addEventListener('input', (ev) => {
  const form = ev.target.form;
  if (!form || !form.dataset.review) return;
  clearTimeout(timer);
  timer = setTimeout(async () => {
    const res = await fetch(form.dataset.review, { method: 'POST', body: new FormData(form), headers: { 'X-Fragment': '1' } });
    const tmp = document.createElement('div');
    tmp.innerHTML = await res.text();
    // troca so a lista de mudancas e o botao, preservando o foco no campo
    const cur = form.querySelector('[data-plan-box]');
    const neu = tmp.querySelector('[data-plan-box]');
    if (cur && neu) { cur.replaceWith(neu); htmx.process(neu); }
  }, 300);
});

// "Marcar todos visiveis" em listas com checkbox
document.addEventListener('click', (ev) => {
  const name = ev.target.dataset && ev.target.dataset.checkAll;
  if (!name) return;
  // form.elements inclui caixas ligadas ao formulario pelo atributo form="..." (fora dele no HTML)
  const boxes = [...ev.target.form.elements].filter((el) => el.type === 'checkbox' && el.name === name);
  const all = boxes.every((b) => b.checked);
  boxes.forEach((b) => { b.checked = !all; });
});

// Formularios demorados (conversao de midia): explica a espera no proprio botao
document.addEventListener('htmx:beforeRequest', (ev) => {
  const form = ev.detail.elt.closest && ev.detail.elt.closest('form[data-busy]');
  const btn = form && form.querySelector('button[type=submit]');
  if (btn) btn.textContent = form.dataset.busy;
});

// Tema: sistema -> claro -> escuro, guardado neste navegador.
const THEMES = { '': 'sistema', light: 'claro', dark: 'escuro' };
function showTheme() {
  const label = document.querySelector('[data-theme-label]');
  if (label) label.textContent = THEMES[document.documentElement.dataset.theme || ''];
}
document.addEventListener('click', (ev) => {
  if (!ev.target.closest('[data-theme-cycle]')) return;
  const root = document.documentElement;
  const order = Object.keys(THEMES);
  const next = order[(order.indexOf(root.dataset.theme || '') + 1) % order.length];
  if (next) root.dataset.theme = next; else delete root.dataset.theme;
  try { if (next) localStorage.setItem('rb-theme', next); else localStorage.removeItem('rb-theme'); } catch (e) {}
  showTheme();
});
document.addEventListener('DOMContentLoaded', showTheme);
document.addEventListener('htmx:afterSettle', showTheme);
