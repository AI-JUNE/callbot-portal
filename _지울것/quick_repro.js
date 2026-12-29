// 재현: 통화 중(실시간 정밀 인식) 빠른 답변 단추를 누르면 돌던 녹음이 멈추지 않고, 답 뒤 새 녹음과 함께 두 개가 돈다.
'use strict';
const fs = require('fs');
const path = require('path');
const h = fs.readFileSync(path.join(__dirname, '..', 'public', 'admin.html'), 'utf8');
function slice(from, to) { const a = h.indexOf(from), b = h.indexOf(to, a); return h.slice(a, b) + '\n'; }
const code = slice('async function send(', 'function _koVoice') + slice('function listen(){', 'var tpKeyBuf') + slice('/* ===== VAD 실시간 정밀 인식', '/* ===== SLA 준수 모니터');
const prelude = `
const LANG='ko';let callActive=false,voiceFails=0,chatBusy=false,recog=null,finalText='',lastInterim='',barsId=0,totIn=0,totOut=0;
const els={};function $(s){return els[s]=els[s]||{remove:function(){},textContent:'',value:'',style:{}};}const BUDGET=1000;
function addC(r,t){}
var document={getElementById:function(){return {checked:true};}};
var window={MediaRecorder:S.MR,AudioContext:S.AC};
var navigator={mediaDevices:{getUserMedia:function(){return Promise.resolve({getTracks:function(){return [];}});}}};
var MediaRecorder=S.MR,FileReader=S.FR,Blob=S.Blob,performance={now:function(){return S.now;}};
function requestAnimationFrame(f){S.rafs.push(f);return S.rafs.length;}
function cancelAnimationFrame(){}
var fetch=function(u,o){S.sttPosts++;return new Promise(function(){});};
async function api(t){S.apiCalls.push(t);return new Promise(function(res,rej){S.apiQ.push({res:res,rej:rej});});}
function speak(t,cb){S.speakCb=cb;}
function addTr(){}function setOrb(){}function toast(){}
function tpLog(){}function tpPathRender(){}function won(){return 0;}function normSTT(t){return (t||'').trim();}
function animBars(){}function setBars(){}function sttUnmeasured(){}function endCall(){callActive=false;}
`;
const after = `return {quickSay:quickSay,rec:recordUtterance,start:function(){callActive=true;callSeq++;}};`;
const tick = () => new Promise(r => setImmediate(r));
function frames(S) { const fs = S.rafs; S.rafs = []; fs.forEach(f => f()); }
(async () => {
  const S = { now: 0, rafs: [], sttPosts: 0, apiCalls: [], apiQ: [], recs: [], speakCb: null };
  S.MR = function () { const me = this; me.state = 'inactive'; me.mimeType = 'audio/webm'; S.recs.push(me);
    me.start = function () { me.state = 'recording'; };
    me.stop = function () { me.state = 'inactive'; if (me.onstop) me.onstop(); }; };
  S.MR.isTypeSupported = function () { return true; };
  S.AC = function () { this.state = 'running'; this.createMediaStreamSource = function () { return { connect() {}, disconnect() {} }; };
    this.createAnalyser = function () { return { fftSize: 512, getByteTimeDomainData: function (b) { b.fill(S.loud ? 250 : 128); } }; }; };
  S.FR = function () { const me = this; me.readAsDataURL = function () { me.result = 'data:a;base64,QUJD'; Promise.resolve().then(() => me.onloadend()); }; };
  S.Blob = function () {};
  const f = new Function('S', prelude + code + after)(S);
  f.start(); await f.rec(); frames(S);
  f.quickSay('네');
  const active = () => S.recs.filter(r => r.state === 'recording').length;
  console.log('빠른 답변 직후 돌고 있는 녹음:', active());
  S.apiQ[0].res({ reply: '확인했습니다' }); await tick(); await tick(); S.speakCb(); await tick(); await tick();
  console.log('답을 다 읽은 뒤 돌고 있는 녹음:', active(), '(1 이어야 함)');
  S.loud = true; S.now = 100; frames(S); S.loud = false; S.now = 1500; frames(S); await tick(); await tick(); await tick();
  console.log('손님이 한 번 말한 뒤 서버 인식 요청 수:', S.sttPosts, '(1 이어야 함)');
})();
