// C50 재현: 고치기 전 admin.html(HEAD)에서 지식 301건으로 지식 검색
const { execFileSync } = require('child_process');
const html = execFileSync('git', ['show', 'HEAD:public/admin.html'], { encoding: 'utf8', maxBuffer: 64 * 1024 * 1024 });
const cut = (f, t) => { const a = html.indexOf(f), b = html.indexOf(t, a); return html.slice(a, b) + '\n'; };
const code = cut('function _aHas', 'async function sllmGen') + cut('async function kmsSearch', 'console.log(');
const pre = `const fetch=async(u,o)=>{const b=JSON.parse(o.body);F.len=b.kb.length;
 if(b.kb.length>20000)return {ok:false,status:400,json:async()=>({ok:false,error:'요청 형식이 올바르지 않습니다.',code:'INVALID_REQUEST',details:[{field:'kb',reason:'최대 20000자'}]})};
 return {ok:true,status:200,json:async()=>({ok:true,result:{answer:'답'}})};};
const els={};const document={getElementById:id=>(els[id]=els[id]||{value:'',innerHTML:'',classList:{add(){},remove(){}}})};
function esc(s){return String(s);}function skel(){return '';}function toast(){}const LANG='ko';
const KB=Array.from({length:301},(_,i)=>['안내 '+i,'가'.repeat(95)]);`;
const F = {};
const e = new Function('F', pre + code + 'return {kmsSearch,els};')(F);
(async () => { for (let i = 0; i < 2; i++) { e.els.kmsq = { value: '환불' }; await e.kmsSearch(); console.log(i + 1, '번째 kb 길이', F.len, e.els.kmsAns.innerHTML); } })();
