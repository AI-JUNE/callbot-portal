// C52 다시 보기 재현: 지금 판 admin.html 로 세 경우를 돌린다(가짜 브라우저).
'use strict';
const fs = require('fs');
const path = require('path');
const h = fs.readFileSync(path.join(__dirname, '..', 'public', 'admin.html'), 'utf8');
function slice(from, to) { const a = h.indexOf(from), b = h.indexOf(to, a); return h.slice(a, b) + '\n'; }
const code = slice('async function send(', 'function _koVoice') + slice('function listen(){', 'var tpKeyBuf');
const prelude = `
const LANG='ko';let callActive=false,voiceFails=0,chatBusy=false,recog=null,finalText='',lastInterim='',barsId=0,totIn=0,totOut=0;
const els={};function $(s){return els[s]=els[s]||{remove:function(){},textContent:'',value:'',style:{}};}const BUDGET=1000;
function addC(r,t){S.chat.push(r+':'+t);}
var document={getElementById:function(){return {checked:true};}};var window={};var navigator={};
async function api(t){S.apiCalls.push(t);return new Promise(function(res,rej){S.apiQ.push({res:res,rej:rej});});}
function speak(t,cb){S.speaks.push(t);S.speakCb=cb;}
function addTr(r,t,interim){if(!interim)S.tr.push(r+':'+t);}
function setOrb(a,b){S.orb=b;}function toast(t){S.toasts.push(t);}
function tpLog(){}function tpPathRender(){}function won(){return 0;}function normSTT(t){return (t||'').trim();}
function animBars(){}function setBars(){}function sttUnmeasured(){}function endCall(){callActive=false;}
function nextListen(){S.next++;}
`;
const after = `return {voiceTurn:voiceTurn,start:function(){callActive=true;callSeq++;},hang:function(){callActive=false;S.orb='통화 종료';}};`;
const tick = () => new Promise(r => setImmediate(r));
function make() { const S = { apiCalls: [], apiQ: [], speaks: [], tr: [], chat: [], toasts: [], next: 0, orb: null }; return { S, f: new Function('S', prelude + code + after)(S) }; }
(async () => {
  let m = make();
  m.f.start(); m.f.voiceTurn('환불해 주세요'); m.f.hang(); m.f.start(); m.S.orb = '듣고 있어요'; m.f.voiceTurn('배송 문의요');
  console.log('1) 버려진 말 직후:', JSON.stringify({ tr: m.S.tr, orb: m.S.orb }));
  m.S.apiQ[0].res({ reply: '주문번호를 알려 주세요' }); await tick(); await tick();
  console.log('3) 끊은 통화 답이 새 통화에:', JSON.stringify(m.S.tr));
  m = make();
  m.f.start(); m.f.voiceTurn('환불해 주세요'); m.f.hang(); m.S.apiQ[0].rej(new Error('응답이 없습니다.')); await tick(); await tick();
  console.log('2) 끊은 뒤 실패:', JSON.stringify({ tr: m.S.tr, orb: m.S.orb }));
})();
