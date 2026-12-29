// C44 홈 상태 배너가 /api/health 의 config.google_key_present 를 보는지 — 가짜 응답으로 돌린다(서버, 모델 호출 없음).
// 사용: node tests/console_health_cfg_harness.js <admin.html 경로>  → 결과 JSON 한 줄
'use strict';
const fs = require('fs');
const h = fs.readFileSync(process.argv[2], 'utf8');
function cut(from, to) {
  const a = h.indexOf(from);
  const b = h.indexOf(to, a + from.length);
  if (a < 0 || b < 0) throw new Error('찾지 못함: ' + from);
  return h.slice(a, b) + '\n';
}
const code = cut('/* C44:', 'function renderMonGauge');
const nav = h.indexOf("if(v==='home'){renderSparks();renderHealth();renderCKpi();if(typeof _healthCfgLoad==='function')_healthCfgLoad();}") >= 0;

const prelude = `
const fetch=(...a)=>F.impl(...a);
const DAYS=[{sys:[3,0,4,0,5,0],inRes:[50,20],inTot:100}];
const el={innerHTML:''};
const document={getElementById(id){return id==='healthBanner'?el:null;}};
`;
const tail = `
return {_healthCfgLoad,renderHealth,el,get cfg(){return _hcfg;}};`;

function env(impl) {
  const F = { calls: 0, urls: [] };
  F.impl = async (u, o) => { F.calls++; F.urls.push([u, o && o.cache]); return impl(u, o); };
  const e = new Function('F', prelude + code + tail)(F);
  e.F = F;
  return e;
}
const flush = () => new Promise((r) => setTimeout(r, 0));
const okJ = (j) => ({ ok: true, status: 200, json: async () => j });
const health = (present) => ({ ok: true, service: 'callbot-portal', status: 'ok', config: { google_key_present: present } });
const LINE = '대화 모델이 설정되지 않아 테스트 통화와 AI 분석이 동작하지 않습니다';

async function run(impl, times) {
  const e = env(impl);
  e.renderHealth();
  for (let i = 0; i < (times || 1); i++) { e._healthCfgLoad(); await flush(); await flush(); }
  e.renderHealth(); // 주기 갱신(틱)으로 다시 그려도 남는지
  return { has: e.el.innerHTML.includes(LINE), count: e.el.innerHTML.split(LINE).length - 1,
    pills: (e.el.innerHTML.match(/class="hpill /g) || []).length, calls: e.F.calls, urls: e.F.urls, state: e.cfg.state };
}

(async () => {
  const out = { nav };
  out.absent = await run(async () => okJ(health(false)), 3);
  out.present = await run(async () => okJ(health(true)), 3);
  out.missing_value = await run(async () => okJ({ ok: true, config: {} }));
  out.string_false = await run(async () => okJ({ ok: true, config: { google_key_present: 'false' } }));
  out.no_config = await run(async () => okJ({ ok: true }));
  out.not_ok_body = await run(async () => okJ({ ok: false, config: { google_key_present: false } }));
  out.http_500 = await run(async () => ({ ok: false, status: 500, json: async () => health(false) }));
  out.not_json = await run(async () => ({ ok: true, status: 200, json: async () => { throw new SyntaxError('x'); } }));
  out.offline = await run(async () => { throw new TypeError('Failed to fetch'); });
  out.null_body = await run(async () => okJ(null));
  out.array_body = await run(async () => okJ([health(false)]));
  // 못 읽은 뒤 다음 홈 진입에 다시 읽고, 그때 키 없음이면 알린다
  let n = 0;
  out.retry = await run(async () => { n++; if (n === 1) throw new TypeError('Failed to fetch'); return okJ(health(false)); }, 3);
  // 읽는 중에 홈에 또 들어와도 한 번만 부른다
  let release;
  const gate = new Promise((r) => { release = r; });
  const e = env(async () => { await gate; return okJ(health(false)); });
  e._healthCfgLoad(); e._healthCfgLoad(); e._healthCfgLoad();
  const during = e.F.calls;
  release(); await flush(); await flush(); await flush();
  out.overlap = { during, after: e.F.calls, has: e.el.innerHTML.includes(LINE) };
  process.stdout.write(JSON.stringify(out));
})().catch((err) => { process.stderr.write(String(err && err.stack || err)); process.exit(1); });
