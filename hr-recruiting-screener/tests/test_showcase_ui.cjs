// Run the actual client without a browser, deployment or model access.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const code = fs.readFileSync(require.resolve('../showcase/app.js'), 'utf8');
const catalog = require('../showcase/catalog.json');
const jobs = fs.readFileSync(require.resolve('../showcase/jobs.js'), 'utf8');
const ticket = 'a'.repeat(64);
const selection = {role:0,skills:[0,2]};
const done = {state:'done',result:{
  source:'cli', checks:[], stages:['peer_review','compose_card'], rounds:0,
  notes:['codex','claude_code','codex','codex','claude_code'].map((model,i)=>({
    model,seat:['implementation','fit','reliability','terms','collaboration'][i],team:i<3?'tech':'hr',reason:'<test>'
  })), questions:['a','b','c']
}};

done.result.panel=[
  ...done.result.notes.map(({team,model,seat})=>({team,model,seat,steps:['opinion','response']})),
  {team:'supervisor',model:'claude_code',seat:'chair',steps:['interview_questions']}
];

async function client(replies){
  const requests = [], checks = [0,1,2].map(value=>({value:String(value)}));
  const elements = {};
  const root = {focus(){},querySelector(){return {}},querySelectorAll(){return checks}};
  const context = vm.createContext({
    fetch:async (path,options)=>{
      if(path==='/catalog.json')return {json:async()=>catalog};
      if(path==='/api/live'&&!options.body)return {ok:true,json:async()=>({ready:true})};
      requests.push({path,body:JSON.parse(options.body)});
      const reply = replies.shift();
      if(typeof reply==='number')return {ok:false,status:reply};
      if(!reply)throw Error('unexpected request');
      return {ok:true,json:async()=>reply};
    },
    document:{
      querySelector:()=>root,createElement:()=>({}),
      getElementById:id=>elements[id]??={append(){},scrollIntoView(){}}
    },
    window:{scrollTo(){}},location:{hash:'#home'},addEventListener(){},
    AbortSignal,setTimeout:callback=>callback(),selection
  });
  vm.runInContext(jobs+'\n'+code,context);
  await new Promise(resolve=>setImmediate(resolve));
  await vm.runInContext('run(0,selection,epoch)',context);
  assert.ok(requests.every(r=>r.path==='/api/live'));
  return {root,checks,requests,elements};
}

test('503 while polling retries the same ticket, then renders the result',async()=>{
  const {requests,root}=await client([{ticket},503,502,done]);
  assert.deepEqual(requests.map(r=>r.body),[selection,{ticket},{ticket},{ticket}]);
  assert.match(root.innerHTML,/교차 검토 결과/);
  assert.match(root.innerHTML,/&lt;test&gt;/);
});

test('manual status check after interrupted polling never resubmits',async()=>{
  const {requests,root,elements}=await client([{ticket},503,503,503,done]);
  assert.match(root.innerHTML,/진행 상태 다시 확인/);
  await elements.retry.onclick();
  assert.deepEqual(requests.map(r=>r.body),[selection,{ticket},{ticket},{ticket},{ticket}]);
  assert.match(root.innerHTML,/교차 검토 결과/);
});

for(const [reason,replies] of [
  ['submission outage',[503]], ['failed evaluation',[{ticket},{state:'failed'}]],
  ['rate limit',[429]], ['expired ticket',[{ticket},404]]
]){
  test(reason+' returns to the checked form without sending a new application',async()=>{
    const expected=replies.length;
    const {requests,root,checks,elements}=await client(replies);
    assert.match(root.innerHTML,/직무로 돌아가기/);
    assert.doesNotMatch(root.innerHTML,/교차 검토 결과/);
    elements.retry.onclick();
    assert.equal(requests.length,expected);
    assert.deepEqual(checks.map(x=>x.checked),[true,false,true]);
    assert.match(root.innerHTML,/전송할 직무 항목/);
  });
}

test('no completed review for an absent or duplicate role',async()=>{
 for(const issue of ['absent','duplicate','unfinished']){
  const copy=structuredClone(done);
  if(issue==='absent')copy.result.panel.pop();
  if(issue==='duplicate')copy.result.panel[1]=copy.result.panel[0];
  if(issue==='unfinished')copy.result.panel[5].steps=[];
  const {root}=await client([{ticket},copy]);
  assert.match(root.innerHTML,/결과를 표시할 수 없습니다/);
  assert.doesNotMatch(root.innerHTML,/교차 검토 결과/);
 }
});

