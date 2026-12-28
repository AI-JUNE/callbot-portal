const fs = require('fs');
const h = fs.readFileSync('public/index.html', 'utf8');
const js = h.slice(h.lastIndexOf('<script>') + 8, h.lastIndexOf('</script>'));
new Function(js); // 문법 검사
// 가짜 DOM 으로 제출 흐름 시험
function run(fetchImpl, fields) {
  const el = {};
  const mk = (id) => (el[id] = el[id] || {
    id, classList: { toggle() {}, add() {} }, addEventListener(t, f) { (this.h = this.h || {})[t] = f; },
    setAttribute() {}, getAttribute() { return 'false'; }, removeAttribute() {}, getBoundingClientRect() { return { top: 999 }; },
    focus() {}, reset() {}, textContent: '', disabled: false, style: {} });
  const f = {}; ['name','shop','tel','mail','plan','msg','website'].forEach(n => f[n] = { value: fields[n] || '', focus() {} });
  f.consent = { checked: !!fields.consent, focus() {} };
  const fm = mk('inq'); fm.elements = f; fm.reset = () => {};
  const doc = { getElementById: mk, querySelectorAll: () => [], addEventListener() {}, body: { style: {} } };
  const win = { matchMedia: () => ({ matches: true }), addEventListener() {}, scrollY: 0, innerWidth: 1000 };
  new Function('document', 'window', 'fetch', 'location', 'setTimeout', 'clearTimeout', js)(doc, win, fetchImpl, { pathname: '/', hash: '' }, setTimeout, clearTimeout);
  return el;
}
const tick = () => new Promise(r => setTimeout(r, 20));
(async () => {
  let e = run(async () => { throw new Error('호출되면 안 됨'); }, { name: '', tel: '010' , consent: true });
  e.inq.h.submit({ preventDefault() {} });
  console.log('이름 없음:', e['inq-msg'].textContent);
  e = run(async () => { throw new Error('호출되면 안 됨'); }, { name: 'a', consent: true });
  e.inq.h.submit({ preventDefault() {} });
  console.log('연락처 없음:', e['inq-msg'].textContent);
  e = run(async () => { throw new Error('호출되면 안 됨'); }, { name: 'a', tel: '1', consent: false });
  e.inq.h.submit({ preventDefault() {} });
  console.log('동의 없음:', e['inq-msg'].textContent);
  let body = null;
  e = run(async (u, o) => { body = JSON.parse(o.body); return { json: async () => ({ ok: true }) }; }, { name: 'a', tel: '010', consent: true });
  e.inq.h.submit({ preventDefault() {} }); await tick();
  console.log('성공:', e['inq-msg'].textContent, body.service, body.src, body.consent);
  e = run(async () => ({ json: async () => ({ ok: false }) }), { name: 'a', tel: '010', consent: true });
  e.inq.h.submit({ preventDefault() {} }); await tick();
  console.log('ok false:', e['inq-msg'].textContent, 'disabled=', e['inq-go'].disabled);
  e = run(async () => { throw new Error('net'); }, { name: 'a', tel: '010', consent: true });
  e.inq.h.submit({ preventDefault() {} }); await tick();
  console.log('네트워크 오류:', e['inq-msg'].textContent);
  let n = 0;
  e = run(async () => { n++; return new Promise(() => {}); }, { name: 'a', tel: '010', consent: true });
  e.inq.h.submit({ preventDefault() {} }); e.inq.h.submit({ preventDefault() {} }); await tick();
  console.log('두 번 누르기 호출 수:', n);
  process.exit(0);
})();
