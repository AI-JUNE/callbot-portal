// C19 콘솔 지식 파일 올리기(admin.html 의 kbImport, _kbParse, _kbRows, ensureXLSX) — 가짜 파일 읽기와 가짜 XLSX 로 돌린다.
// 사용: node tests/console_kb_upload_harness.js <admin.html 경로>  → 결과 JSON 한 줄
'use strict';
const fs = require('fs');
const h = fs.readFileSync(process.argv[2], 'utf8');
function cut(from, to) {
  const a = h.indexOf(from);
  const b = h.indexOf(to, a + from.length);
  if (a < 0 || b < 0) throw new Error('찾지 못함: ' + from);
  return h.slice(a, b) + '\n';
}
const code = cut('/* C19 지식 파일', 'function initPWA') + cut('function ensureXLSX', '\n');

const prelude = `
const LANG='ko';
const KB=[['배송 안내','주문 뒤 2일 안에 출발합니다.']];
const toasts=[];function toast(t){toasts.push(t);}
let filtered=0;function filterKb(){filtered++;}
var _xlsxP=null;
const scripts=[];
const document={createElement(){const s={remove(){s.removed=true;}};scripts.push(s);return s;},head:{appendChild(){}}};
let XLSX;
const _X={read(data){if(data==='BROKEN')throw new Error('Unsupported file');if(data==='NOSHEET')return {SheetNames:[],Sheets:{}};return {SheetNames:['s'],Sheets:{s:{rows:S.rows[data]}}};},
  utils:{sheet_to_json(ws){return ws.rows;}}};
class FileReader{readAsBinaryString(f){setTimeout(()=>{if(f.fail)this.onerror&&this.onerror(new Error('x'));else this.onload({target:{result:f.data}});},0);}}
`;
const tail = `
return {kbImport,ensureXLSX,KB,toasts,scripts,get filtered(){return filtered;},setX(v){XLSX=v;},X:_X};`;

function env(rows) {
  const S = { rows };
  const e = new Function('S', prelude + code + tail)(S);
  return e;
}
const ev = (f) => ({ target: { files: f ? [f] : [], value: 'C:\\fakepath\\x.xlsx' } });

(async () => {
  const out = {};
  const rows = {
    normal: [['질문', '답변'], ['환불 기간', '받은 날부터 7일 안에 신청할 수 있습니다.'], ['제목 바꾸는 방법', '설정에서 바꿀 수 있습니다.'],
      ['질문이 있으면 어디로', '고객센터로 문의해 주세요.'], ['답 없는 질문', ''], ['', '질문 없는 답'], [], ['배송 안내', '중복'],
      ['환불 기간', '같은 파일 안 중복'], [123, 456], ['  여러   칸 공백  ', ' 답  ']],
    noheader: [['교환 방법', '마이페이지에서 신청합니다.'], ['질문', '이 줄은 둘째 줄이라 머리줄이 아님']],
    headeronly: [['질문', '답변']],
    empty: [],
    allbad: [['질문', '답변'], ['배송 안내', '이미 있음'], ['빈 답', null]],
  };
  let e = env(rows);
  e.setX(e.X);
  const ie = ev({ data: 'normal' });
  await e.kbImport(ie);
  out.normal = { kb: e.KB.slice(), toast: e.toasts[e.toasts.length - 1], filtered: e.filtered, inputCleared: ie.target.value };
  await e.kbImport(ev({ data: 'normal' }));
  out.again = { kbLen: e.KB.length, toast: e.toasts[e.toasts.length - 1] };

  for (const k of ['noheader', 'headeronly', 'empty', 'allbad', 'BROKEN', 'NOSHEET']) {
    e = env(rows);
    e.setX(e.X);
    await e.kbImport(ev({ data: k }));
    out[k] = { kb: e.KB.slice(), toast: e.toasts[e.toasts.length - 1], filtered: e.filtered };
  }
  e = env(rows);
  e.setX(e.X);
  await e.kbImport(ev({ fail: true }));
  out.readfail = { toast: e.toasts[e.toasts.length - 1], kbLen: e.KB.length };

  e = env(rows);
  e.setX(e.X);
  out.nofile = { r: await e.kbImport(ev(null)), toasts: e.toasts.length };

  // 라이브러리 내려받기 실패 뒤 다시 올리면 다시 받으러 간다
  e = env(rows);
  const p1 = e.kbImport(ev({ data: 'normal' }));
  e.scripts[0].onerror();
  await p1;
  const failToast = e.toasts[e.toasts.length - 1];
  const p2 = e.kbImport(ev({ data: 'normal' }));
  const tries = e.scripts.length;
  e.setX(e.X);
  e.scripts[1].onload();
  await p2;
  out.libretry = { failToast, tries, removed: !!e.scripts[0].removed, kbLen: e.KB.length, last: e.toasts[e.toasts.length - 1] };
  // 다시 봄: 목록 그리기(filterKb)는 올린 글을 이스케이프한다
  const fk = cut('/* C19 다시 봄', "$('#msg')");
  const draw = (kb, q) => new Function('KB', 'Q', `const box={innerHTML:''};const $=(s)=>s==='#kbq'?{value:Q}:box;${fk};filterKb();return box.innerHTML;`)(kb, q);
  out.draw = {
    evil: draw([['<img src=x onerror=alert(1)>', '가격 <10만원 & "할인"'], [123, null]], ''),
    none: draw([['배송', '안내']], '없는말'),
    empty: draw([], ''),
  };
  process.stdout.write(JSON.stringify(out));
})().catch((err) => { process.stderr.write(String(err && err.stack || err)); process.exit(1); });
