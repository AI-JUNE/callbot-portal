// C51 재현: 서버 음성 인식이 이어서 실패할 때(예: 502) 말할 때마다 다시 녹음만 하는지
const fs = require('fs');
const h = fs.readFileSync(process.argv[2] || 'public/admin.html', 'utf8');
const a = h.indexOf('/* C43 다시 봄: VAD');
const b = h.indexOf('async function recordUtterance', a);
const code = h.slice(a, b);
const S = { ended: 0, tr: [], toasts: [], rerecord: 0, listen: 0 };
const pre = `const LANG='ko';let callActive=true,voiceFails=0;var window={webkitSpeechRecognition:function(){}};
function normSTT(t){return (t||'').trim();}function endCall(){S.ended++;callActive=false;}
function addTr(r,t){S.tr.push(t);}function setOrb(){}function toast(t){S.toasts.push(t);}
function voiceTurn(t){}function recordUtterance(){S.rerecord++;}function listen(){S.listen++;}`;
const f = new Function('S', pre + code + '\nreturn _sttLoopDone;')(S);
const err = { ok: false, error: '외부 서비스 응답에 실패했습니다.', code: 'UPSTREAM_ERROR', status: 502 };
for (let i = 0; i < 5; i++) f(err);
console.log(JSON.stringify(S));
