// C43 다시 봄: 콘솔 음성 통화(VAD 녹음)의 /api/stt 답 처리(admin.html 의 _sttLoopDone)를 가짜 답으로 돌린다.
// 사용: node tests/console_stt_loop_harness.js <admin.html 경로>  → 결과 JSON 한 줄
'use strict';
const fs = require('fs');
const h = fs.readFileSync(process.argv[2], 'utf8');
function cut(from, to) {
  const a = h.indexOf(from);
  const b = h.indexOf(to, a + from.length);
  if (a < 0 || b < 0) throw new Error('찾지 못함: ' + from);
  return h.slice(a, b) + '\n';
}
const code = cut('/* C43 다시 봄: VAD', 'async function recordUtterance');
// C52: 끊긴 통화의 결과는 버린 뒤 넘긴다(.then(function(d){if(!callActive||seq!==callSeq)return;_sttLoopDone(d);}))
// 빠른 답변으로 끊은 듣기의 결과도 버린다(||lsn!==lsnSeq)
if (!/\.then\(_sttLoopDone\)|\.then\(function\(d\)\{if\(!callActive\|\|seq!==callSeq(\|\|lsn!==lsnSeq)?\)return;_sttLoopDone\(d\);\}\)/.test(h)) throw new Error('recordUtterance 가 _sttLoopDone 을 쓰지 않음');

const prelude = `
const LANG='ko';let callActive=S.active,voiceFails=1;var callSeq=0,lsnSeq=0;
function normSTT(t){return (t||'').trim();}
function endCall(){S.ended++;callActive=false;}
function addTr(r,t){S.tr.push(t);}
function setOrb(a,b,c,d){S.orb=[a,b,c,d];}
function toast(t){S.toasts.push(t);}
function voiceTurn(t){S.turns.push(t);}
function recordUtterance(){S.rerecord++;}
`;
function run(d, active) {
  const S = { active: active !== false, ended: 0, tr: [], orb: null, toasts: [], turns: [], rerecord: 0 };
  new Function('S', prelude + code + '\nreturn _sttLoopDone;')(S)(d);
  delete S.active;
  return S;
}
const NC = { ok: false, error: '대화 모델이 설정되지 않아 지금은 봇 답을 만들 수 없습니다. 운영 관리자에게 대화 모델 설정을 요청해 주세요.', code: 'MODEL_NOT_CONFIGURED', status: 503 };
const out = {
  not_configured: run(NC),
  not_configured_no_text: run({ ok: false, code: 'MODEL_NOT_CONFIGURED' }),
  other_error: run({ ok: false, error: '일시적인 오류가 발생했습니다.', code: 'INTERNAL_ERROR' }),
  text: run({ text: ' 환불해 주세요 ' }),
  empty: run({ text: '' }),
  null_body: run(null),
  after_hangup: run({ text: '' }, false),
};
process.stdout.write(JSON.stringify(out));
