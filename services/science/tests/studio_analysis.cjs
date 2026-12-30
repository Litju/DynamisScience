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

test('Every listener of the data page can reach the page state',()=>{
  const source=read('research.js');
  assert.doesNotMatch(source.slice(source.lastIndexOf('})().catch(')),/addEventListener/);
});

test('No chart of the future is split at the usual level',()=>{
  const source=read('studio.js'), terrain=source.slice(source.indexOf('function terrain('),source.indexOf('SCENES.twin'));
  assert.doesNotMatch(source,/below (their )?own usual/);
  assert.match(terrain,/tint: ABOVE, cut: 0,/);
  assert.doesNotMatch(terrain,/>= 0 \? ABOVE/);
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

test('Numeric rows alone cannot authorize validation claims',()=>{
  for (const method of ['drift_alignment','random_slopes','trace_projection']) {
    const tables=Array(3).fill({rows:[[1,2,3,4,5,6,7]]});
    assert.equal(observed({method,tables}),'');
    assert.equal(observed({method,tables,diagnostics:{schema:'validation-summary/1',method:'other'}}),'');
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
