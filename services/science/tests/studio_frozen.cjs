const {test} = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const source = require('node:fs').readFileSync(require('node:path').join(__dirname,'../dynamis_science/lab/studio/research.js'),'utf8');

test('frozen comparison uses the selected revision and preserves exact large numbers', async()=>{
  const active={identity:{version:2,entity_id:'s',content_hash:'abc'},report:{text:'Original',title:'Revised draft',
    document:'{}',context:{Cohort:'<cohort>',Cutoff:null},alternatives:[{version:1,entity_id:'s',content_hash:'def'}]}};
  const context={archiveSelection:active, $:()=>({value:'0'}),work:f=>f(),reportShelf:()=>'',when:()=>'Today',
    many:n=>String(n),pick:()=>'options',esc:x=>String(x).replaceAll('<','&lt;'),
    post:async body=>{
      assert.equal(body.identity,active.identity);
      assert.equal(body.compare,active.report.alternatives[0]);
      return {changes:[{field:'data_revision',selected:'288230376151711746',compared:'288230376151711745'},
        {field:'title',selected:'Revised draft',compared:'Initial draft<img>'},{field:'n',selected:'null',compared:null}]};
    }};
  const handlers=vm.runInNewContext([
    source.slice(source.indexOf('function reportView('),source.indexOf('let evidenceQuery=')),
    'async function act(d){',
    source.slice(source.indexOf("if ('compareArchive' in d"),source.indexOf("if ('closeArchive' in d")),
    '} ({reportView,act})'
  ].join('\n'),context);
  assert.doesNotMatch(handlers.reportView(active).say,/Initial draft/);
  await handlers.act({compareArchive:''});
  const view=handlers.reportView(active).say;
  for(const text of ['Initial draft&lt;img>','Revised draft','288230376151711746','288230376151711745','Not recorded','>null</pre>'])
    assert.ok(view.includes(text),text);
  assert.match(view,/&lt;cohort>/);
  assert.doesNotMatch(view,/<img>|<cohort>/);
});

test('the example library preserves historical status and escapes supplied definitions',()=>{
  const libraryView=vm.runInNewContext(source.slice(source.indexOf('function libraryView('),
    source.indexOf('function reportShelf('))+'\nlibraryView',{esc:x=>String(x).replaceAll('<','&lt;')});
  const {say,panel}=libraryView({models:[{id:'example',status:'UNAVAILABLE',name:'<img>',known_limitations:['<script>']}]});
  assert.match(say,/UNAVAILABLE/);
  assert.match(say,/known_limitations/);
  assert.doesNotMatch(say,/<img>|<script>/);
  assert.match(panel,/data-close-archive/);
  assert.match(libraryView({metrics:[]}).say,/No synthetic definitions/);
});
