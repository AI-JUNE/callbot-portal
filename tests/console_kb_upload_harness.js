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
const reads=[];
const _X={read(data,o){reads.push(o&&o.type);if(o&&o.type==='string'){S.texts.push(data);return {SheetNames:['s'],Sheets:{s:{rows:data.split(/\\r?\\n/).filter(Boolean).map((l)=>l.split(','))}}};}
  if(data==='BROKEN')throw new Error('Unsupported file');if(data==='NOSHEET')return {SheetNames:[],Sheets:{}};return {SheetNames:['s'],Sheets:{s:{rows:S.rows[data]}}};},
  utils:{sheet_to_json(ws){return ws.rows;}}};
class FileReader{readAsBinaryString(f){this.how='binary';setTimeout(()=>{if(f.fail)this.onerror&&this.onerror(new Error('x'));else this.onload({target:{result:f.data}});},0);}
  readAsArrayBuffer(f){this.how='buffer';setTimeout(()=>{const b=f.bytes;this.onload({target:{result:b.buffer.slice(b.byteOffset,b.byteOffset+b.byteLength)}});},0);}}
`;
const tail = `
return {kbImport,ensureXLSX,KB,toasts,scripts,reads,get filtered(){return filtered;},setX(v){XLSX=v;},X:_X};`;

function env(rows) {
  const S = { rows, texts: [] };
  const e = new Function('S', prelude + code + tail)(S);
  e.S = S;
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
    // C22 다시 봄: 객체 기본 이름과 같은 질문도 빠지지 않는다
    protoq: [['constructor', '답1'], ['toString', '답2'], ['__proto__', '답3'], ['hasOwnProperty', '답4']],
  };
  let e = env(rows);
  e.setX(e.X);
  const ie = ev({ data: 'normal' });
  await e.kbImport(ie);
  out.normal = { kb: e.KB.slice(), toast: e.toasts[e.toasts.length - 1], filtered: e.filtered, inputCleared: ie.target.value };
  await e.kbImport(ev({ data: 'normal' }));
  out.again = { kbLen: e.KB.length, toast: e.toasts[e.toasts.length - 1] };

  for (const k of ['noheader', 'headeronly', 'empty', 'allbad', 'BROKEN', 'NOSHEET', 'protoq']) {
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
  // C22 CSV 글자 풀기: 엑셀 기본 한글 CSV(CP949), BOM 없는 UTF-8, BOM 있는 UTF-8, UTF-16(유니코드 텍스트)
  const TEXT = '질문,답변\r\n환불 기간,받은 날부터 7일 안에 신청할 수 있습니다.\r\n똠방각하 뷁,확장 한글 쀏\r\n';
  const CP949 = 'c1fab9ae2cb4e4baaf0d0ac8afbad220b1e2b0a32cb9dec0ba20b3afbacec5cd2037c0cf20bec8bfa120bdc5c3bbc7d220bcf620c0d6bdc0b4cfb4d92e0d0a8c63b9e6b0a2c7cf2094ee2cc8aec0e520c7d1b1db2097cf0d0a';
  const UTF16 = 'fffec8c938bb2c00f5b2c0bc0d000a0058d688bd200030ae04ac2c001bbc40c72000a0b080bd30d1200037007cc7200048c5d0c52000e0c2adcc60d5200018c2200088c7b5c2c8b2e4b22e000d000a0020b629bc01ac58d52000c1bd2c0055d6a5c720005cd500ae20000fc00d000a00';
  const files = {
    cp949: { name: 'kb.csv', bytes: Buffer.from(CP949, 'hex') },
    utf8: { name: 'kb.csv', bytes: Buffer.from(TEXT, 'utf8') },
    utf8bom: { name: 'KB.CSV', bytes: Buffer.concat([Buffer.from([0xef, 0xbb, 0xbf]), Buffer.from(TEXT, 'utf8')]) },
    utf16: { name: 'kb.txt', bytes: Buffer.from(UTF16, 'hex') },
    texttype: { name: 'kb', type: 'text/csv', bytes: Buffer.from(CP949, 'hex') },
  };
  out.text = {};
  for (const k of Object.keys(files)) {
    e = env(rows);
    e.setX(e.X);
    await e.kbImport(ev(files[k]));
    out.text[k] = { decoded: e.S.texts[0], kb: e.KB.slice(0, 2), toast: e.toasts[e.toasts.length - 1], reads: e.reads.slice() };
  }
  // 엑셀 파일은 예전처럼 바이너리로 읽는다
  e = env(rows);
  e.setX(e.X);
  await e.kbImport(ev({ name: 'kb.xlsx', data: 'normal' }));
  out.text.xlsx = { reads: e.reads.slice(), kbLen: e.KB.length };
  out.text.expect = TEXT;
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
