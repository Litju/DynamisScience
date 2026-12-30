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
const {group,methods,topics,titles} = vm.runInNewContext([
  ...source.split('\n').filter(line=>/^const (many|variants|WAYS|\$) =/.test(line)),
  source.slice(source.indexOf('const NAMES ='),source.indexOf('function read(el)')),
  '({group,methods:variants(START.methods,"run"),topics:WAYS,titles:TITLES})'
].join('\n'),{START,V:{columns},at:'stats',col:'grip',other:null});
assert.deepEqual(Object.values(topics).join(' ').split(' ').sort(), Object.keys(methods).sort());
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
