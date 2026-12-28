// C12 도입 문의 양식 — 가짜 DOM·가짜 응답으로 제출 흐름을 돌린다(실제 접수는 보내지 않는다).
// 사용: node tests/inquiry_harness.js <html 경로>  → 결과 JSON 한 줄
'use strict';
const fs = require('fs');
const h = fs.readFileSync(process.argv[2], 'utf8');
const js = h.slice(h.lastIndexOf('<script>') + 8, h.lastIndexOf('</script>'));

function run(fetchImpl, fields) {
  const el = {};
  const timers = [];
  const mk = (id) => (el[id] = el[id] || {
    id, classList: { toggle() {}, add() {} }, addEventListener(t, f) { (this.h = this.h || {})[t] = f; },
    setAttribute() {}, getAttribute() { return 'false'; }, removeAttribute() {}, getBoundingClientRect() { return { top: 999 }; },
    focus() {}, textContent: '', disabled: false, style: {} });
  const f = {};
  ['name', 'shop', 'tel', 'mail', 'plan', 'msg', 'website'].forEach(n => { f[n] = { value: fields[n] || '', focus() {} }; });
  f.consent = { checked: fields.consent !== false, focus() {} };
  const fm = mk('inq');
  fm.elements = f;
  fm.resets = 0;
  fm.reset = () => { fm.resets++; Object.keys(f).forEach(k => { if ('value' in f[k]) f[k].value = ''; }); };
  const doc = { getElementById: mk, querySelectorAll: () => [], addEventListener() {}, body: { style: {} } };
  const win = { matchMedia: () => ({ matches: true }), addEventListener() {}, scrollY: 0, innerWidth: 1000 };
  const st = (fn, ms) => { timers.push({ fn, ms }); return timers.length; };
  new Function('document', 'window', 'fetch', 'location', 'setTimeout', 'clearTimeout', js)(
    doc, win, fetchImpl, { pathname: '/', hash: '#contact' }, st, () => {});
  return { el, f, fm, timers, submit() { fm.h.submit({ preventDefault() {} }); } };
}

const tick = () => new Promise(r => setImmediate(r));
const ok = (j) => async () => ({ json: async () => j });
const BASE = { name: '홍길동', tel: '010-1234-5678', msg: '도입 문의' };

(async () => {
  const out = {};
  async function caseOf(key, fetchImpl, fields, after) {
    const c = run(fetchImpl, fields || BASE);
    c.submit();
    await tick(); await tick(); await tick();
    if (after) await after(c);
    out[key] = { msg: c.el['inq-msg'].textContent, disabled: c.el['inq-go'].disabled,
                 resets: c.fm.resets, name: c.f.name.value, tel: c.f.tel.value, timers: c.timers.map(t => t.ms) };
  }
  let body = null, calls = 0;
  await caseOf('ok', async (u, o) => { calls++; body = JSON.parse(o.body); return { json: async () => ({ ok: true }) }; });
  out.ok.body = body; out.ok.url = 'https://www.gowon.co.kr/api/lead';
  await caseOf('rejected', ok({ ok: false }));
  await caseOf('why_tel', ok({ ok: false, error: 'tel' }));
  await caseOf('why_mail', ok({ ok: false, error: 'mail' }));
  await caseOf('why_rate', ok({ ok: false, error: 'rate' }));
  await caseOf('not_json', async () => ({ json: async () => { throw new Error('bad json'); } }));
  await caseOf('network', async () => { throw new Error('net'); });
  await caseOf('timeout', () => new Promise(() => {}), null, async (c) => {
    c.timers.filter(t => t.ms === 8000).forEach(t => t.fn());
  });
  // 8초 뒤에 늦게 ok:true 가 와도 문구를 뒤집지 않는다
  let late;
  await caseOf('late_ok', () => new Promise(r => { late = r; }), null, async (c) => {
    c.timers.filter(t => t.ms === 8000).forEach(t => t.fn());
    late({ json: async () => ({ ok: true }) }); await tick(); await tick();
  });
  calls = 0;
  await caseOf('bad_tel', async () => { calls++; return { json: async () => ({ ok: true }) }; }, { name: 'a', tel: '12' });
  out.bad_tel.calls = calls;
  // 두 번 누르기 — 한 번만 보낸다
  let n = 0;
  const c = run(async () => { n++; return new Promise(() => {}); }, BASE);
  c.submit(); c.submit(); await tick();
  out.double = { calls: n };
  process.stdout.write(JSON.stringify(out));
})();