test('limits visible on home and per-role form',()=>{
 const context=vm.createContext({document:{querySelector:()=>({})},fetch:()=>new Promise(()=>{})});
 vm.runInContext(jobs+'\n'+code,context);
 const html=vm.runInContext('limits()',context);
 for(const text of ['동일 IP 10분당 1건','시간당 최대 6건','처리 1건','대기 1건','15분','5MB','20쪽','8 ~ 180자']){
  assert.ok(html.includes(text),text);
 }
 assert.equal(code.split('${limits()}').length-1,2);
});

test('browser selection never sends an identity line as a skills match',()=>{
 const resume=require('../showcase/resume.js');
 const report=resume.inspect(['연락처 010-0000-1111 API 운영\n문의 user@example.org API 설계','재고 동기화 API를 설계하고 운영했다'],0);
 assert.deepEqual(report.found,[[2],[2],[]]);
 assert.deepEqual(report.rows,[{page:2,text:'재고 동기화 API를 설계하고 운영했다'}]);
 assert.equal(resume.validate(report.rows),'');
 assert.ok(resume.validate([...report.rows,...report.rows]));
 assert.ok(resume.validate([{page:1,text:'본인 연락처 010-0000-1111'}]));
});

test('join wrapped lines without crossing bullets, private lines or pages',()=>{
 const r=require('../showcase/resume.js');
 const {rows}=r.inspect(['재고 API를 개발한 뒤\n장애 복구 시간을 측정했습니다.\n배차 API를\n- 통관 API를 개발했습니다.\n테스트를 구현한 뒤\n연락처 010-1111-2222\n배차 API를','마무리했습니다.'],0);
 assert.ok(rows.some(x=>x.text==='재고 API를 개발한 뒤 장애 복구 시간을 측정했습니다.'));
 assert.ok(!rows.some(x=>/010|마무리|를 - 통관/.test(x.text)));
 const long='프로젝트를 운영했습니다. '.repeat(20).trim();
 assert.equal(r.inspect([long],0).rows[0].text,long);
});

async function form(online){
 const elements={};
 const root={focus(){},querySelectorAll(){return []}};
 const context=vm.createContext({
    fetch: async path=>({ok:online,json:async()=>path==='/catalog.json'?catalog:{ready:online}}),
    document:{querySelector:()=>root,createElement:()=>({}),
     getElementById:id=>elements[id]??={value:'지원한 직무의 API를 설계했습니다.',append(){}}},
    window:{scrollTo(){}},location:{hash:'#home'},addEventListener(){},AbortSignal,
    rows:Array.from({length:6},(_,i)=>({text:'검토 대상 문장 번호 '+i,page:1}))
 });
 vm.runInContext(jobs+'\n'+code,context);
 await new Promise(resolve=>setImmediate(resolve));
 vm.runInContext('apply(0,++epoch,[],rows)',context);
 await new Promise(resolve=>setImmediate(resolve));
 return elements;
}
test('offline hides the selectors and does not put excerpts into the DOM',async()=>{
 const el=await form(false);
 assert.equal(el.evidence.hidden,true);
 assert.equal(el.passages.innerHTML,'');
 assert.equal(el.startLive.hidden,true);
 assert.equal(el.offline.hidden,false);
});
test('three selections disable the rest immediately, editing clears consent',async()=>{
 const el=await form(true);
 assert.equal(el.evidence.hidden,false);
 assert.ok(el.select0.checked&&el.select1.checked&&el.select2.checked);
 for(let i=3;i<6;i++)assert.equal(el['select'+i].disabled,true);
 el.select3.checked=true;
 el.select3.onchange();
 assert.equal(el.select3.checked,false);
 el.select2.checked=false;
 el.select2.onchange();
 assert.equal(el.select3.disabled,false);
 el.select3.checked=true;
 el.select3.onchange();
 assert.equal(el.select2.disabled,true);
 assert.match(el.selectionCount.textContent,/3 \/ 3/);
 el.consent.checked=true;
 el.line3.oninput();
 assert.equal(el.consent.checked,false);
 el.clear.onclick();
 assert.equal(el.evidence.hidden,true);
 assert.equal(el.passages.innerHTML,'');
});
