// Leel's side of the browser. It opens its own chat window, types what Leel
// sends, and hands back the text on the page. It has access to the chat sites
// named in its manifest and nothing else, asks for no cookies, and acts only
// on windows it opened.
//
// Leel reaches it through native messaging: Chrome starts Leel's small host
// program and the two talk over its stdin and stdout. No network port.

const HOST = 'dev.leel.relay';
const mine = new Set();          // ids of the tabs opened here
let port = null;

function connect() {
  if (port) return;
  port = chrome.runtime.connectNative(HOST);
  port.onDisconnect.addListener(() => { void chrome.runtime.lastError; port = null; });
  port.onMessage.addListener(async m => {
    let out;
    try { out = { result: await act(m) }; }
    catch (e) { out = { error: String(e && e.message || e) }; }
    if (port) port.postMessage({ id: m.id, ...out });
  });
}

async function act(m) {
  if (m.op === 'ping') return chrome.runtime.getManifest().version;
  if (m.op === 'open') {
    // A window of its own, unfocused: a hidden tab is slowed down by Chrome.
    const w = await chrome.windows.create({
      url: m.url, focused: false, width: 900, height: 800 });
    mine.add(w.tabs[0].id);
    return w.tabs[0].id;
  }
  // An unpacked extension reads its files again, so an update needs no clicks.
  if (m.op === 'reload') { setTimeout(() => chrome.runtime.reload(), 200); return true; }
  if (!mine.has(m.tab)) throw new Error('the chat window was closed');
  if (m.op === 'close') { mine.delete(m.tab); return chrome.tabs.remove(m.tab); }
  const func = { state: pageState, type: pageType, send: pageSend, clear: pageClear }[m.op];
  if (!func) throw new Error('unknown request');
  const [r] = await chrome.scripting.executeScript({
    target: { tabId: m.tab }, func, args: m.op === 'type' ? [m.text] : [] });
  return r.result;
}

// ---- these run inside the page, so each one stands alone

function pageState() {
  const rect = e => e.getBoundingClientRect();
  const seen = e => { const r = rect(e); return r.width > 20 && r.height > 10; };
  const big = e => { const r = rect(e); return r.width > 60 && r.height > 40; };
  const box = [...document.querySelectorAll('textarea, [contenteditable="true"]')]
    .find(e => !e.readOnly && rect(e).width > 80);
  // The conversation, without the message form and its button labels.
  const form = box && box.closest('form');
  let text = (document.querySelector('main') || document.body || {}).innerText || '';
  if (form && form.innerText.trim()) text = text.replace(form.innerText.trim(), '');
  // ChatGPT shows code in a bare <code>; other sites wrap it in <pre>.
  const blocks = [...document.querySelectorAll('pre, code')]
    .filter(e => getComputedStyle(e).whiteSpace.startsWith('pre')
                 && !(e.parentElement && e.parentElement.closest('pre')))
    .map(e => e.innerText).filter(t => t.includes('\n'));
  const gate = /^just a moment/i.test(document.title)
    || [...document.querySelectorAll('iframe')].some(f =>
         /captcha|challenges\.cloudflare|arkoselabs/i.test(f.src) && big(f));
  const named = e => ((e.innerText || '').trim().slice(0, 40) + ' '
    + (e.getAttribute('aria-label') || '') + ' '
    + (e.getAttribute('data-testid') || '')).trim();
  const controls = [...document.querySelectorAll('button, [role="button"], a')].filter(seen);
  // A site that wants a sign-in says so on a button, or sends you to a page for it.
  const signin = /\/(sign[-_]?in|log[-_]?in|auth)\b/i.test(location.pathname)
    || controls.some(e => /^(log ?in|sign ?in|sign ?up)\b/i.test(named(e)));
  // While an answer is still being written the site offers a way to stop it.
  const busy = controls.some(e => /^stop\b|stop (generating|streaming|response|answer)/i
    .test(named(e)));
  // What is still waiting in the message box. Empty after a send that worked.
  const draft = box ? ((box.value !== undefined ? box.value : box.innerText) || '').trim().length : 0;
  return { box: !!box, blocks, gate, text, signin, busy, draft };
}

// A notice laid over the page stops typing. Close it when all it wants is to
// be read. Anything that asks for a decision is left for the person.
function pageClear() {
  const seen = e => { const r = e.getBoundingClientRect(); return r.width > 20 && r.height > 10; };
  let closed = 0;
  for (const d of [...document.querySelectorAll('[role="dialog"], dialog')].filter(seen)) {
    if (/terms|polic(y|ies)|agree|consent|subscri|upgrade|pay|plan|delete|sign|log ?in/i
          .test(d.innerText)) continue;
    const button = [...d.querySelectorAll('button')].filter(seen).find(e =>
      /^(continue|got it|ok(ay)?|dismiss|close|not now|maybe later|skip)$/i
        .test((e.innerText || e.getAttribute('aria-label') || '').trim()));
    if (button) { button.click(); closed++; }
  }
  return closed;
}

function pageType(text) {
  const size = e => { const r = e.getBoundingClientRect(); return r.width * r.height; };
  const box = [...document.querySelectorAll('textarea, [contenteditable="true"]')]
    .filter(e => !e.readOnly).sort((a, b) => size(b) - size(a))[0];
  if (!box) return false;
  box.focus();
  document.execCommand('selectAll');
  return document.execCommand('insertText', false, text);
}

function pageSend() {
  const size = e => { const r = e.getBoundingClientRect(); return r.width * r.height; };
  const box = [...document.querySelectorAll('textarea, [contenteditable="true"]')]
    .filter(e => !e.readOnly).sort((a, b) => size(b) - size(a))[0];
  if (!box) return false;
  const named = e => ((e.getAttribute('aria-label') || '') + ' '
    + (e.getAttribute('data-testid') || '') + ' ' + (e.innerText || '')).trim();
  const off = e => e.disabled || e.getAttribute('aria-disabled') === 'true';
  // The send button belongs to the message box: look in its form first, then
  // in the nearest ancestors. A page can hold other forms with other buttons.
  let button = null;
  for (let at = box.closest('form') || box.parentElement, n = 0; at && n < 8 && !button;
       at = at.parentElement, n++) {
    const all = [...at.querySelectorAll('button, [role="button"]')];
    button = all.find(e => /send|submit/i.test(named(e)) && !/stop/i.test(named(e)))
      || (at.tagName === 'FORM' && all.filter(e => e.type === 'submit').pop()) || null;
  }
  // While an answer is being written the button is a stop button, and Enter
  // does nothing. Say so, and the caller waits for the site to finish.
  const writing = [...document.querySelectorAll('button, [role="button"]')].some(e =>
    /^stop\b|stop (generating|streaming|response|answer)/i.test(named(e))
    && e.getBoundingClientRect().width > 10);
  if (writing) return false;
  if (button) {
    if (off(button)) return false;
    button.click();
    return true;
  }
  // No button to be found: Enter sends on every chat site in the list.
  const key = { key: 'Enter', code: 'Enter', keyCode: 13, which: 13,
                bubbles: true, cancelable: true };
  box.dispatchEvent(new KeyboardEvent('keydown', key));
  box.dispatchEvent(new KeyboardEvent('keyup', key));
  return true;
}

chrome.runtime.onInstalled.addListener(connect);
chrome.runtime.onStartup.addListener(connect);
chrome.alarms.onAlarm.addListener(connect);
chrome.alarms.create('connect', { periodInMinutes: 0.5 });
connect();
