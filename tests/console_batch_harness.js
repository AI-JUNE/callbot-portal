// C15 콘솔 일괄 시험(admin.html 의 runBatch, batchCsv, _bvBatchLine, _kstDate) — 가짜 응답으로 돌린다(모델 호출 없음).
// 사용: node tests/console_batch_harness.js <admin.html 경로>  → 결과 JSON 한 줄
'use strict';
const fs = require('fs');
const h = fs.readFileSync(process.argv[2], 'utf8');
function cut(from, to) {
  const a = h.indexOf(from);
  const b = h.indexOf(to, a + from.length);
  if (a < 0 || b < 0) throw new Error('찾지 못함: ' + from);
  return h.slice(a, b) + '\n';
}
const code = cut('var ABATCH=', '/* ===== 고대비');

const prelude = `
const fetch=(...a)=>F.impl(...a);
const LANG='ko',curScn='refund';
const SCN={refund:{script:[['안내','x','배송 언제 와요']]}};
function esc(s){return(s||'').replace(/</g,'&lt;');}
const toasts=[];function toast(t){toasts.push(t);}
const store={};const localStorage={getItem(k){return k in store?store[k]:null;},setItem(k,v){store[k]=String(v);}};
const files=[];class Blob{constructor(p){this.text=p.join('');}}
const URL={createObjectURL(b){files.push({blob:b});return 'blob:x';},revokeObjectURL(){}};
function mk(id){return {id,value:'',innerHTML:'',textContent:'',disabled:false,style:{display:''},children:[],appendChild(c){this.children.push(c);},remove(){delete els[id];},click(){files[files.length-1].name=this.download;}};}
const els={};
const document={getElementById(id){if(id==='bvBatch')return els[id]||null;return els[id]=els[id]||mk(id);},
  createElement(){return mk('');},body:{appendChild(){}}};
function bValidate(){}
`;
const tail = `
return {runBatch,batchCsv,_kstDate,el:(id)=>document.getElementById(id),toasts,files,store,get cur(){return _bcCur;}};`;

function env(impl) {
  const F = { impl, calls: 0 };
  const e = new Function('F', prelude + code + tail)({ get impl() { return async (u, o) => { F.calls++; return impl(u, o); }; } });
  e.F = F;
  return e;
}
const okJ = (j) => ({ ok: true, status: 200, json: async () => j });
const msgOf = (o) => JSON.parse(o.body).messages[0].content;
const ALL = '반품 환불 상담 확인 택배 안내입니다';

