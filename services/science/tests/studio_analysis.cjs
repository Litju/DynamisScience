// Exercise Studio's existing card template and formatting without a graphics driver.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const read = file => fs.readFileSync(path.join(__dirname,'../dynamis_science/lab/studio',file),'utf8');
const source = read('research.js');
const observed = vm.runInNewContext([
  read('kit.js').split('\n').find(line=>line.startsWith('const card =')),
  ...source.split('\n').filter(line=>/^const (show|brief|ADVANCED) =/.test(line)),
  source.slice(source.indexOf('function observed('),source.indexOf('function described(')),
  'observed'
].join('\n'), {esc: s=>s});

test('replay keeps restrictions visible alongside exact and relative verdicts', () => {
  const replay = vm.runInNewContext(source.slice(source.indexOf('function replayReceipt('),
    source.indexOf('function libraryView(')) + ';replayReceipt', {esc: s => s.replaceAll('<', '&lt;')});
  for (const comparison of ['legacy-relative','exact-scientific-payload']) {
    const html = replay({comparison, matches:true, restrictions:['Withdrawn <old>', 'Synthetic only']});
    assert.match(html,/Withdrawn &lt;old>/);
    assert.match(html,/Synthetic only/);
    assert.doesNotMatch(html,/<old>/);
  }
});

function render(method, ...tables) {
  const projected={
    random_slopes:{slope:.4,low:.34,high:.46,prior:.4,residual:.7,gains:[{group:'returning',count:1,gain:2},{group:'unseen',count:1,gain:-1}]},
    drift_alignment:{span_ms:2,markers:3,aligned:1},
    trace_projection:{errors:[{label:'Mean alone',value:7},{label:'One mode',value:3}],count:2}
  };
  const diagnostics={method,schema:'validation-summary/1',...projected[method]};
  const result = observed({method,diagnostics,tables:tables.map(rows=>({rows,title:'Quantity',head:['Index','Time','Mean','Mode']}))});
  assert.doesNotMatch(result,/NaN|undefined|Infinity/);
  return result;
}

test('Separate returning and unseen score gains',()=>{
  const html = render('random_slopes', [['Population','',101,.4,.03,.34,.46,.8]],
    [['returning','a',10,98,99,94,104,-1,90,80,100,-3],['unseen','b',10,98,99,94,104,-2,98,90,106,-1]],
    [[.4,.7]]);
  assert.match(html,/Returning participants.*<b>2<small>.*Unseen participants.*<b>−1<small>/);
  assert.match(html,/0.34 to 0.46/);
});

test('Trace summaries distinguish masks and calibration uncertainty',()=>{
  assert.match(render('decimate',[[128,.128,1]],[[0,0,'edge']],[[257,112.5,.128,8.6]]),/0.128 seconds/);
  assert.match(render('drift_alignment',[[3]],[[0,1,2]],[[1,0,.999,1,1.001]],[]),/<b>2<small>.*ms/);
  assert.match(render('trace_projection',[],[],[['A',1,6,2],['B',2,8,4]]),/<b>7<small>.*<b>3<small>/);
});

test('Contrast presents the sensitivity range alongside the ordinary interval',()=>{
  assert.match(render('sequential',[[4,.5,3,5]],[],[],[[1,2,0,8]]),/3 to 5.*0 to 8/);
});

test('Measurement schedules distinguish net value from the information ceiling',()=>{
  const html = render('measurement_value',[[0,0,0,0,0,0],[1,2,.5,1.5,2.01,.02]],[[6,4,65536,1]]);
  assert.match(html,/Perfect information gain 4.*One reading.*Net value after cost.*<b>1.5<small>.*simulation SE 0.02/);
});

test('A hint inside a label does not take the label away from its field',()=>{
  for (const file of ['live.js','pulse.js','research.js','studio.js'])
    for (const label of read(file).match(/<label[\s\S]*?<\/label>/g)) assert.doesNotMatch(label,/<(output|button|meter|progress)\b/,file);
});

