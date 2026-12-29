// C51: 콘솔 음성 통화의 서버 인식(/api/stt)이 이어서 실패할 때 처리(admin.html 의 _sttFail, _sttPost, nextListen)를 가짜로 돌린다.
// 사용: node tests/console_stt_fail_harness.js <admin.html 경로>  → 결과 JSON 한 줄
'use strict';
const fs = require('fs');
const h = fs.readFileSync(process.argv[2], 'utf8');
const a = h.indexOf('/* ===== VAD 실시간 정밀 인식');
const b = h.indexOf('async function recordUtterance', a);
if (a < 0 || b < 0) throw new Error('VAD 구간을 찾지 못함');
const code = h.slice(a, b) + '\n';

const prelude = `
const LANG='ko';let callActive=S.active,voiceFails=1;var callSeq=0,lsnSeq=0;
var window={MediaRecorder:function(){}};if(S.sr)window.webkitSpeechRecognition=function(){};
var navigator={mediaDevices:{}};var document={getElementById:function(){return {checked:true};}};
var fetch=S.fetch;
function normSTT(t){return (t||'').trim();}
function endCall(){S.ended++;callActive=false;}
function addTr(r,t){S.tr.push(t);}
function setOrb(a,b,c,d){S.orb=[a,b,c,d];}
function toast(t){S.toasts.push(t);}
function voiceTurn(t){S.turns.push(t);}
function recordUtterance(){S.rerecord++;}
function listen(){S.listen++;}
function _heldFlush(){return false;}
`;
function make(opts) {
  const S = Object.assign({ active: true, sr: true, fetch: null, ended: 0, tr: [], orb: null, toasts: [], turns: [], rerecord: 0, listen: 0 }, opts);
  const api = new Function('S', prelude + code + '\nreturn {done:_sttLoopDone,post:_sttPost,next:nextListen,off:function(){return sttOff;},fails:function(){return sttFails;}};')(S);
  return { S, api };
}
function view(S, api) {
  const o = Object.assign({}, S);
  delete o.active; delete o.sr; delete o.fetch;
  o.sttOff = api.off(); o.sttFails = api.fails();
  return o;
}
const ERR = { ok: false, error: '외부 서비스 응답에 실패했습니다.', code: 'UPSTREAM_ERROR', status: 502 };

async function main() {
  const out = {};
  // 두 번 이어서 실패, 브라우저 인식 있음 → 이 통화는 기본 인식으로
  let m = make({});
  m.api.done(ERR); m.api.done(ERR);
  out.fallback = view(m.S, m.api);
  m.api.next();
  out.fallback_next_listen = m.S.listen;
  // 두 번 이어서 실패, 브라우저 인식 없음 → 알리고 마침
  m = make({ sr: false });
  m.api.done(ERR); m.api.done(ERR); m.api.done(ERR);
  out.no_sr = view(m.S, m.api);
  // 실패, 성공, 실패 → 이어진 실패가 아니라 넘기지 않음
  m = make({});
  m.api.done(ERR); m.api.done({ text: '환불해 주세요' }); m.api.done(ERR);
  out.reset = view(m.S, m.api);
  // 빈 인식도 성공으로 셈(말 없음은 서버 고장이 아님)
  m = make({});
  m.api.done(ERR); m.api.done({ text: '' }); m.api.done(ERR);
  out.reset_empty = view(m.S, m.api);
  // 이미 끊은 통화
  m = make({ active: false });
  m.api.done(ERR); m.api.done(ERR);
  out.after_hangup = view(m.S, m.api);
  // 글이 아닌 error
  m = make({});
  m.api.done({ error: { message: 'x' } });
  out.obj_error = view(m.S, m.api);
  // 정상 판: 다음 듣기는 녹음 인식
  m = make({});
  m.api.next();
  out.normal_next = view(m.S, m.api);
  // _sttPost: JSON 아닌 답(504), 연결 끊김, 정상 답
  let sent = null;
  m = make({ fetch: function (u, o) { sent = [u, JSON.parse(o.body)]; return Promise.resolve({ status: 504, json: function () { return Promise.reject(new SyntaxError('x')); } }); } });
  await m.api.post('QUJD', 'audio/webm');
  out.post_nonjson = view(m.S, m.api);
  out.post_sent = sent;
  m = make({ fetch: function () { return Promise.reject(new TypeError('Failed to fetch')); } });
  await m.api.post('QUJD', 'audio/webm'); await m.api.post('QUJD', 'audio/webm');
  out.post_offline = view(m.S, m.api);
  m = make({ fetch: function () { return Promise.resolve({ status: 200, json: function () { return Promise.resolve({ text: ' 네 ' }); } }); } });
  await m.api.post('QUJD', 'audio/webm');
  out.post_ok = view(m.S, m.api);
  process.stdout.write(JSON.stringify(out));
}
main().catch(function (e) { process.stderr.write(String(e && e.stack || e)); process.exit(1); });