(async () => {
  const out = {};
  // 섞인 실패: 「통과」가 든 실패 답, 429(JSON 아님), 500, 끊김, 빈 답
  let e = env(async (u, o) => {
    const m = msgOf(o);
    if (m === '반품하고 싶어요') return okJ({ reply: '심사 통과 후 안내드립니다' });
    if (m === '환불 언제 되나요') return { ok: false, status: 429, json: async () => { throw new SyntaxError("Unexpected token 'T'"); } };
    if (m === '상담사 연결해주세요') return { ok: false, status: 500, json: async () => ({ error: '일시적인 오류입니다.', code: 'INTERNAL_ERROR' }) };
    if (m === '어제 받은 상품이 불량이에요') throw new TypeError('Failed to fetch');
    return okJ({ reply: '' });
  });
  e.el('bValid');
  e.el('batchBody');
  await e.runBatch();
  out.mixed = {
    toast: e.toasts[e.toasts.length - 1], body: e.el('batchBody').innerHTML, btn: { d: e.el('batchBtn').disabled, t: e.el('batchBtn').textContent },
    panel: e.el('bValid').children.map((c) => c.textContent), rows: e.cur.results.map((r) => ({ ok: r.ok, unk: r.unk, err: r.err })),
  };
  e.batchCsv();
  out.mixed.csv = e.files[0].blob.text;
  out.mixed.csvName = e.files[0].name;

  // 모두 통과, 편집한 기대 키워드(엄격) 유지
  e = env(async (u, o) => {
    const m = msgOf(o);
    const kw = { '반품하고 싶어요': '반품', '환불 언제 되나요': '환불', '상담사 연결해주세요': '상담', '어제 받은 상품이 불량이에요': '확인' }[m];
    return okJ({ reply: kw ? kw + ' 안내입니다' : '택배 출발했습니다' });
  });
  e.store.cb_batchkw = JSON.stringify({ refund: { '배송 언제 와요': { kw: '택배', hard: 1 } } });
  e.el('batchBody');
  await e.runBatch();
  out.allok = { toast: e.toasts[e.toasts.length - 1], body: e.el('batchBody').innerHTML, store: e.store.cb_batchkw,
    auto: e.cur.results[4] };

  // 하나도 못 받음
  e = env(async () => { throw new TypeError('Failed to fetch'); });
  e.el('batchBody');
  await e.runBatch();
  out.none = { toast: e.toasts[e.toasts.length - 1], btn: e.el('batchBtn').disabled };

  // C43: 대화 모델 키 없음(503 MODEL_NOT_CONFIGURED) — 「잠시 뒤 다시」 대신 설정을 요청하라고 적는다
  const NC = { ok: false, error: '대화 모델이 설정되지 않아 지금은 봇 답을 만들 수 없습니다. 운영 관리자에게 대화 모델 설정을 요청해 주세요.', code: 'MODEL_NOT_CONFIGURED', status: 503 };
  e = env(async () => ({ ok: false, status: 503, json: async () => NC }));
  e.el('batchBody');
  await e.runBatch();
  out.not_configured = { toast: e.toasts[e.toasts.length - 1], body: e.el('batchBody').innerHTML };
  // 키 없음과 끊김이 섞이면 예전처럼 다시 실행하라고 한다
  let q = 0;
  e = env(async () => { q++; if (q === 1) throw new TypeError('Failed to fetch'); return { ok: false, status: 503, json: async () => NC }; });
  e.el('batchBody');
  await e.runBatch();
  out.not_configured_mixed = { toast: e.toasts[e.toasts.length - 1], body: e.el('batchBody').innerHTML };
  // 일부는 통과, 나머지는 키 없음
  q = 0;
  e = env(async () => { q++; if (q === 1) return okJ({ reply: ALL }); return { ok: false, status: 503, json: async () => NC }; });
  e.el('batchBody');
  await e.runBatch();
  out.not_configured_part = { toast: e.toasts[e.toasts.length - 1] };

  // 200 인데 JSON 아닌 답
  e = env(async () => ({ ok: true, status: 200, json: async () => { throw new SyntaxError('x'); } }));
  e.el('batchBody');
  await e.runBatch();
  out.not_json_200 = e.cur.results.map((r) => r.err);

  // 실행 중에 또 누름(검증+배치 포함): 두 번째는 시작하지 않고, 끝나면 다시 된다
  let release;
  const gate = new Promise((r) => { release = r; });
  e = env(async () => { await gate; return okJ({ reply: ALL }); });
  e.el('batchBody');
  const first = e.runBatch();
  await e.runBatch();
  const busyToast = e.toasts[e.toasts.length - 1];
  release();
  await first;
  const callsAfter = e.F.calls;
  await e.runBatch();
  out.overlap = { busyToast, callsAfter, callsAgain: e.F.calls, last: e.toasts[e.toasts.length - 1], rows: e.cur.results.length };

  // 도중 멈춤: 세 번째 답을 읽다가 예외 — 「…n건 남음」으로 남지 않고 단추가 돌아온다
  let n = 0;
  e = env(async () => { n++; if (n === 3) return okJ({ get reply() { throw new Error('boom'); } }); return okJ({ reply: ALL }); });
  e.el('batchBody');
  await e.runBatch();
  out.stopped = { body: e.el('batchBody').innerHTML, toast: e.toasts[e.toasts.length - 1], btn: e.el('batchBtn').disabled, again: null };
  n = 100;
  await e.runBatch();
  out.stopped.again = e.toasts[e.toasts.length - 1];

  // C21 batchCsv 수식 막기: 봇 답이 =, +, -, @, 탭, CR 로 시작하면 앞에 ' 를 붙인다. 순수 숫자는 그대로
  const REPLIES = ['=HYPERLINK("http://x","a")', '-5', '@SUM(A1)', '\t=cmd', '-3.2%'];
  let k = 0;
  e = env(async () => okJ({ reply: REPLIES[k++ % REPLIES.length] }));
  e.el('batchBody');
  await e.runBatch();
  e.batchCsv();
  out.csv_guard = { csv: e.files[0].blob.text, name: e.files[0].name };

  // C21 tableCsv: 화면 표를 내보낼 때도 같은 막기. 숨긴 행 제외, 쉼표·따옴표, BOM 은 그대로
  const tcode = cut('function _csvGuard', '\nfunction batchCsv') + cut('function tableCsv', '/* 내보낼 표');
  const tpre = `
const LANG='ko';const toasts=[];function toast(t){toasts.push(t);}
const files=[];class Blob{constructor(p){this.text=p.join('');}}
const URL={createObjectURL(b){files.push({blob:b});return 'blob:x';},revokeObjectURL(){}};
function _expName(n,skip){return n+(skip?'_filtered':'');}
const document={createElement(){return {click(){files[files.length-1].name=this.download;}};}};`;
  const t = new Function(tpre + tcode + '\nreturn {tableCsv,_csvGuard,files,toasts};')();
  const row = (cells, extra) => Object.assign({ cells: cells.map((x) => ({ textContent: x })), style: { display: '' }, getAttribute() { return null; } }, extra || {});
  const table = { rows: [
    row(['이름', '증감', '메모']),
    row(['=1+1', '-3.2%', '+cmd|calc']),
    row(['@SUM(A1)', '-5', 'a,b "q"']),
    row(['-x', '1,234', '- 앞 빈칸']),
    row(['숨김=1', '1', '2'], { style: { display: 'none' } }),
    row(['결과 없음'], { getAttribute(a) { return a === 'data-tf-empty' ? '1' : null; } }),
  ] };
  t.tableCsv(table, 'calls');
  out.table_csv = { csv: t.files[0].blob.text, name: t.files[0].name, toast: t.toasts[t.toasts.length - 1] };
  out.guard = ['=a', '+a', '-a', '@a', '\ta', '\ra', '-5', '-3.2%', '+3', '1,234', '-', '', null, '안녕', '=', "'=a",
    // C21 다시 봄: 「-」 한 글자만 그대로, 줄표 두 개나 뒤에 글이 붙으면 막기
    '--', '-=1', '+', ' -', '- '].map((x) => t._csvGuard(x));

  // 한국 날짜: UTC 2026-12-28 20:00 은 한국 12-29 05:00
  const now = Date.now;
  Date.now = () => Date.UTC(2026, 11, 28, 20, 0, 0);
  out.kst_early = e._kstDate();
  Date.now = () => Date.UTC(2026, 11, 28, 14, 59, 0);
  out.kst_late = e._kstDate();
  Date.now = now;
  process.stdout.write(JSON.stringify(out));
})().catch((err) => { process.stderr.write(String(err && err.stack || err)); process.exit(1); });
