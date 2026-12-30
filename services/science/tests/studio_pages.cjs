const {test} = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const source = require('node:fs').readFileSync(require('node:path').join(__dirname,'../dynamis_science/lab/studio/research.js'),'utf8');

function ledger() {
  const pending=[], errors=[];
  const handlers = vm.runInNewContext([
    "let digest, sql, V, name, col, recordingView, port, answer;",
    source.slice(source.indexOf('const RH ='),source.indexOf('const row = i =>')),
    '({open,want,state:()=>({V,digest,pages})})'
  ].join('\n'), {post:({request})=>new Promise((resolve,reject)=>pending.push({request,resolve,reject})),
    fill(){},tell:m=>errors.push(m)});
  const deliver = (i,sheet=pending[i].request.sheet) => pending[i].resolve({
    sheet,columns:{y:{}},head:[[sheet]],name:sheet,found:4000
  });
  return {...handlers,pending,deliver,errors};
}

test('failed, mismatched and superseded opens cannot relabel a previous sheet', async()=>{
  const {open,state,pending,deliver}=ledger();
  const start=open('A'); deliver(0); await start;
  const failed=open('B'); pending[1].reject(Error('withdrawn')); await assert.rejects(failed,/withdrawn/);
  const wrong=open('B'); deliver(2,'A'); await assert.rejects(wrong,/revision/);
  assert.equal(state().digest,'A'); assert.equal(state().V.sheet,'A');
  const slow=open('B'), fast=open('C'); deliver(4); await fast;
  deliver(3); await assert.rejects(slow,/Another sheet/);
  assert.equal(state().digest,'C'); assert.equal(state().V.sheet,'C');
});

test('late pages cannot replace new pages or discard them on failure and loaded cache is bounded',async()=>{
  const {open,want,state,pending,deliver,errors}=ledger();
  const a=open('A');deliver(0);await a;
  const past=want(1), old=want(2), b=open('B');deliver(3);await b;
  for(let i=1;i<15;i++){
    const task=want(i);
    const j=pending.length-1;
    assert.equal(pending[j].request.limit,200);
    assert.equal(pending[j].request.offset,i*200);
    deliver(j); await task;
    if(i===2){
      deliver(1); await past;
      pending[2].reject(Error('old')); await old;
      assert.equal(state().pages.get(1).sheet,'B');assert.equal(state().pages.get(2).sheet,'B');
    }
    assert.ok(state().pages.size<=8);
  }
  assert.deepEqual(errors,[]);
  const wrong=want(15); deliver(pending.length-1,'A'); await wrong;
  assert.equal(state().pages.has(15),false);assert.match(errors[0],/open sheet/);
});

test('complete Studio scripts parse together in the shared page scope', () => {
  const root = require('node:path').join(__dirname,'../dynamis_science/lab/studio');
  const read = name => require('node:fs').readFileSync(require('node:path').join(root,name),'utf8');
  const files = [...read('index.html').matchAll(/<script src="([\w.-]+\.js)"/g)].map(m=>m[1]);
  assert.ok(files.includes('research.js') && files.includes('studio.js'));
  new vm.Script(files.map(file=>file==='data.js' ? 'const DATA=null, START={};' : read(file)).join('\n;\n'));
});

test('initialization and review block competing routes but leave cancellation available', () => {
  const attributes = new Map();
  const rail = {setAttribute:(k,v)=>attributes.set(k,v), removeAttribute:k=>attributes.delete(k),
    getAttribute:k=>attributes.get(k)};
  const {holdNavigation,blockCompetingLaunch} = vm.runInNewContext(
    source.slice(source.indexOf('function holdNavigation('),source.indexOf("document.addEventListener('click', blockCompetingLaunch")) +
    '({holdNavigation,blockCompetingLaunch})', {document:{getElementById:id=>id==='rail' && rail}});
  const blocked = field => {
    let prevented=false,stopped=false;
    blockCompetingLaunch({target:{closest:q=>q.split(',').includes(field)},
      preventDefault(){prevented=true},stopImmediatePropagation(){stopped=true}});
    return prevented && stopped;
  };
  holdNavigation(true);
  assert.ok(blocked('[data-go]') && blocked('[data-at]'));
  assert.equal(blocked('[data-stop-review]'),false);
  holdNavigation(false);
  assert.equal(blocked('[data-go]'),false);
});

test('equal plan explanation requires identical applied rules and exact zero contrast', () => {
  const engine = require('node:fs').readFileSync(require('node:path').join(__dirname,'../dynamis_science/lab/studio/engine.js'),'utf8');
  const same = vm.runInNewContext(engine.slice(engine.indexOf('function sameScenario('),engine.indexOf('function compare(o)'))+'sameScenario');
  const a = {name:'A',plan:{volume:1,days:{}}}, b = {...a,name:'B'};
  const zero = {mean:0,low:0,high:0};
  assert.ok(same(a,b,zero));
  assert.equal(same(a,{...b,plan:{volume:1,days:{1:.7}}},zero),false);
  assert.equal(same(a,{rules:[{who:{athletes:['A']},plan:b.plan}]},zero),false);
  assert.equal(same(a,b,{...zero,high:Number.EPSILON}),false);
  assert.equal(same(a,b,{mean:0,low:-1,high:1}),false);
});

test('variable summary separates unknown missing counts from zero and prevents stale histogram reuse', () => {
  const render = vm.runInNewContext(source.slice(source.indexOf('function identityField('),source.indexOf('function column(q)'))+'variableSummary',{esc:String,show:String});
  const q = {type:'integer',role:'subject',mean:12,name:'id',distinct:10};
  const sheet = {sheet:'new',rows:10,distribution:{sheet:'old',column:'id',bins:[[1,3,5]]}};
  assert.match(render(q,sheet),/missing unknown/);
  assert.doesNotMatch(render(q,sheet),/Mean|tbody/);
  assert.match(render({...q,missing:0},sheet),/Present 10, missing 0 \(0.0%\)/);
  assert.match(render({...q,missing:5},{...sheet,rows:100}),/Present 95, missing 5 \(5.0%\)/);
});

test('Boolean filters send exact user entries for validation including unknown values', () => {
  const read = vm.runInNewContext(source.slice(source.indexOf('function read(el)'),source.indexOf('const variants ='))+'read',{V:{columns:{flag:{type:'boolean'}}}});
  const field=(f,kind,value)=>({dataset:{f,kind},querySelector:()=>({value})});
  const result = read({querySelectorAll:()=>[field('column','text','flag'),field('op','text','in'),field('value','value','0, false, unknown')]});
  assert.deepEqual(Array.from(result.value),['0','false','unknown']);
});

test('per-exposure phase edits preserve assignments and refuse duplicate or broken lines', () => {
  const {assignments,assignmentText} = vm.runInNewContext(source.slice(source.indexOf('function assignmentText('),source.indexOf("document.addEventListener('submit', event =>"))+'({assignments,assignmentText})');
  const mapping={'running = 1':'110','Name "A"':'left=right',other:' x ',empty:''};
  assert.deepEqual({...assignments(assignmentText(mapping))},mapping);
  assert.deepEqual({...assignments('minutes = 120')},{minutes:'120'});
  for (const invalid of ['missing value','a=1\na=2','a=','  = value']) assert.throws(()=>assignments(invalid));
});
