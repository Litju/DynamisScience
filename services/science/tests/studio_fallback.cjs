// Run with node --test tests/studio_fallback.cjs. No browser or external packages.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname,'../dynamis_science/lab/studio/world.js'),'utf8');

for (const [label, getContext] of Object.entries({
  unavailable: () => null,
  denied: () => {throw Error("graphics unavailable");},
  missingExtension: () => ({getExtension:()=>null}),
  failedInitialization: () => ({getExtension:()=>true, createProgram:()=>{throw Error("driver error");}})
})) {
  test(label, () => {
    const classes = new Set();
    const document = {getElementById:()=>({getContext}),documentElement:{classList:classes}};
    const world = vm.runInNewContext(source+";World",{
      document,innerWidth:1024,innerHeight:768,matchMedia:()=>({matches:true}),console:{warn(){}}
    });
    assert.equal(world.ok,false);
    assert.ok(classes.has('flat'));
    assert.deepEqual([...world.project()],[0,0,0]);
    world.scene({});
    world.label([]);
  });
}
