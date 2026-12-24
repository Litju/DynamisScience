// The page's line to the engine on this computer. The concept page has no engine behind it: START is null there.
const Bridge = typeof START === 'undefined' || !START ? null : (() => {
const $ = id => document.getElementById(id), esc = s => String(s).replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
const post = async (action, body = {}) => { const a = await (await fetch(action, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)})).json(); if (typeof a.refused === 'string') throw Error(a.refused); return a; };

// saving: the plan on screen in the engine's own words ---------------------------------------------------
function scenario(p, k, S, {E, fits}, all) {
  const plan = {volume: p.share, taper_days: p.td, taper_cut: p.td ? p.tc : 0, rest_after: p.games ? p.rest : 0, match_rpe: 8, minutes: p.own ? ('expected_minutes' in E.R[0] ? 'expected_minutes' : 90) : p.min, matches: E.gameDays(p, S.days).map(E.iso), days: Object.fromEntries(Object.entries(p.mult).filter(([d]) => d < S.days).map(([d, x]) => [E.iso(+d), x]))};
  const name = all.findIndex(q => q.name === p.name) === k ? p.name : `${p.name} (${k + 1})`;
  return p.only === 'all' ? {name, plan} : {name, rules: [{who: {athletes: E.R.filter(r => fits(r, p.only)).map(r => r.athlete)}, plan}]};
}
async function save(S, kit) {
  const {E, who, tell} = kit, ids = who(), squad = DATA.squads[S.metric], shared = {twins: ids.map(i => E.models(S.metric)[i].digest), pools: squad.status === 'SUPPORTED' ? [squad.digest] : [], on: E.iso(S.days), accept_exploratory: S.explore};
  tell('Running the full engine…');
  try {
    if (S.at === 'match') { const out = await post('save', {capability: 'rank', request: {...shared, plan: scenario(S.plans[S.sel], 0, S, kit, [S.plans[S.sel]]), top: Math.min(S.top, ids.length - 1), scale: S.scale}}); return tell(`Saved as ${out.digest.slice(0, 12)}.`); }
    const plans = S.plans.length > 1 ? S.plans : [S.plans[0], {...S.plans[0], name: 'Same again'}], scenarios = plans.map((p, k) => scenario(p, k, S, kit, plans)), out = await post('save', {capability: 'squad', request: {...shared, scenarios, reference: scenarios[0].name}});
    tell(`Saved as ${out.digest.slice(0, 12)}, with every draw.${out.left_out.length ? ` ${out.left_out.length} left out.` : ''}`);
  } catch (e) { tell('Not saved. ' + esc(e.message)); }
}

// a first squad --------------------------------------------------------------------------------------------
const FILES = [['exposures', 'Training', 'one row per session: athlete, date, status, minutes and effort, or sets, reps and load'], ['tests', 'Tests', 'athlete, date, metric, value, unit'], ['roster', 'Players', 'optional: position, role, body mass, expected minutes'], ['injuries', 'Injuries', 'optional: athlete, date, return date']];
function start(note = '') {
  document.body.classList.add('start'); $('panel').innerHTML = $('rail').innerHTML = ''; $('ask').hidden = true; $('numbers').hidden = true; $('tags').innerHTML = ''; World.scene?.({cam: {eye: [0, 5, 12], at: [0, 1, 0]}});
  $('say').innerHTML = START.building ? `<h1 class="big">Building your squad</h1><p>Every player’s model is fitted to their own training and tests, then checked on tests it has not seen. This takes some minutes.</p><progress max="1" value="0" aria-label="Progress"></progress>`
    : `<h1 class="big">Bring in your squad</h1>${note ? `<p role="alert"><b>${esc(note)}</b></p>` : ''}${START.name && !DATA ? `<p>“${esc(START.name)}” has no models yet.</p><button class="go" data-live="build">Build its models</button>` : ''}
    <p>Two files are enough: training and tests. Or <button class="quiet" data-live="sample">try the sample squad</button></p>
    <form id="bring"><label><span>Name</span><input name="name" required maxlength="80" autocomplete="off"></label>${FILES.map(([k, t, w]) => `<label><span>${t}<output>${w}</output></span><input type="file" name="${k}" accept=".csv,.tsv,.txt"${k === 'exposures' || k === 'tests' ? ' required' : ''}></label>`).join('')}<label><span>Where the data comes from</span><select name="origin"><option value="EMPIRICAL">Measured on real players</option><option value="SYNTHETIC">Synthetic</option><option value="UNSTATED">Not stated</option></select></label><label><span>Who allows its use</span><input name="rights" maxlength="500" autocomplete="off" placeholder="Consent, club agreement, licence"></label><button class="go">Bring in and build models</button></form>${DATA ? '<button class="quiet" data-live="leave">Back to the lab</button>' : ''}`;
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
document.addEventListener('click', e => { const act = e.target.closest?.('[data-live]')?.dataset.live; if (act === 'leave') location.reload(); else if (act === 'sample' || act === 'build') begin(act); });
document.addEventListener('submit', async e => { if (e.target.id !== 'bring') return; e.preventDefault(); const f = e.target.elements, files = {}; for (const [k] of FILES) { const file = f[k].files[0]; if (file) files[k] = {name: file.name, text: await file.text()}; } begin('add', {name: f.name.value.trim(), origin: f.origin.value, rights: f.rights.value.trim(), files}); });
return {save, start};
})();
