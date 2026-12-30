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
  const result = observed({method,tables:tables.map(rows=>({rows,title:'Quantity',head:['Index','Time','Mean','Mode']}))});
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
