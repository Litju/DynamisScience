// The page's line to the engine on this computer. The concept page has no engine behind it: START is null there.
const Bridge = typeof START === 'undefined' || !START ? null : (() => {
const $ = id => document.getElementById(id), esc = s => String(s).replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
const post = async (action, body = {}) => { const a = await (await fetch(action, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)})).json(); if (typeof a.refused === 'string') throw Error(a.refused); return a; };

if (START.datasets?.length) {
  const choices = document.createElement('select');
  choices.setAttribute('aria-label','Dataset and revision');
  choices.add(new Option('Select dataset…',''));
  for (const d of START.datasets) choices.add(new Option(d.name.slice(8)+' · v'+d.version+' · '+d.digest.slice(0,8), d.digest));
  choices.value = START.selected || '';
  choices.onchange = async () => {
    if (!choices.value) return;
    try { await post('select',{digest:choices.value}); location.reload(); }
    catch(e) { choices.value = START.selected || ''; start(e.message); }
  };
  document.querySelector('header .tools').prepend(choices);
}
// saving: the same request that the screen shows ---------------------------------------------------
async function save(shown, tell) {
  tell('Saving…');
  try { const out = await post('save', shown); tell(`Saved as ${out.digest.slice(0, 12)}, with its data and models.${out.left_out?.length ? ` ${out.left_out.length} left out.` : ''}`); }
  catch (e) { tell('Not saved. ' + esc(e.message)); }
}

// a first squad --------------------------------------------------------------------------------------------
const FILES = [['exposures', 'Training', 'one row per session: athlete, date, status, minutes and effort, or sets, reps and load'], ['tests', 'Tests', 'athlete, date, metric, value, unit'], ['roster', 'Players', 'optional: position, role, body mass, expected minutes'], ['injuries', 'Injuries', 'optional: athlete, date, return date']];
const fields = {exposures:'athlete date status minutes rpe activity sets reps load_kg', tests:'athlete date metric value unit', roster:'athlete', injuries:'athlete date returned setting kind'};
function start(note = '') {
  document.body.classList.add('start'); $('panel').innerHTML = ''; Kit.rail('home', false, true); Kit.lamp(Kit.night()); $('ask').hidden = true; $('numbers').hidden = true; $('tags').innerHTML = ''; World.scene?.({cam: {eye: [0, 5, 12], at: [0, 1, 0]}});
  $('say').innerHTML = START.building ? `<h1 class="big">Building your squad</h1><p>Every player’s model is fitted to their own training and tests, then checked on tests it has not seen. This takes some minutes.</p><progress max="1" value="0" aria-label="Progress"></progress><button class="quiet" data-live="stop">Stop build</button>`
    : `<h1 class="big">Bring in your squad</h1>${note ? `<p role="alert"><b>${esc(note)}</b></p>` : ''}${START.name && !DATA ? `<p>“${esc(START.name)}” has no models yet.</p><button class="go" data-live="build">Build its models</button>` : ''}
    <p>Two files are enough: training and tests. Or <button class="quiet" data-live="sample">try the sample squad</button></p><p>Any other study? <button class="quiet" data-go="stats">Open statistics</button></p><p><button class="quiet" data-go="pulse">Explore a synthetic digital twin →</button></p>
    <form id="bring"><label><span>Name</span><input name="name" required maxlength="80" autocomplete="off"></label>${FILES.map(([k, t, w]) => `<label><span>${t}<small class="hint">${w}</small></span><input type="file" name="${k}" accept=".csv,.tsv,.txt"${k === 'exposures' || k === 'tests' ? ' required' : ''}></label><details><summary>Map ${t.toLowerCase()} columns</summary><p>Leave blank for automatic matching, or enter all source headers for this file.</p>${fields[k].split(" ").map(c=>`<label><span>${c}</span><input name="${k}_${c}" placeholder="Source header"></label>`).join("")}</details>`).join('')}<label><span>Where the data comes from</span><select name="origin"><option value="EMPIRICAL">Measured on real players</option><option value="SYNTHETIC">Synthetic</option><option value="UNSTATED">Not stated</option></select></label><label><span>Who allows its use</span><input name="rights" maxlength="500" autocomplete="off" placeholder="Consent, club agreement, licence"></label><label><input type="checkbox" name="allow_export"> Permission includes export</label><button class="go">Bring in and build models</button></form>${DATA ? '<button class="quiet" data-live="leave">Back to the lab</button>' : ''}`;
  if (START.building) follow();
}
async function follow() {
  for (;;) {
    await new Promise(r => setTimeout(r, 700)); let job; try { job = await post('job'); } catch { continue; }
    if (job.share !== null) { const bar = document.querySelector('progress'); if (bar) bar.value = job.share; continue; }
    if (job.error) { START.building = false; return start(job.error); }
    sessionStorage.removeItem('studio'); return location.reload();
  }
}
const begin = async (action, body) => { try { await post(action, body); START.building = true; start(); } catch (e) { start(e.message); } };
document.addEventListener('click', e => { const act = e.target.closest?.('[data-live]')?.dataset.live; if (act === 'stop') post('research',{do:'cancel_review'}).catch(e=>start(e.message)); else if (act === 'leave') location.reload(); else if (act === 'sample' || act === 'build') begin(act); });
document.addEventListener('submit', async e => { if (e.target.id !== 'bring' || Desk.on) return; e.preventDefault(); const f = e.target.elements, files = {}; for (const [k] of FILES) { const file = f[k].files[0]; if (file) files[k] = {name: file.name, text: await file.text(), columns:Object.fromEntries(fields[k].split(" ").map(c=>[c,f[k+"_"+c].value.trim()]).filter(([,v])=>v))}; } begin('add', {name: f.name.value.trim(), origin: f.origin.value, rights: f.rights.value.trim(), allow_export: f.allow_export.checked, files}); });
return {save, start};
})();
