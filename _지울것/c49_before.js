// C49 재현: 고치기 전 admin.html(HEAD)에서 이력 100개 뒤 보내기와, 서버 400 뒤 다시 보내기
const { execFileSync } = require('child_process');
const html = execFileSync('git', ['show', 'HEAD:public/admin.html'], { encoding: 'utf8', maxBuffer: 64 * 1024 * 1024 });
const cut = (f, t) => { const a = html.indexOf(f), b = html.indexOf(t, a); return html.slice(a, b) + '\n'; };
const code = cut('function chatErrText', 'function pushFeed') + cut('async function send(', 'function _koVoice');
const pre = `let messages=[],totIn=0,totOut=0,turns=0,completed=0,escalated=0,history=[],costSeries=[],curDemo='refund',callActive=false;
let chatBusy=false,chatGen=0,voiceFails=0;const RATE_IN=0,RATE_OUT=0,USD_KRW=0,BUDGET=1000;
const fetch=async(u,o)=>{const b=JSON.parse(o.body);F.calls++;F.sizes.push(b.messages.length);
 if(b.messages.length>100)return {ok:false,status:400,json:async()=>({ok:false,error:'요청 형식이 올바르지 않습니다.',code:'INVALID_REQUEST',details:[{field:'messages',reason:'최대 100개'}]})};
 return {ok:true,status:200,json:async()=>({messages:b.messages.concat([{role:'assistant',content:'',tool_calls:[{name:'lookup_order',input:{}}]},{role:'tool',name:'lookup_order',content:'{}'},{role:'assistant',content:'답'}]),reply:'답',usage:{input:1,output:1},log:[]})};};
const els={};const $=s=>(els[s]=els[s]||{textContent:'',value:'',style:{}});const said=[];function addC(r,t){said.push(t);}
function updateAssist(){return{intent:'x',emo:{}};}function pushFeed(){}function won(){return 0;}function logLines(){}function speak(){}`;
const F = { calls: 0, sizes: [] };
const e = new Function('F', pre + code + 'return {send,$,said};')(F);
(async () => {
  let firstFail = -1;
  for (let t = 1; t <= 30; t++) {
    e.$('#msg').value = '말 ' + t; await e.send();
    const l = e.said[e.said.length - 1];
    if (l.startsWith('[오류]') && firstFail < 0) { firstFail = t; console.log('처음 실패한 턴', t, l); }
  }
  console.log('보낸 수', F.calls, '마지막 안내', e.said[e.said.length - 1]);
})();
