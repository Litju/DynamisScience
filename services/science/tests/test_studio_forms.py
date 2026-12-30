"""Exercise Studio's actual form generator with the running registry, without WebGL."""
import json
import subprocess
from pathlib import Path

from dynamis_science.lab import analyse, extensions


def test_registered_forms_and_topics_cover_typed_inputs():
    schema = analyse.Analyse.model_json_schema()
    mapping = schema["properties"]["run"]["discriminator"]["mapping"]
    assert set(mapping) == set(analyse.RUN)
    source = Path(__file__).parents[1] / "dynamis_science/lab/studio/research.js"
    subprocess.run(["node", "-e", r'''
const assert = require('node:assert/strict'), fs = require('node:fs'), vm = require('node:vm');
const START = JSON.parse(fs.readFileSync(0,'utf8'));
const source = fs.readFileSync(process.argv[1],'utf8');
const columns = {person:{type:'category',role:'subject'},grip:{type:'number',unit:'N',role:'outcome'},
  condition:{type:'category',role:'group'},day:{type:'integer',role:'time'}};
const handlers = new Map();
const {group,methods,topics,titles,field} = vm.runInNewContext([
  ...source.split('\n').filter(line=>/^const (many|variants|WAYS|\$) =/.test(line)),
  source.slice(source.indexOf('const NAMES ='),source.indexOf('function read(el)')),
  '({group,field,methods:variants(START.methods,"run"),topics:WAYS,titles:TITLES})'
].join('\n'),{START,V:{columns},at:'stats',col:'grip',other:null,
    hear:(name, handler)=>handlers.set(name,handler)});
assert.equal(typeof handlers.get('submit'), 'function');
const invalid = {value:'phase = A\nphase = B', closest:()=>null,
  setCustomValidity(text){this.message=text;}, reportValidity(){assert.match(this.message,/once/);}};
let prevented = false, stopped = false;
handlers.get('submit')({target:{querySelectorAll:()=>[invalid]},
  preventDefault(){prevented=true;},stopImmediatePropagation(){stopped=true;}});
assert.ok(prevented && stopped);
assert.deepEqual(Object.values(topics).join(' ').split(' ').sort(), Object.keys(methods).sort());
START.judge={};
const ref={type:"string",ref:"column"};
assert.match(field("session",ref,START.methods,true,"condition"),/value="condition" selected/);
assert.doesNotMatch(field("session",ref,START.judge,true,"day"),/value="condition"/);
assert.match(field("trials",ref,START.methods,true,"day"),/value="day" selected/);
const terms=field("terms",{type:"array",items:ref},START.methods,true,["day","grip"]);
assert.ok(terms.indexOf('value="day"')<terms.indexOf('value="grip"'));
for(const [id,schema] of Object.entries(methods)){
  assert.ok(titles[id],id);
  const html=group(schema,START.methods);
  for(const key of Object.keys(schema.properties)){
    if(key==='method') continue;
    if(schema.properties[key].const!==undefined){
      assert.equal(schema.properties[key].const,schema.properties[key].default);
      assert.ok(html.includes('data-fixed="'+key+'"'),id+' '+key);
    } else assert.ok(html.includes('data-f="'+key+'"'),id+' '+key);
  }
  if(id==='compare') assert.ok(html.includes('grip · N · outcome'));
  if(id==='resample') assert.ok(html.includes('min="1999"') && html.includes('max="49999"'));
}
''', str(source)], input=json.dumps(dict(methods=schema, titles=extensions.TITLES)),
                   text=True, encoding="utf8", check=True, timeout=30)