test('The data screens stay silent while a squad screen is open',()=>{
  const source=read('research.js');
  const bare=source.slice(source.indexOf('const hear =')).split('\n').slice(1).filter(line=>/(?<!\.)\baddEventListener\(|document\.addEventListener/.test(line)&&!/pointermove/.test(line));
  assert.deepEqual(bare,[]);
});

test('No chart of the future is split at the usual level',()=>{
  const source=read('studio.js'), terrain=source.slice(source.indexOf('function terrain('),source.indexOf('SCENES.twin'));
  assert.doesNotMatch(source,/below (their )?own usual/);
  assert.match(terrain,/tint: ABOVE, cut: 0,/);
  assert.doesNotMatch(terrain,/>= 0 \? ABOVE/);
});

test('The workflow graph puts every step to the right of what it uses',()=>{
  const page=read('research.js'), names=page.split('\n').filter(line=>/^const (readsFrom|sheetName) =/.test(line));
  const draw=plan=>vm.runInNewContext([...names,page.slice(page.indexOf('function graph('),page.indexOf('function link(')),'graph()'].join('\n'),
    {planDraft:plan,planPreview:null,chosen:0,TITLES:{a:'a',b:'b',c:'c'},START:{sheets:{Jumps:[{digest:'d1'}]}},esc:String,many:(n,t)=>`${n} ${t}s`,human:String});
  const html=draw({steps:[{sheet:'d1',run:{method:'a'}},{sheet:'d1',run:{method:'b'},input:{source:1,table:2}},{sheet:'d1',run:{method:'c'}}],links:[{requires:[]},{requires:[1]},{requires:[2]}]});
  assert.doesNotMatch(html,/NaN|undefined/);
  const left=[...html.matchAll(/data-wf-node="\d" style="left:(\d+)px/g)].map(m=>+m[1]);
  assert.ok(0<left[0] && left[0]<left[1] && left[1]<left[2]);
  assert.equal(html.match(/<path class="data"/g).length,3);
  assert.equal(html.match(/<path class="evidence" d=/g).length,1);       // the data line of step 2 is not drawn twice
  assert.match(html,/Step 3, c\. Reads Sheet Jumps\. Uses evidence from step 2\./);
});

// The picture and the big number both come from these.
const {shapeOf, lead, read: request, group} = vm.runInNewContext([
  ...source.split('\n').filter(line=>/^const (FACE|unitOf|LEAD|CORE) =/.test(line)),
  source.slice(source.indexOf('function shapeOf('),source.indexOf('function intervalScene(')),
  source.slice(source.indexOf('function lead('),source.indexOf('const hero =')),
  source.slice(source.indexOf('const group ='),source.indexOf('const variants =')),
  '({shapeOf, lead, read, group})'
].join('\n'), {hear(){}, START:{units:['cm']}, field: k=>`<i>${k}</i>`});
const table = (head, rows, title = 'Size (cm)') => ({method:'other', tables:[{head, rows, title}]});

test('Only an explicit provider projection authorizes estimates and bounds',()=>{
  const r = table(['Term','Estimate','SE'],[['Intercept',9,1],['x',1,.5]]);
  assert.equal(shapeOf(r),null);
  assert.equal(lead(r),null);
  const q = {name:'B minus A',v:-2,low:-3,high:-1,day:null};
  const f = {schema:'estimates/1',method:'other',kind:'intervals',estimand:'Difference',unit:'cm',interval:'Bootstrap-t',level:.9,items:[q]};
  r.estimates=f;
  assert.equal(shapeOf(r),f);
  assert.equal(JSON.stringify(lead(r)),JSON.stringify({v:-2,words:'B minus A',unit:'cm'}));
  assert.equal(shapeOf({...r,withdrawn:['restricted']}),null);
  for (const change of [{method:'different'},{level:null},{level:2},{items:[{...q,low:null}]},{items:[{...q,high:-4}]},{items:[{...q,v:Infinity}]}])
    assert.equal(shapeOf({...r,estimates:{...f,...change}}),null);
  const point={...f,level:null,interval:'',items:[{...q,low:null,high:null}]};
  assert.equal(shapeOf({...r,estimates:point}),point);
});

test('Ordered numbers and interval-like headings cannot authorize a trajectory',()=>{
  const rows = Array.from({length:12},(_,i)=>[i,i*2,i,i*3]);
  const r=table(['Day','Level','Low 95%','High 95%'],rows);
  assert.equal(shapeOf(r),null);
  const items=rows.map(([day,v,low,high])=>({day,v,low,high,name:'level'}));
  r.estimates={schema:'estimates/1',method:'other',kind:'trajectory',items,unit:'cm',estimand:'Mean',interval:'Pointwise',level:.95};
  assert.equal(shapeOf(r),r.estimates);
  items.reverse();
  assert.equal(shapeOf(r),null);
});

test('Optional choices fold away, required ones stay, and folded values are still sent',()=>{
  const html = group({required:['need'],properties:{need:{},a:{},b:{},c:{}}},{},{b:1});
  assert.doesNotMatch(html,/<details/);
  const folded = group({required:['need'],properties:{need:{},a:{},b:{},c:{}}},{});
  assert.match(folded,/<i>need<\/i><details.*3 more choices.*<i>a<\/i><i>b<\/i><i>c<\/i>/);
  const part = (f,value)=>({dataset:{f,kind:'number'},querySelector:()=>({value})});
  const form = {querySelectorAll:q=>q.includes('> details >')?[part('need','3'),part('a','0')]:[part('need','3')]};
  assert.equal(JSON.stringify(request(form)),'{"need":3,"a":0}');
});

test('Experimental contrasts keep their own limits, factorial cells and conduct counts',()=>{
  const plots=[];
  const cards=vm.runInNewContext(source.slice(source.indexOf('function contrastMark('),source.indexOf('function resting('))+'\nconductCards',{
    card:x=>JSON.stringify(x), micro:{spans:x=>plots.push(x),dots:x=>plots.push(x)}, signs:()=>'', brief:String,
    esc:String,show:String,many:n=>n+' persons',range:(a,b)=>a+' to '+b
  });
  const found={kept:false,tables:[{rows:[['B minus A',4,2,7,.01,1,10]]},
    {rows:[['B','high',8,5]]},{rows:[['interaction',9,2,20]]},{rows:[[10,1,2,0,3]]}]};
  const render=()=>cards(found,{design:'groups',second:'Dose',smallest:1},'N');
  const result=render();
  assert.match(result,/B · high/);
  assert.match(result,/1 of 10 without a value/);
  assert.match(result,/3 not registered/);
  assert.match(result,/Exploratory only/);
  assert.equal(plots[0].low[0],2);
  assert.equal(plots[0].zero,0);
  found.tables[0].rows[0][2]=null;
  assert.match(render(),/No interval reported/);
  assert.equal(plots[1].high[0],null);
  found.tables.splice(2,1);
  const q={design:'one person',second:[],blocks:[],smallest:1};
  found.tables[1].rows=[[1,4]];
  assert.match(cards(found,q,'N'),/1 of 10 without a value/);
  found.tables[1].rows=[['B',10,6,15,7]];
  const ordinary=cards(found,{...q,design:'groups'},'N');
  assert.match(ordinary,/7 persons.*6 to 15/);
  assert.doesNotMatch(ordinary,/Observed mean across/);
  found.tables.splice(2,1);
  assert.match(cards(found,q,'N'),/No verified conduct counts/);
});

test('The rail exposes research without a squad and preserves saved squad destinations',()=>{
  const kit=read('kit.js'), bar={querySelector:()=>null,querySelectorAll:()=>[]};
  const rail=vm.runInNewContext(kit.slice(kit.indexOf('const PLACES'),kit.indexOf("bar.addEventListener('keydown'"))+'\nrail',
    {document:{getElementById:()=>bar}});
  rail('sheet',false,true);
  for(const k of ['sheet','stats','models','trials','canvas','records','localPlan','localSim']) assert.ok(bar.innerHTML.includes('data-go="'+k+'"'));
  for(const [place,parent] of [['match','plan'],['season','sim'],['twin','models']]){
    rail(place,true,true);
    assert.ok(bar.innerHTML.includes('data-go="'+parent+'" aria-current="true"'));
  }
});

test('Numbers pages reach the last row without dropping or duplicating the boundary',()=>{
  const page=vm.runInNewContext(source.slice(source.indexOf('function tablePage('),source.indexOf('const table = (t,i)'))+'\ntablePage',{esc:String,show:String});
  const t={title:'Series',head:['Day'],rows:Array.from({length:501},(_,i)=>[i])};
  assert.match(page(t,0),/Rows 1–500 of 501/);
  assert.doesNotMatch(page(t,0),/<td>500</);
  assert.match(page(t,0,500),/<td>500</);
  assert.doesNotMatch(page(t,0,500),/<td>499</);
});

test('Force mapping and trial inspection preserve units, gaps and exact sample times',()=>{
  const {forceSpec,wavePlot}=vm.runInNewContext(source.slice(source.indexOf('let recordingView ='),source.indexOf('function forceAdmission('))+'\n({forceSpec,wavePlot})',{esc:String,show:String});
  const spec=forceSpec({subject:'Who',subject_id:'',session:'',session_id:'v',trial:'Trial',trial_id:'',
    clock:'time',clock_unit:'ms',instrument:'plate',protocol:'test',calibration:'date',orientation:'up',hz:'100',
    force_left_n:'left',force_left_n_unit:'kN'});
  assert.equal(spec.channels.force_left_n.unit,'kN');
  assert.equal(spec.constants.session_id,'v');
  assert.equal(spec.sampling_hz,100);
  const fields={time:{unit:'ms'},left:{unit:'N'}};
  const html=wavePlot({clock:'time',rows:[[0,1],[1,2],[2,null],[5,2]]},'left',0,fields);
  assert.match(html,/cx="179"/);
  assert.match(html,/3 measured · 1 missing/);
  assert.equal(html.match(/<circle/g).length,3);
  assert.doesNotMatch(wavePlot({clock:'time',rows:[[0,1]]},'left',0,fields),/NaN|Infinity/);
});

test('Provider panels never draw a span for absent or withheld values',()=>{
  const render=vm.runInNewContext(source.slice(source.indexOf('function scientificPanels('),source.indexOf('function observed('))+'\nscientificPanels',
    {esc:String,show:String,INK:['gray','black']});
  const point={x:10,estimate:5,observation:4,label:'A',lower:3,upper:6};
  const p={kind:'series',title:'Forecast',level:.9,interval:'Predictive',axis:'Day',points:[point,{...point,x:11,lower:null}]};
  const r={method:'twin',panels:{method:'twin',schema:'scientific-panels/1',plots:[p]}};
  const svg=render(r);
  assert.equal(svg.match(/<line /g).length,1);
  assert.match(svg,/Predictive 90%/);
  assert.match(svg,/<rect /);
  assert.equal(render({...r,estimates_withheld:true}),'');
  assert.equal(render({...r,method:'other'}),'');
  p.level=null;
  assert.doesNotMatch(render(r),/<line |90%/);
  p.kind='forest';
  assert.doesNotMatch(render(r),/NaN|Infinity/);
});

test('Study tasks keep drafts specific to the method and sheet revision',()=>{
  const context={V:{columns:{power:{type:'number',unit:'W'}},rows:4,origin:'SYNTHETIC'},name:'Cycle',
    digest:'previous',col:'power',METHODS:{trend:{properties:{outcome:{}},description:'Over time'}},
    TITLES:{trend:'Trajectory'},START:{requirements:{trend:{roles:['time']}}},columns:()=>[],
    numeric:()=>true,esc:String,many:String};
  const study=vm.runInNewContext(source.slice(source.indexOf('const studyGroups'),source.indexOf('function scientificPanels'))+
    '\n({chooseStudyMethod,formDrafts,studyTasks,methodContext})',context);
  study.formDrafts.set('previous/trend',{outcome:'other'});
  study.chooseStudyMethod('trend');
  assert.equal(context.given.outcome,'other');
  context.digest='current';
  study.chooseStudyMethod('trend');
  assert.equal(context.given.outcome,'power');
  assert.equal(context.at,'stats');
  assert.equal(context.chose,true);
  assert.match(study.studyTasks(),/Assign time role/);
  assert.match(study.methodContext('trend',{sheet:'previous'}),/different revision/);
});

test('Numeric rows alone cannot authorize validation claims',()=>{
  for (const method of ['drift_alignment','random_slopes','trace_projection']) {
    const tables=Array(3).fill({rows:[[1,2,3,4,5,6,7]]});
    assert.equal(observed({method,tables}),'');
    assert.equal(observed({method,tables,diagnostics:{schema:'validation-summary/1',method:'other'}}),'');
  }
});

test('Exposure sweeps share a horizon and untouched baseline and never enable extrapolation',()=>{
  const request=vm.runInNewContext(source.slice(source.indexOf('function sweepRequest'),source.indexOf('function scenarioContext'))+'\nsweepRequest');
  const model={digest:'revision',body:{exposures:['cycling','running']}};
  const form=new URLSearchParams({variable:'cycling',days:'12',levels:'85, 115',person:'R7'});
  const result=request(form,model);
  assert.equal(result.model,'revision');
  assert.equal(result.who[0],'R7');
  assert.equal(result.accept_exploratory,false);
  assert.equal(result.plans.map(p=>p.phases[0].percent).join(','),'100,85,115');
  assert.ok(result.plans.every(p=>p.phases[0].days===12 && p.phases[0].only==='cycling'));
  for(const invalid of ['','100','100,90','1,,2','-1','301','2,2','1,2,3,4,5,6']){
    form.set('levels',invalid); assert.throws(()=>request(form,model));
  }
});

test('Twin experiments preserve masked grid cells and explicit exploration',()=>{
  const tools=vm.runInNewContext(source.slice(source.indexOf('const twinOptions='),source.indexOf('const freshDesign='))+
    '\n({twinInputs,twinReadout})',{esc:String,show:String});
  const draft={tool:'sweep',weeks:'4',lengths:'0,7',cuts:'0.2,0.4',twin:'A'};
  const design=tools.twinInputs(draft);
  assert.equal(design.accept_exploratory,false);
  assert.deepEqual(Array.from(design.lengths),[0,7]);
  assert.throws(()=>tools.twinInputs({...draft,cuts:'0.2,,0.6'}));
  assert.equal(tools.twinInputs({...draft,explore:'on'}).accept_exploratory,true);
  const result=tools.twinReadout('sweep',{twin:'A',origin:'SYNTHETIC',status:'EXPLORATORY',limits:[],
    result:{x:[0,7],y:[.2],delta:[[0,null]],outside:[[false,true]]}});
  assert.match(result,/Withheld \*/);
  assert.match(result,/EXPLORATORY/);
});

test('Squad summaries mark the supplied mean and asymmetric endpoints without synthesizing draws', () => {
  const file = read('studio.js');
  assert.doesNotMatch(file, /\bbell\b|3\.92/);
  const marks = vm.runInNewContext(file.slice(file.indexOf('function intervalMarks'), file.indexOf('const idTag'))+';intervalMarks', {SOLID:[[]]});
  const lines = [], L = {add: pts => lines.push(pts.map(p => p[0]))};
  marks(L, x => x*2, 1, 4, -1, 6, []);
  assert.equal(JSON.stringify(lines),'[[-2,12],[-2,-2],[12,12],[8,8]]');
  lines.length = 0;
  marks(L, x => x, 1, 4, null, null, []);
  assert.equal(JSON.stringify(lines),'[[4,4]]');
});

test('A late graphics loss stays within the squad renderer and respects the active Desk', () => {
  const events = {}, stub = {addEventListener() {}};
  let checks = 0;
  const ctx = {window:{}, sessionStorage:{}, Engine:{R:[{}],METRICS:['CMJ_HEIGHT'],plan:()=>({})},
    DATA:{records:{},counts:{athletes:1,days:1,tests:1}}, World:{}, Kit:{night(){},lamp(){}},
    document:{...stub, documentElement:{dataset:{}}, getElementById:()=>stub},
    Desk:{wanted:()=>true, get on(){ checks++; return true; }},
    addEventListener:(name,fn)=>{ events[name]=fn; }};
  vm.runInNewContext(read('studio.js'),ctx);
  const initial = checks;
  events['studio-flat']();
  assert.equal(checks,initial+1);
  assert.equal('shown' in ctx,false);
});

test('Exploration expires on an edit, a different plan, undo and restored sessions', () => {
  const text=read('studio.js');
  const model=vm.runInNewContext([
    text.slice(text.indexOf('const usual ='),text.indexOf('// chart kit')),
    text.slice(text.indexOf('let editDay ='),text.indexOf('let pull =')),
    '({S,past,put,adjustDay})'
  ].join('\n'),{sessionStorage:{studio:'{"explore":true}'}, E:{plan:(name,o)=>({name,mult:{},...o}),METRICS:['force']},has:()=>false,draw(){}});
  const {S,past,put,adjustDay}=model;
  assert.equal(S.explore,false);
  put({explore:true});
  assert.equal(adjustDay(2,1,true),false);
  assert.equal(adjustDay(14,.85,true),false);
  assert.equal(past.length,1);
  assert.equal(adjustDay(2,.9,true),true);
  assert.equal(S.explore,false);
  assert.equal(adjustDay(2,.8,false),true);
  assert.equal(past.length,2);
  assert.equal(JSON.stringify(S.plans[1].mult),'{"2":0.8}');
  assert.equal(JSON.stringify(S.plans[0].mult),'{}');
  assert.equal(JSON.parse(past.at(-1)).explore,false);
  adjustDay(2,1,true);
  assert.equal(JSON.stringify(S.plans[1].mult),'{}');
  put({explore:true});put({sel:0});
  assert.equal(S.explore,false);
  assert.doesNotMatch(text,/E\.compare\(ask\([^\n]*explore:\s*true/);
});

test('Refused squad predictions keep plan selection without inventing loads', () => {
  const file=read('studio.js');
  const planList=vm.runInNewContext(file.slice(file.indexOf('const planList ='),file.indexOf('function planDials'))+';planList',
    {S:{plans:[{name:'Baseline'},{name:'Double'}],sel:1}, INK:[],esc:x=>x});
  for (const unavailable of [{ids:[],refused:'Out of range'}, {ids:[]}, undefined]) {
    const html=planList(unavailable);
    assert.match(html,/data-plan="1" aria-pressed="true"/);
    assert.doesNotMatch(html,/Total load|NaN|Load on each/);
  }
});

test('Edit numerical ancestors atomically and reject a changed table at the same ordinal', async()=>{
  const start=source.indexOf('async function reviseSource(');
  const revise=vm.runInNewContext(source.slice(start,source.indexOf('\n}',start)+2)+'; reviseSource',{structuredClone});
  const plan={question:'Use the current recording',steps:[
    {sheet:'old',run:{method:'trace'}},
    {sheet:'old',input:{source:1,table:1},run:{method:'describe'}},
    {sheet:'other',run:{method:'describe'}},
    {sheet:'old',input:{source:2,table:1},run:{method:'describe'}}]};
  const replacement={sheet:'new',run:{method:'trace'}};
  const preview=()=>({tables:[{title:'1. Windows',head:['Mean']},{title:'2. Summary',head:['Value']}]});
  const result=await revise(plan,0,replacement,preview);
  assert.deepEqual(result.steps.map(s=>s.sheet),['new','new','other','new']);
  await assert.rejects(revise(plan,0,replacement,p=>{
    const out=preview();
    if(p.steps[0].sheet==='new') out.tables[1].head=['Different value'];
    return out;
  }),/changed/);
  await assert.rejects(revise(plan,0,replacement,()=>{throw Error('Not eligible')}),/Not eligible/);
  assert.deepEqual(plan.steps.map(s=>s.sheet),['old','old','other','old']);
});

test('Edit a table consumer in place, keeping handoffs and rejecting stale or invalid changes', async()=>{
  const start=source.indexOf('async function reviseTable(');
  const end=source.indexOf('\n}',source.indexOf('async function reviseSource(',start))+2;
  const apply=vm.runInNewContext(source.slice(start,end)+'; reviseTable',{structuredClone,emptyLink:()=>({requires:[],note:'',role:'methodologist'})});
  const draft={question:'Summarize the group means',steps:[{sheet:'frozen',run:{method:'describe'}}]};
  const table={source:1,numbers:[2],table:0,columns:{Mean:{type:'number',unit:'N'}},snapshot:JSON.stringify(draft)};
  const added=await apply(draft,table,{method:'describe',columns:['Mean']},async()=>{});
  assert.equal(added.steps.length,2);
  assert.equal(added.steps[1].input.table,2);
  assert.equal(added.links[1].requires[0],1);
  added.links[1].note='Check the group scale';
  const edit={...table,replace:1,snapshot:JSON.stringify(added)};
  const run={method:'describe',columns:['SD']};
  const updated=await apply(added,{...edit,columns:{SD:{type:'number',unit:'N'}}},run,async plan=>{
    assert.equal(plan.steps.length,2);
    assert.equal(plan.steps[1].input.columns.SD.unit,'N');
  });
  assert.equal(updated.steps[1].run.columns[0],'SD');
  assert.equal(updated.links[1].note,'Check the group scale');
  await assert.rejects(apply(added,edit,run,async()=>{throw Error('Missing column');}),/Missing column/);
  assert.equal(JSON.stringify(added),edit.snapshot);
  await assert.rejects(apply(updated,edit,run,async()=>{}),/workflow changed/);
});

test('Late model renders keep the focused Experiments button attached',()=>{
  const kit=read('kit.js');
  let items=[], builds=0;
  const bar={querySelector:()=>null,querySelectorAll:()=>items,set innerHTML(html){
    builds++;
    items=Array.from(html.matchAll(/data-go="([^"]+)" aria-current="([^"]+)">([^<]+)</g),
      m=>({dataset:{go:m[1]},textContent:m[3],current:m[2],setAttribute(k,v){this.current=v;}}));
  }};
  const rail=vm.runInNewContext(kit.slice(kit.indexOf('const PLACES'),kit.indexOf("bar.addEventListener('keydown'"))+'\nrail',
    {document:{getElementById:()=>bar}});
  rail('models',false,true);
  const focused=items.find(x=>x.dataset.go==='trials');
  rail('models',false,true);
  rail('trials',false,true);
  assert.equal(builds,1);
  assert.equal(items.find(x=>x.current==='true'),focused);
  rail('plan',true,true);
  assert.equal(builds,2);
  assert.equal(items.find(x=>x.current==='true').dataset.go,'plan');
});

test('reference and comparison drags edit only their own day and ignore an unmoved pointer', () => {
  const file=read('studio.js');
  const listeners={}, loads=[[100,140],[50,70]];
  const cv={addEventListener(k,f){listeners[k]=f;},setPointerCapture(){}};
  const model=vm.runInNewContext([
    file.slice(file.indexOf('const usual ='),file.indexOf('// chart kit')),
    file.slice(file.indexOf('let editDay ='),file.indexOf('const loadAxis')),
    file.slice(file.indexOf("const cv = $('gl')"),file.indexOf('const lamp =')),
    '({S,past,render:()=>{const k=1,x0=0,wide=2,cols='+file.match(/cols = (loadColumns\(c, [^;]+\));/)[1]+';return pull.load;}})'
  ].join('\n'),{sessionStorage:{},E:{plan:(name,o)=>({name,mult:{},...o}),METRICS:['height'],gameDays:()=>[]},
    c:{load:k=>loads[k]},SOLID:[[0,0,0],[1,1,1]],Desk:{on:false},REC:{load:{}},has:()=>false,
    $:()=>cv,World:{ok:true,project:([x,y])=>[100*x,-100*y],unproject:(x,y)=>[x/100,-y/100]},
    draw(){},later(){},tell(){},full:String,esc:String});
  for (const sel of [0,1]) {
    model.S.sel=sel;
    const active=model.render();
    assert.equal(active,loads[sel]);
    const before=model.past.length;
    const start={clientX:50,clientY:-80,pointerId:4};
    listeners.pointerdown(start);
    listeners.pointermove(start);
    listeners.pointermove({...start,pointerId:5,clientY:-50});
    assert.equal(model.past.length,before);
    for(const ratio of [.9,.8]) listeners.pointermove({...start,clientY:-200*active[0]*ratio/140});
    listeners.pointerup(start);
    assert.equal(model.past.length,before+1);
    assert.equal(JSON.stringify(model.S.plans[sel].mult),'{"0":0.8}');
    if(!sel) assert.equal(JSON.stringify(model.S.plans[1].mult),'{}');
  }
});

test('present failed recovery validation alongside the actual errors',()=>{
  const showCheck=vm.runInNewContext(source.slice(source.indexOf('function recoveryCheck('),source.indexOf('function sensitivityBounds('))+';recoveryCheck',{card:x=>x,show:String});
  const r={method:'work_balance',diagnostics:{schema:'validation-summary/1',method:'work_balance',
    recovery:{count:2,outside:2,personal:1500,reference:100}}};
  const result=showCheck(r);
  assert.equal(result.value,'2 of 2');
  assert.match(result.note,/Do not transfer/);
  assert.match(result.note,/individual 1500, unit speed 100/);
  r.diagnostics.recovery.outside=3;
  assert.equal(showCheck(r),'');
});

test('spectral inspection warns at the fixed boundary and rejects altered grids',()=>{
  const check=vm.runInNewContext(source.slice(source.indexOf('function spectrumCheck('),source.indexOf('function recoveryCheck('))+';spectrumCheck',{card:x=>x,show:String});
  const rows=Array.from({length:44},(_,i)=>[(i+5)/120,i===13?10:1]);
  const r={tables:[{head:['Frequency (Hz)','Density (ms²/Hz)'],rows},{}]};
  assert.match(check(r).note,/both bands/);
  assert.equal(check(r).value,'0.15');
  rows[25][1]=11;
  assert.equal(check(r).value,'0.25');
  assert.match(check(r).foot,/attenuate/);
  rows[2][0]=.5;
  assert.equal(check(r),'');
});

test('conduct details follow registration and sheet and escape participant text',()=>{
  const render=vm.runInNewContext(source.slice(source.indexOf('function conductIssues('),source.indexOf('function conductPanel('))+';conductIssues',{esc:s=>s.replaceAll('<','&lt;')});
  const record={experiment:'A',sheet:'B',conduct_detail:{schema:'conduct-detail/1',experiment:'A',sheet:'B',flagged:1,extra:0,
      sessions:[{person:'<R1>',session:1,date:null,planned:['Heat'],received:[null],reasons:['Allocation incomplete']}]}};
  const html=render(record,{digest:'A'},'B');
  assert.match(html,/&lt;R1>/);assert.match(html,/Unrecorded/);
  assert.equal(render(record,{digest:'C'},'B'),'');
  assert.equal(render(record,{digest:'A'},'C'),'');
});

test('table columns are individually selectable and cannot hide mixed or missing types',()=>{
  const port={tables:[{head:['SD (N)','Who','Blank','Mixed','Dup','Dup','Huge','Ok'],
    rows:[[1.2,'A',null,'P',1,2,2**53,true],[1.5,'B',null,1,1,2,0,false]]}]};
  const api=vm.runInNewContext(source.slice(source.indexOf('const kindOf ='),source.indexOf('const portPanel'))+';({takeTable,toggleColumn})',
    {port,START:{units:['N']}});
  api.takeTable(0);
  assert.deepEqual(Object.keys(port.columns),['SD (N)','Who','Ok']);
  assert.equal(port.columns['SD (N)'].unit,'N');
  port.columns.Who.role='subject';
  api.toggleColumn('Who',false);api.toggleColumn('Mixed',true);
  assert.deepEqual(Object.keys(port.columns),['SD (N)','Ok']);
  api.toggleColumn('Who',true);
  assert.equal(port.columns.Who.role,'subject');
});

test('assumed graph identifies selected columns and cannot promote archived results', () => {
  const view = vm.runInNewContext(source.slice(source.indexOf('function adjustmentView('),source.indexOf('function scientificPlot('))+'\nadjustmentView', {esc:s=>s.replaceAll('<','&lt;')});
  const r = {method:'aipw', adjustment_graph:{schema:'baseline-backdoor/1',mapping:{X:'<group>',Y:'y',Z:'z'},edges:[['Z','X']]}};
  assert.match(view(r),/X = &lt;group>.*Z → X.*cannot verify/);
  assert.equal(view({...r,withdrawn:true}),'');
  assert.equal(view({method:'standardize'}),'');
});

test('verification cannot describe missing, damaged or inconsistent stores as intact', () => {
  const render = vm.runInNewContext(source.slice(source.indexOf('function integrityControls('),source.indexOf('async function ledger('))+'integrityControls', {esc:s=>s.replaceAll('<','&lt;')});
  const good={sqlite:'ok',files:2,objects:5,missing:[],damaged:[]};
  assert.match(render(good),/intact at last check/);
  for (const fault of [{sqlite:'bad'},{missing:['a']},{damaged:['<tag>']}]) {
    const html=render({...good,...fault});
    assert.match(html,/integrity check failed/);
    assert.doesNotMatch(html,/intact|<tag>/);
  }
});

test('Carryover cards require the registered bound, complete conduct and all four corners',()=>{
  const plots=[];
  const render=vm.runInNewContext(source.slice(source.indexOf('function carryoverCards('),source.indexOf('function conductCards('))+'carryoverCards',{
    card:x=>JSON.stringify(x), micro:{spans:x=>plots.push(x)}, signs:()=>'', brief:String, esc:String,show:String,range:(a,b)=>a+' to '+b
  });
  const q={conditions:['A','B'],carryover_bound:2};
  const rows=[[-2,-2,3,1,5],[-2,2,5,3,7],[2,-2,1,-1,3],[2,2,3,1,5]];
  const found={kept:true,providers:[{sensitivity:{policy:'period-two-shifts/1',bound:2}}],tables:[{rows}]};
  assert.match(render(found,q,'N'),/data-carryover/);
  assert.deepEqual(plots.map(p=>[p.v[0],p.low[0],p.high[0]]),rows.map(r=>r.slice(2)));
  assert.doesNotMatch(render({...found,kept:false},q,'N'),/data-carryover/);
  assert.doesNotMatch(render(found,{...q,carryover_bound:3},'N'),/data-carryover/);
  rows[0]=rows[1];
  assert.doesNotMatch(render(found,q,'N'),/data-carryover/);
  assert.equal(plots.length,4);
});
