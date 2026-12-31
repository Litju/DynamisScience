// Statistics and experiments, on the Studio's own stage: any table, any subjects. Every form is drawn from the engine's own request types, and every number comes back from the engine.
const Desk = {on: false, wanted: () => false};
if (typeof START !== 'undefined' && START) (() => {
const root = document.body, LENS = {stats: [['stats', 'Results'], ['sheet', 'Data'], ['ask', 'Ask'], ['sql', 'SQL'], ['records', 'History']], models: [['models', 'Model Lab'], ['trials', 'Experiments'], ['pulse', 'Twin study'], ['briefs', 'Briefs']]};
const toolsFor = at => LENS.stats.some(([k]) => k === at) ? 'stats' : 'models';
const homeOf = at => ({sql:'sheet',ask:'stats',pulse:'models',briefs:'records'})[at] || at;
const knows = at => ['canvas','localPlan','localSim'].includes(at) || [...LENS.stats, ...LENS.models].some(([k]) => k === at);
let ready = null; const asks = document.getElementById('q').placeholder;
// Keep keyboard focus and the separate cancel control available during a single-engine job.
function holdNavigation(active) {
  const rail = document.getElementById('rail');
  if (active) rail.setAttribute('aria-disabled', 'true');
  else rail.removeAttribute('aria-disabled');
}
function blockCompetingLaunch(e) {
  if (document.getElementById('rail').getAttribute('aria-disabled') !== 'true') return;
  if (!e.target.closest?.('[data-go],[data-at]')) return;
  e.preventDefault();
  e.stopImmediatePropagation();
}
document.addEventListener('click', blockCompetingLaunch, true);
/** Take the stage. The engine's request types are read the first time. */
async function enter(place) {
  Desk.on = true; root.classList.remove('start', 'home', 'boarded'); root.classList.add('research'); document.getElementById('ask').hidden = false;
  Kit.rail(homeOf(place), !!DATA, true);
  if (!ready) { for (const id of ['panel', 'tags']) document.getElementById(id).innerHTML = ''; document.getElementById('board').hidden = true; document.getElementById('say').innerHTML = '<h1 class="big">Opening your data</h1>'; Kit.tell(null); World.label([]); World.scene({points: null, cam: Kit.view([0, 5, 12], [0, 1, 0])}); }
  holdNavigation(true);
  try {
    const workspace = await (ready ||= desk());
    holdNavigation(false);
    workspace.go(place);
  } catch (e) { holdNavigation(false); ready = null; const say = document.getElementById('say'); say.innerHTML = '<h1 class="big">Statistics could not start</h1><p></p>'; say.querySelector('p').textContent = e.message; }
}
function leave() {
  Desk.on = false; root.classList.remove('research', 'stage', 'boarded', 'home', 'split', 'mapped'); const s = document.getElementById('sheet'); s.className = ''; s.hidden = document.getElementById('grid').hidden = true;
  document.getElementById('q').placeholder = asks; if (!DATA) Bridge.start(START.error);
}
Object.assign(Desk, {enter, leave, wanted: () => knows(location.hash.slice(1))});
// Registered before the Studio's own listener, so a step back to a squad screen is handled there.
document.addEventListener('click', e => { const to = e.target.closest?.('[data-go]')?.dataset.go; if (!to) return; if (knows(to)) { enter(to); } else if (Desk.on) leave(); });
if (Desk.wanted()) addEventListener('load', () => { Kit.lamp(Kit.night()); enter(location.hash.slice(1)); });

async function desk() {
const hear = (type, f, to = document) => to.addEventListener(type, e => { if (Desk.on) f(e); });
const $ = id => document.getElementById(id), esc = s => String(s ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
const post = async body => { const a = await (await fetch('research', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)})).json(); if (typeof a.refused === 'string') throw Error(a.refused); return a; };
const show = v => v === null || v === undefined ? '' : typeof v === 'number' ? (Number.isInteger(v) ? v.toLocaleString('en-GB') : Math.abs(v) >= 1000 ? v.toFixed(0) : Math.abs(v) < .001 && v ? v.toExponential(1) : String(+v.toPrecision(4))).replace('-', '−') : typeof v === 'boolean' ? (v ? 'yes' : 'no') : String(v);
const many = (n, one, more = one + 's') => `${n.toLocaleString('en-GB')} ${n === 1 ? one : more}`, human = s => { const t = s.replaceAll('_', ' '); return t[0].toUpperCase() + t.slice(1); };
let hush; const tell = t => { $('tip').textContent = t; $('tip').hidden = false; clearTimeout(hush); hush = setTimeout(() => { $('tip').hidden = true; }, 8000); };
let START = await post({do: 'start'}), at = START.results.length && !Object.keys(START.sheets).length ? 'stats' : 'sheet', name = null, digest = null, V = null, col = null, answer = null, sql = null, file = null, busy = false;
const reload = async () => { START = await post({do: 'start'}); };

// forms -----------------------------------------------------------------------------------------------
const NAMES = {
  confirmation_flag:"Optional risk check (0 selection, 1 confirmation, one flag per scenario)",
  scenario_gain_floor:"Minimum total gain in every selection scenario",
  maximum_shortfall_probability:"Maximum probability below that floor (0 to 1)",
  independent_worlds_reviewed:"Scenarios are independent draws from the same distribution, split before choosing",
  shared_level_probability:"Prior probability of one shared level (optional, 0.001 to 0.999). Leave blank to fit only person-specific levels",
  log_ratio_reference:"Positive reference in outcome units (optional). Use natural log-ratio priors for this model",
  reference_partition:"Optional fine check (calibrate, confirm, target). Complete all following fields together",
  oldest_refinement:"Oldest matched reference resolution (optional three-level check)",
  refinement_factor:"Spacing ratio between consecutive resolutions (greater than one)",
  minimum_order:"Minimum accepted convergence order", maximum_order:"Maximum accepted convergence order",
  fusion_cutoff:"Include only readings available by this time (time column units, including diagnostics)",
  previous_refinement:"Previous refinement on paired runs",
  reference_uncertainty_bound:"Absolute fine uncertainty bound (output units)",
  discrepancy_limit:"Maximum discrepancy including uncertainty (output units)",
  fine_cost_seconds:"Fine seconds per run including refinement",
exchangeable_people_reviewed:"Global permutation test. I reviewed independence and exchangeability of complete people and events under the null. Requires two groups.",
gaussian_grid:"Use simultaneous grid limits. I assume independent people and Gaussian values at each time within group. Leave off for exploratory bands.",
landmark_error_bound:"Maximum event timing error (time column units, fixed target clock)", adjustment_graph:"Assumed arrows (X treatment, Y outcome, Z baseline). Example Z -> X, Z -> Y, X -> Y", held_out_person_flag:"Prespecified people (0 train, 1 hold out all tests)", blocks:'Block of each person, in the same order (groups only)', second:'Two levels of a second condition (groups only)', caution:'Weight of bad scenarios, 0 to 1', bad_share:'Share of scenarios that counts as bad', apart:'Two sessions to keep apart', everyone_needs:'Sessions everyone needs', gains_come_from_a_supported_model:'The gains come from a model that passed its check on later data', independent_runs:'The runs are independent, and the accurate ones were not picked by result', cheap:'Cheap model', accurate:'Accurate model (empty where not run)', quantities:'What could be measured first', carryover_bound:"Maximum residual shift after either condition (outcome units, optional balanced hierarchy)", population_prior_sd:'Population prior SD (optional balanced crossover)', independent_studies:'I checked for overlapping participants and dependent studies', bias_bound:'Absolute bias bound in outcome units', known_day:'Day the observation became available', daily_dose:'Daily dose (ratio)', body_mass: 'Measured mass at each visit (kg)', observed_exposure: 'Recorded exposure at each visit', maximum_gap_seconds: 'Largest allowed gap (seconds)', outcomes: 'What was measured', moderators: 'What may change the response', smallest: 'Smallest difference that matters', do: 'Step', on: 'Match rows by', by: 'Grouped by', keep: 'Keep rows where', where: 'Remove rows where', to: 'New name or unit', how: 'How', log: 'Work with logarithms (percentages, power relations)', ranks: 'Use ranks instead of values', own_slopes: 'Each person may respond differently', serial: 'Tests close in time resemble each other', ahead: 'Forecast after the last test, separated by commas', terms: 'Explained by', equal: 'Held equal', within: 'Same', rows: 'Rows in a running mean', formula: 'Formula, such as force / body_mass', values: 'Values', reason: 'Why', op: 'Test', exposures: 'What persons were exposed to', exposure_sheet: 'Where exposure is recorded', no_short_tiredness: 'I know that this exposure leaves no short tiredness', question: 'Question', results: 'Results', conclusion: 'Your conclusion', alternatives: 'What else could explain it', next_step: 'Next step', design: 'Design', conditions: 'Two conditions, the comparison first', persons: 'Persons, separated by commas', pairs: 'Sessions with each condition, per person', noise: 'Scatter of one test (typical error)', between: 'SD between persons, or of their own responses', measurement_dates: 'Measurement dates in session order (YYYY-MM-DD, comma separated)', washout_days: 'Minimum gap between sessions in days', masking_confirmed: 'The registered masking was maintained', masking: 'Who was blinded', rest: 'How carry-over is controlled', session: 'Column with the session number', received: 'Column with the condition really given', goal: 'The outcome should be', phases: 'Phases', limits: 'Limits, percent of usual', worlds: 'Plan for this worst share of possible worlds (1 is all)', guards: 'Other models that must not suffer', exposure: 'Exposure (empty: all)', lowest: 'Lowest', highest: 'Highest', average_from: 'Average at least', average_to: 'Average at most', step: 'Largest step between phases', least: 'Change at least', most: 'Change at most', each: 'Percent for each exposure, one per line: name = percent', fades_from: 'Shortest fading time, days', fades_to: 'Longest fading time, days', own_response: 'Each person may respond differently', shared: 'Same effect for everybody', trend: 'A steady trend over the whole time', drift: 'Slow drift that nothing explains', hold_out: 'Latest tests kept aside to judge it (share)', days: 'Days', percent: 'Percent of usual', at: 'Best intensity for these durations, separated by commas', only: 'Only this exposure', who: 'Persons, separated by commas', plans: 'Plans. The first is the comparison.', accept_exploratory: 'Allow plans outside the recorded range (exploratory)'}, WORDS = {is: 'is', is_not: 'is not', less: 'is less than', at_most: 'is at most', more: 'is more than', at_least: 'is at least', in: 'is one of', not_in: 'is none of', missing: 'is missing', present: 'is present'};
const ADVANCED = {measurement_value:'Compare measurement costs', random_slopes:'Compare individual slope forecasts', decimate:'Filter and reduce sample rate', trace_projection:'Evaluate held-out traces', drift_alignment:'Bound clock drift', sequential:'Two-decision treatment contrast', new_participant:'Forecast a new participant', cohort_forecast:'Cohort forecast at cutoff', aipw:'Two-fold adjusted contrast', paired_curve:'Paired simultaneous intervals', checked_exposure:'Check exposure model calibration', growth:'Smooth growth across people', alignment:'Align sampled signals', synthesis:'Evidence synthesis', paired_agreement:'Repeated paired agreement', standardize:'Standardized exposure contrast', functional:'Functional PCA', exposure_twin:'Exposure and latent state'};
Object.assign(ADVANCED, START.titles);
// Methods with cards of their own. Every other one stands on the stage alone.
const OWN = new Set('measurement_value random_slopes trace_projection decimate drift_alignment sequential new_participant cohort_forecast growth exposure_twin paired_curve functional'.split(' '));
const TITLES = {...ADVANCED, describe: 'Describe', count: 'Count', relate: 'Relate two or more', compare: 'Compare groups or conditions', adjust: 'Compare groups, others held equal', place: 'One person against others alike', regress: 'Regression', mixed: 'Mixed model, repeated tests', reliability: 'Test-retest reliability', reduce: 'Principal components', trend: 'One person over time', capacity: 'Critical power or speed', respond: 'Who responds more', visits: 'Change across visits', trace: 'Processed force or velocity trace'};
const STEP = {rename: 'Rename a column', describe: 'Set type, role or unit', convert: 'Convert a unit', filter: 'Keep some rows', exclude: 'Leave rows out, with a reason', derive: 'New column from a formula', across: 'New column along time', recode: 'Replace values', fill: 'Fill missing values', combine: 'Add columns of another sheet', stack: 'Add rows of another sheet', longer: 'Columns to rows', summarise: 'Summarise', sort: 'Sort', keep: 'Keep some columns'};
const flat = (s, root) => { while (s.$ref) s = {...root.$defs[s.$ref.split('/').at(-1)], ...s, $ref: undefined}; if (s.anyOf) { const real = s.anyOf.filter(x => x.type !== 'null'); if (real.length === 1) return {...flat(real[0], root), optional: true}; if (real.some(x => x.enum)) return {type: 'string', enum: real.flatMap(x => x.enum || [x.const]), optional: true}; return {type: 'value', optional: s.anyOf.length > real.length}; } return s; };
let port = null; // a result table that the next workflow step will read instead of the sheet
const columns = () => Object.entries((port && at === 'stats' ? port : V)?.columns || {}), numeric = c => ['number', 'integer'].includes(c[1].type);
const pick = (opts, sel, empty) => (empty !== undefined ? `<option value="">${empty}</option>` : '') + opts.map(([v, t]) => `<option value="${esc(v)}"${String(v) === String(sel ?? '') ? ' selected' : ''}>${esc(t)}</option>`).join('');
const categoryColumn = ([,c]) => ['category','integer','boolean'].includes(c.type);
const WANT = {held_out_person_flag: c => c[1].type === "integer", body_mass: numeric, observed_exposure: numeric, outcome: numeric, outcomes: numeric, exposures: numeric, moderators: c => !['subject', 'time'].includes(c[1].role) && !/date/.test(c[1].type), session: categoryColumn, scenario: categoryColumn, received: c => c[1].type === 'category', intensity: numeric, duration: numeric, terms: () => true, trials: categoryColumn, by: categoryColumn, within: c => categoryColumn(c) && c[1].role !== 'subject', shared: c => !['subject', 'time'].includes(c[1].role) && !/date/.test(c[1].type), equal: c => c[1].role !== 'subject' && !/date/.test(c[1].type)};
/** One field of a request type. `data-kind` says how to read it back. */
function field(key, s, root, need, given) {
  s = flat(s, root);
  if (s.const !== undefined) return key === 'correction_seconds'
    ? `<p class="fine" data-fixed="${key}">${esc(NAMES[key] || human(key))} · ${esc(s.const)} (fixed)</p>` : '';
  const label = NAMES[key] || human(key), opt = !need && !('default' in s && s.default !== null), v = given ?? s.default, a = `data-f="${key}"`;
  const cols = (['only', 'exposure'].includes(key) && [START.project, START.search].includes(root) ? model.body.exposures.map(n => [n, {}]) : key === 'column' && root === START.fit && other ? Object.entries(other) : columns()).filter(c => (root === START.fit && key === 'column' ? numeric : root === START.judge && key === 'session' ? x=>x[1].type==='integer' : root !== START.steps && WANT[key] || (() => true))(c)).map(([name,meta]) => [name, [name,meta.unit,meta.role].filter(Boolean).join(' · ')]), box = (html, kind) => `<label ${a} data-kind="${kind}"><span>${esc(label)}${opt ? '<small class="hint">optional</small>' : ''}</span>${html}</label>`;
  if (s.ref === 'model') return box(`<select>${pick(Object.entries(START.models).filter(([n]) => n !== model?.body.name).map(([n, q]) => [q[0].digest, n]), given)}</select>`, 'text');
  if (s.ref === 'column') return box(`<select>${pick(cols, given ?? (key === 'column' ? col : opt ? '' : (key === 'outcome' && cols.find(([c]) => columns().find(x => x[0] === c)?.[1].role === 'outcome') || key === 'by' && cols.find(([c]) => ['group', 'condition'].includes(columns().find(x => x[0] === c)?.[1].role)) || cols[0])?.[0]), opt ? 'none' : undefined)}</select>`, 'text');
  if (s.ref === 'sheet') return box(`<select>${pick(Object.entries(START.sheets).filter(([n]) => n !== name).map(([n, r]) => [r[0].digest, n]), given, s.optional ? 'in this sheet' : undefined)}</select>`, 'text');
  if (key === 'unit' || key === 'to' && root.properties === undefined && s.maxLength === 80 && given === undefined) return box(`<input list="units" autocomplete="off" value="${esc(v)}">`, 'text');
  if (key === 'subject') return box(`<input autocomplete="off" list="people" value="${esc(v)}">`, 'text');
  if (s.enum) return box(`<select>${pick(s.enum.map(x => [x, key === 'op' && WORDS[x] || human(String(x))]), v, opt ? 'leave as it is' : undefined)}</select>`, 'text');
  if (s.type === 'boolean') return `<label class="tick" ${a} data-kind="bool"><input type="checkbox"${v ? ' checked' : ''}>${esc(label)}</label>`;
  if (s.type === 'number' || s.type === 'integer') {
    const limits = [['minimum','min'],['maximum','max']].map(([key,attr])=>Number.isFinite(s[key]) ? ' '+attr+'="'+s[key]+'"' : '').join('');
    const hints = [['minimum','≥'],['maximum','≤'],['exclusiveMinimum','>'],['exclusiveMaximum','<']]
      .filter(([key])=>Number.isFinite(s[key])).map(([key,sign])=>sign+' '+s[key]);
    return box(`<input type="number" step="${s.type === 'integer' ? 1 : 'any'}" value="${esc(v)}"${limits}${need && !s.optional ? ' required' : ''}>${hints.length ? '<small class="hint">'+esc(hints.join(', '))+'</small>' : ''}`, 'number');
  }
  if (s.type === 'array') { const it = flat(s.items, root);
    if (it.ref === 'column' && Array.isArray(given)) {
      // Preserve the order of saved terms, including the primary random slope.
      const rank = name => given.includes(name) ? given.indexOf(name) : given.length;
      cols.sort(([a],[b])=>rank(a)-rank(b));
    }
    if (it.ref === 'column') return `<fieldset ${a} data-kind="ticks"><legend>${esc(label)}</legend><div class="ticks">${cols.map(([c,text]) => `<label><input type="checkbox" value="${esc(c)}"${given?.includes(c) ? ' checked' : ''}>${esc(text)}</label>`).join('')}</div></fieldset>`;
    if (it.type === 'object') { const one = g => `<div>${group(it, root, g)}<button type="button" class="less" data-less aria-label="Remove this one">Remove</button></div>`, all = given?.length ? given : s.default?.length ? s.default : s.minItems || key === 'exposures' ? [{}] : []; return `<fieldset ${a} data-kind="many"><legend>${esc(label)}</legend><div class="many" data-least="${s.minItems || 0}">${all.map(one).join('')}</div><template>${one({})}</template><button type="button" class="quiet" data-more="${key}">${all.length ? 'Add another' : 'Add one'}</button></fieldset>`; }
    return box(`<input autocomplete="off" value="${esc((v || []).join(', '))}">`, it.type === 'string' ? 'words' : 'numbers'); }
  if (s.type === 'object') return box(`<textarea placeholder="${key === 'each' ? 'minutes = 120' : 'old spelling = new spelling'}">${esc(assignmentText(v))}</textarea>`, 'pairs');
  return box(`<input autocomplete="off" value="${esc(v)}">`, s.type === 'value' ? 'value' : 'text');
}
const CORE = new Set(['exposures', 'pairs', 'by', 'unit', 'exposure_sheet']); // optional, but never folded away
/** What a request needs comes first; three or more optional fields fold away until they are wanted. */
const group = (s, root, given = {}, hide = []) => { const need = [], more = []; for (const [k, x] of Object.entries(s.properties)) if (!hide.includes(k)) { const html = field(k, x, root, s.required?.includes(k), given?.[k]); if (html) (s.required?.includes(k) || given?.[k] !== undefined || CORE.has(k) ? need : more).push(html); }
  return `<div data-group>${need.join('')}${more.length > 2 && need.length ? `<details class="more"><summary>${more.length} more choices</summary>${more.join('')}</details>` : more.join('')}</div>`; };
function assignmentText(mapping) {
  const quote = x => /[="\n\r]/.test(x) || x.trim()!==x || !x ? JSON.stringify(x) : x;
  return Object.entries(mapping || {}).map(([k,v])=>quote(k)+' = '+quote(String(v))).join('\n');
}
function assignments(text) {
  const values = new Map();
  for (const [i,raw] of text.split('\n').entries()) {
    if (!raw.trim()) continue;
    const pair = raw.match(/^\s*("(?:[^"\\]|\\.)*"|[^"=]+?)\s*=\s*("(?:[^"\\]|\\.)*"|[^"]+?)\s*$/);
    const decode = s => s.startsWith('"') ? JSON.parse(s) : s.trim();
    if (!pair) throw Error('Line '+(i+1)+' needs a name = value pair.');
    const name=decode(pair[1]), value=decode(pair[2]);
    if (!name || (!value && pair[2]!=='""') || values.has(name)) throw Error('Check the name and value on line '+(i+1)+'. Use each name once.');
    values.set(name,value);
  }
  return Object.fromEntries(values);
}
hear('submit', event => {
  for (const input of event.target.querySelectorAll('[data-kind="pairs"] textarea')) {
    try { assignments(input.value); }
    catch (error) {
      event.preventDefault(); event.stopImmediatePropagation();
      input.closest('details')?.setAttribute('open','');
      input.setCustomValidity(error instanceof SyntaxError ? 'Check the quoted spelling.' : error.message);
      input.reportValidity(); input.setCustomValidity('');
      return;
    }
  }
});
function read(el) { const out = {}; for (const f of el.querySelectorAll(':scope > [data-f], :scope > details > [data-f]')) { const k = f.dataset.f, i = f.querySelector('input,select,textarea'), v = i?.value.trim(); switch (f.dataset.kind) {
  case 'bool': out[k] = i.checked; break; case 'number': if (v !== '') out[k] = +v; break; case 'ticks': { const t = [...f.querySelectorAll('input:checked')].map(x => x.value); if (t.length) out[k] = t; break; }
  case 'many': out[k] = [...f.querySelectorAll(':scope>.many>div>[data-group]')].map(read); break; case 'numbers': out[k] = v ? v.split(/[,;\s]+/).map(Number) : []; break; case 'words': if (v) out[k] = v.split(/\s*,\s*/).filter(Boolean); break; case 'pairs': if (v) out[k] = assignments(v); break;
  case 'value': if (v !== '') { const c = out.column && V.columns[out.column]?.type, one = x => c === 'number' || c === 'integer' ? (x === '' ? null : +x) : x; out[k] = ['in', 'not_in'].includes(out.op) ? v.split(',').map(x => one(x.trim())) : one(v); } break; default: if (v !== '') out[k] = v; } } return out; }
const variants = (root, key) => { const u = root.discriminator ? root : root.$defs ? flat(root.properties[key], root) : root; return Object.fromEntries(Object.entries(u.discriminator.mapping).map(([k, ref]) => [k, root.$defs[ref.split('/').at(-1)]])); };
const STEPS = variants(START.steps), METHODS = variants(START.methods, 'run');

// the sheet -------------------------------------------------------------------------------------------
const RH = 30, PAGE = 200, MOST = 12e6; let HEAD = 92, pages = new Map(), cell = [0, 0];
const total = () => (sql ? sql.head.length : V?.found ?? 0), rowsHigh = () => Math.min(total() * RH, MOST);
let sheetRequestNumber = 0;
async function open(d, keep) {
  const ticket = ++sheetRequestNumber;
  const next = await post({do:'ask', capability:'view_sheet', request:{sheet:d, limit:PAGE}});
  if (ticket !== sheetRequestNumber) throw Error('Another sheet was requested.');
  if (next.sheet !== d || !next.columns || !Array.isArray(next.head)) throw Error('The requested revision was not returned.');
  const selected = keep && Object.hasOwn(next.columns,col) ? col : Object.keys(next.columns)[0];
  recordingView=null; port = null; if (digest !== d) answer=null; digest = d; sql = null; pages = new Map([[0,next]]);
  V = next; name = V.name; col = selected; cell = [0,0];
}
async function want(p) {
  const cache = pages, sheet = digest;
  if (cache.has(p) || sql) return;
  cache.set(p,null);
  try {
    const page = await post({do:'ask', capability:'view_sheet', request:{sheet, offset:p*PAGE, limit:PAGE}});
    if (cache !== pages || sql) { cache.delete(p); return; }
    if (page.sheet !== sheet || page.found !== V.found || !Array.isArray(page.head))
      throw Error('The page does not belong to the open sheet.');
    cache.set(p,page);
    for (const [key,value] of cache) {
      if (cache.size <= 8) break;
      if (value && key !== p) cache.delete(key);
    }
    fill();
  } catch (e) {
    cache.delete(p);
    if (cache === pages && !sql) tell(e.message);
  }
}
const row = i => { if (sql) return [i + 1, sql.head[i]]; const p = Math.floor(i / PAGE), g = pages.get(p); if (!g) { want(p); return [null, null]; } const k = i - p * PAGE; return [g.numbers ? g.numbers[k] : i + 1, g.head[k]]; };
/** How the values of a column are spread: from lowest to highest, or the most common categories first. */
const shape = (n, h = 30) => { const q = V.quality.columns.find(c => c.name === n); return q?.bins && !identityField(q) ? micro.bars({v: q.bins, h, tint: () => n === col ? INK[1] : MUTE, label: `Spread of ${n}`}) : ''; };
/** Describe, as cards: every column has its own unit, so every column gets its own small scale. */
const studyGroups = {
  'Individual trajectories':['trend','interrupted','growth','change_point'],
  'Multimodal twins':['sensor_fusion','learned_twin','exposure_twin','checked_exposure'],
  'Cohort validation':['random_slopes','cohort_forecast','new_participant','mixed','bayesian_persons'],
  'Measurement and calibration':['paired_agreement','device_drift','drift_alignment','alignment','reliability'],
  'Functional signals':['trace','functional','paired_curve','registered_curves','trace_projection','decimate'],
  'Sport performance':['capacity','load_velocity','work_balance','heart_variability'],
  'Planning under uncertainty':['timetable','input_shares','multifidelity','information_value','measurement_value'],
  'Intervention assumptions':['standardize','aipw','sequential','hidden_cause','negative_control','missing_outcomes']
};
function missingInputs(id) {
  const spec=START.requirements?.[id], notes=[];
  if (!spec) return notes;
  if (spec.worker && !START.engines.some(e=>e.engine===spec.worker && e.available)) notes.push(spec.worker==='r'?'R worker unavailable':'Julia worker unavailable');
  for (const role of spec.roles) if (!columns().some(([,field])=>field.role===role)) notes.push('Assign '+role+' role');
  return notes;
}
function studyTasks(groups=Object.keys(studyGroups)) {
  if (!V) return '<button class="quiet" data-at="sheet">Choose a sheet</button>';
  return `<div class="rule"><h2>Use ${esc(name)}</h2><p class="fine">${esc(V.origin)} · ${digest.slice(0,12)} · ${many(V.rows,'row')}</p>
    ${groups.map(title=>`<details><summary>${esc(title)}</summary><div class="shelf">
      ${studyGroups[title].filter(k=>METHODS[k]).map(k=>`<button data-study-method="${k}">${esc(TITLES[k])}<small>${esc(missingInputs(k).join(' · ') || METHODS[k].description || '')}</small></button>`).join('')}</div></details>`).join('')}</div>`;
}
function methodContext(id, result) {
  const ctx=result?.source_context;
  const prior=result?.sheet || result?.request?.sheet;
  const source=prior || digest, stale=prior && (digest!==prior || ctx?.current===false);
  const notes=stale?[]:missingInputs(id);
  const info=ctx?Object.entries(ctx.columns):stale?[]:columns().filter(([,c])=>c.role && c.role!=='note');
  const fields=info.map(([key,c])=>`<li>${esc(human(c.role || c.type))} · ${esc(key)} ${esc(c.unit||'')}</li>`).join('');
  return `<details${notes.length||stale?' open':''}><summary>${result?.digest?'Frozen result':result?'Preview':'Study inputs'} · ${esc(source?.slice(0,12)||'workflow')}</summary>
    ${stale?'<p role="alert">This result belongs to a different revision. Check its original request before using the current sheet.</p>':''}
    ${ctx?`<p>Source sheet · ${esc(ctx.name)} · ${esc(ctx.origin)} · ${many(ctx.rows,'row')}</p>
      ${Object.keys(ctx.scope).length?`<pre style="white-space:pre-wrap">${esc(JSON.stringify(ctx.scope,null,2))}</pre>`:''}`:stale?'':port?'<p>Input is a result table from a previous step.</p>':V?`<p>Current sheet · ${esc(name)} · ${esc(V.origin)} · ${many(V.rows,'row')}</p>`:''}
    ${fields?'<ul>'+fields+'</ul>':''}
    ${notes.length?'<p>'+esc(notes.join(' · '))+'</p>':'<p>The engine checks the selected values and design when you calculate.</p>'}
    ${result?`<p>${esc(result.method)} · ${esc(result.model_version||result.status||'See evidence for provider details')}</p>
      ${Number.isFinite(result.persons)?'<p>'+many(result.persons,'person')+'</p>':''}
      <details><summary>Request and provider records</summary><pre style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(JSON.stringify({request:result.request,providers:result.providers,worker:result.worker},null,2))}</pre></details>`:''}
  </details>`;
}
const formDrafts = new Map();
function chooseStudyMethod(id) {
  if (!V || !METHODS[id]) return;
  const draft=formDrafts.get(digest+'/'+id), field=V.columns[col];
  at='stats'; chose=true; mapping=false; port=null; answer=null; method=id;
  given=draft || (field && !['subject','time','id'].includes(field.role) && numeric([col,field]) && METHODS[id].properties.outcome ? {outcome:col} : {});
  recordingView=null;
}
function scientificPanels(r) {
  const data=r?.panels;
  if (!data || data.schema!=='scientific-panels/1' || data.method!==r.method || r.withdrawn?.length || r.estimates_withheld ||
      !Array.isArray(data.plots)) return '';
  const plots=data.plots.map(scientificPlot).join('');
  if (plots && r.method === 'heart_variability' && r.model_version === 'rr-welch/1')
    return spectrumCheck(r)+plots;
  if (plots && r.method === 'work_balance') return recoveryCheck(r)+plots;
  return plots && ['aipw','standardize','sequential'].includes(r.method) ? plots+sensitivityBounds(r) : plots;
}
function spectrumCheck(r) {
  const table=r.tables?.at(-2);
  if (table?.head?.join('|')!=='Frequency (Hz)|Density (ms²/Hz)' || !Array.isArray(table.rows) ||
      table.rows.length!==44 || !table.rows.every((v,i)=>Array.isArray(v) && v.length===2 &&
        Number.isFinite(v[0]) && Math.abs(v[0]-(i+5)/120)<1e-12 && Number.isFinite(v[1]) && v[1]>=0)) return '';
  const peak=table.rows.reduce((best,row)=>row[1]>best[1]?row:best);
  if (!peak[1]) return '';
  const near=Math.abs(peak[0]-.15)<=1/120+1e-12;
  return card({name:'Highest measured spectral bin',value:show(peak[0]),unit:' Hz',
    note:near?'Near the 0.15 Hz boundary. Power can spread across both bands. Avoid assigning the peak to one band.':
      'A 120 s segment separates bins by 1/120 Hz. Nearby frequencies can share power.',
    foot:'Interpolation can attenuate higher frequencies. Overlapping segments share beats.'});
}
function recoveryCheck(r) {
  const d=r.diagnostics, q=d?.recovery;
  if (d?.schema!=='validation-summary/1' || d.method!==r.method || !q ||
      !Number.isInteger(q.count) || q.count<2 || !Number.isInteger(q.outside) || q.outside<0 || q.outside>q.count ||
      ![q.personal,q.reference].every(x=>Number.isFinite(x) && x>=0)) return '';
  const warning=q.outside===q.count ? 'Every later observation fell outside its interval. Do not transfer this fit to later trials.' :
    q.outside ? 'Review the missed trials and any changes in recovery conditions.' :
    'This check cannot establish a stable recovery rate.';
  return card({name:'Later trials outside 95% prediction limits',value:String(q.outside)+' of '+q.count,
    unit:'',note:warning+' Median absolute error in J, individual '+show(q.personal)+', unit speed '+show(q.reference)+'.'});
}
function sensitivityBounds(r) {
  const d=r.diagnostics, b=d?.sensitivity;
  if (d?.schema!=='validation-summary/1' || d.method!==r.method || !b ||
      !Number.isFinite(b.lower) || !Number.isFinite(b.upper) || b.lower>b.upper ||
      r.estimates_withheld || r.withdrawn?.length) return '';
  return card({name:'Sensitivity range', value:show(b.lower)+' to '+show(b.upper),
    unit:esc(r.panels.plots[0].unit||''),
    note:Object.entries(b.assumptions).map(([name,value])=>esc(name)+' '+show(value)).join(' · '),
    foot:'Depends on the stated bounds. Unmeasured bias can invalidate the contrast.'});
}
function adjustmentView(r) {
  const graph = r.adjustment_graph;
  if (r.withdrawn || !['standardize','aipw'].includes(r.method) || graph?.schema !== 'baseline-backdoor/1') return '';
  const key = ['X','Y','Z'].map(k => k + ' = ' + esc(graph.mapping[k])).join(' · ');
  const arrows = graph.edges.map(([a,b]) => esc(a) + ' → ' + esc(b)).join(', ');
  return `<details><summary>Baseline adjustment under the assumed graph</summary><p>${key}</p><p>${arrows}</p><p>Z blocks the back-door paths in this graph. The data cannot verify the arrows or rule out omitted causes.</p></details>`;
}

function scientificPlot(p) {
  if (!p || !['forest','series'].includes(p.kind) || !Array.isArray(p.points) || !p.points.length) return '';
  const forest=p.kind==='forest', all=p.points;
  if (!all.every(q=>q && Number.isFinite(q.x) && [q.estimate,q.observation].every(v=>v===null || Number.isFinite(v)))) return '';
  const level=Number.isFinite(p.level) && p.level>0 && p.level<1 && p.interval;
  const bounded=q=>level && Number.isFinite(q.estimate) && Number.isFinite(q.lower) && Number.isFinite(q.upper) && q.lower<=q.upper;
  const values=all.flatMap(q=>[q.estimate,q.observation,...(bounded(q)?[q.lower,q.upper]:[])]).filter(Number.isFinite);
  if (!values.length) return '';
  const lo=values.reduce((a,b)=>Math.min(a,b)), hi=values.reduce((a,b)=>Math.max(a,b));
  const min=all.reduce((a,q)=>Math.min(a,q.x),Infinity), max=all.reduce((a,q)=>Math.max(a,q.x),-Infinity);
  const a=forest?165:86, b=544, end=forest?24+Math.min(all.length,40)*28:212;
  const scale=(v,l,h,start,stop)=>start+(stop-start)*(l===h ? .5 : (v-l)/(h-l));
  const x=v=>scale(v,forest?lo:min,forest?hi:max,a,b), y=v=>scale(v,lo,hi,end-12,20);
  const unit=p.unit?' ('+p.unit+')':'', dots=all.some(q=>Number.isFinite(q.observation));
  const rows=forest?all.slice(0,40):all.filter((_,i)=>i%Math.ceil(all.length/800)===0 || i===all.length-1);
  const marks=rows.map((q,i)=>{
    const row=18+28*i, pos=v=>forest?[x(v),row]:[x(q.x),y(v)];
    const mark=(v,observed)=>{
      if (!Number.isFinite(v)) return '';
      const [cx,cy]=pos(v);
      return observed ? `<rect x="${cx-3}" y="${cy-3}" width="6" height="6" fill="none" stroke="currentColor"/>`
        : `<circle cx="${cx}" cy="${cy}" r="${forest?4:2.6}" fill="${INK[1]}"/>`;
    };
    let span='';
    if (bounded(q)) {
      const [x1,y1]=pos(q.lower),[x2,y2]=pos(q.upper);
      span=`<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${INK[1]}" stroke-width="2" opacity=".55"/>`;
    }
    const label=String(q.label);
    const detail=[label,Number.isFinite(q.estimate)?'Estimate '+q.estimate:'Estimate unavailable',bounded(q)?q.lower+' to '+q.upper:'',Number.isFinite(q.observation)?'Observed '+q.observation:''].filter(Boolean).join(' · ');
    return `<g><title>${esc(detail)}</title>${forest?`<text x="2" y="${row+5}">${esc(label.length>18?label.slice(0,17)+'…':label)}</text>`:''}${span}${mark(q.estimate,false)}${mark(q.observation,true)}</g>`;
  }).join('');
  const axis=forest?'':`<text x="78" y="25" text-anchor="end">${show(hi)}</text>${lo===hi?'':'<text x="78" y="204" text-anchor="end">'+show(lo)+'</text>'}`;
  const legend=['Dots show estimates',dots?'Squares show observations':'',rows.some(bounded)?'Lines show '+p.interval+' '+show(100*p.level)+'% intervals':'',rows.length<all.length?(forest?'First ':'Sample of ')+rows.length+' of '+all.length+' points. All values in Numbers':''].filter(Boolean).join('. ');
  return `<div class="card" style="grid-column:1/-1"><span class="top"><b>${esc(p.title+unit)}</b></span>
    <svg role="img" aria-label="${esc(p.title+unit+'. '+legend)}" width="100%" viewBox="0 0 570 ${end+49}">
    <g fill="currentColor" font-size="14">${axis}${marks}
      <path d="M${a} ${end}H${b}" stroke="currentColor" opacity=".4"/>
      <text x="${a}" y="${end+19}">${show(forest?lo:min)}</text>
      <text x="${b}" y="${end+19}" text-anchor="end">${show(forest?hi:max)}</text>
      <text x="315" y="${end+40}" text-anchor="middle">${esc(p.axis)}</text>
    </g></svg><p class="fine">${esc(legend)}</p></div>`;
}
function observed(r) {
  if (r?.withdrawn?.length || r?.estimates_withheld) return '';
  if (ADVANCED[r?.method]) {
    const t = r.tables[0], last = r.tables.at(-1);
    if (r.method==='measurement_value') {
      const limits = last.rows[0];
      return card({name:'No-test expected utility',value:show(limits[0]),note:esc(last.title),
        foot:'Perfect information gain '+show(limits[1])+'. Assumes independent readings in each state.'}) +
        t.rows.slice(1).map(row=>card({name:row[0]===1?'One reading':show(row[0])+' readings',
          value:show(row[3]),note:'Net value after cost',
          foot:'Gross '+show(row[1])+' · cost '+show(row[2])+' · simulation SE '+show(row[5])})).join('');
    }
    const summary=r.diagnostics;
    if (['random_slopes','trace_projection','drift_alignment'].includes(r.method) &&
        (summary?.schema!=='validation-summary/1' || summary.method!==r.method)) return '';
    if (r.method==='random_slopes') {
      return card({name:'Population slope',note:esc(t.title),value:show(summary.slope),
        foot:'Conditional 95% interval '+range(summary.low,summary.high)}) +
        summary.gains.map(({group,count,gain})=>card({
          name:group==='returning'?'Returning participants':'Unseen participants',value:show(gain),
          note:'Mean log score gain · '+count+' evaluated',
          foot:'Positive favors individual slopes over the shared trend on these observations.'
        })).join('') + card({name:'Predictive checks',note:'Prior tail '+show(summary.prior),
          foot:'Replicated residual tail '+show(summary.residual)+'. Check calibration before interpretation.'});
    }
    if (r.method==='trace_projection') {
      return summary.errors.map(({label,value})=>card({name:esc(label),value:show(value),note:esc(last.title),
        foot:'Average over '+summary.count+' held-out traces. Each score uses the whole trace.'})).join('');
    }
    if (r.method==='decimate') return card({name:'Filtered samples',value:show(t.rows.length),note:esc(t.head[2]),
        foot:'Offline only. Look-ahead '+show(last.rows[0][2])+' seconds.'}) +
      card({name:'Masked times',value:show(r.tables[1].rows.length),
        foot:'Open Numbers for gaps, edges, original indices and availability times.'});
    if (r.method==='drift_alignment') return card({name:'Aligned samples',value:show(summary.aligned),
        foot:show(summary.markers)+' synchronization markers. Only stable brackets are included.'}) +
      card({name:'Maximum timing span',value:show(summary.span_ms),side:'ms',
        foot:'Full feasible clock range. Open Numbers for physical times and source rows.'});
    if (r.method==='sequential') return card({name:esc(t.title),value:show(t.rows[0][0]),
        foot:'Conditional 95% interval '+range(t.rows[0][2],t.rows[0][3])}) +
      card({name:esc(last.title),note:range(last.rows[0][2],last.rows[0][3]),
        foot:'Depends on your missing-outcome and bias bounds. Hidden bias can invalidate the contrast.'});
    if (r.method==='new_participant') return last.rows.filter(row=>row[1]==='Mixture').map(row=>
      card({name:esc(row[0])+' · peer forecast',value:show(row[3]),foot:'Observed '+show(row[2])+' · log loss '+show(row[6])+' nats. Standardized units.'})).join('') +
      '<p class="fine">Only peers contributed outcomes to the fit. Numbers compares dose shapes and baselines. A single reading cannot establish the shape of a response.</p>';
    if (r.method==='cohort_forecast') return card({name:'Other participants',value:show(t.rows[0][0]),foot:'Only earlier records inform the shared slope.'}) +
      last.rows.filter(row=>row[1]==='Partial pooling').map(row=>card({name:esc(row[0])+' · partial pooling',value:show(row[3]),foot:'Observed '+show(row[2])+' · log loss '+show(row[6])+' nats. Standardized units.'})).join('') +
      '<p class="fine">Numbers compares models and point baselines at this cutoff. One reading cannot establish a preferred model.</p>';
    if (r.method==='growth' && r.model_version!=='conditional-growth-mh/1') return card({name:'Shared mean over days',note:esc(last.title),plot:micro.line({v:last.rows.map(row=>row[1]),label:'Population growth curve',tint:INK[1]}),foot:r.estimates?.level ? 'Open Numbers for pointwise intervals and the second basis fit.' : 'No intervals displayed. Inspect diagnostics and the second basis fit.'}) +
      t.head.map((name,i)=>card({name:esc(name),value:show(t.rows[0][i]),foot:esc(t.title)})).join('');
    if (r.method==='exposure_twin') return t.rows.map(row=>card({name:esc(row[0]),value:show(row[1]),foot:'95% '+range(row[2],row[3])})).join('') +
      card({name:'Filtered state', note:'Ordered updates', plot:micro.dots({v:last.rows.map(row=>row[5]),zero:0,tint:signs,label:'Updated latent state'}),foot:'Numbers lists event and knowledge times.'});
    if (r.method==='paired_curve') return card({name:esc(t.title),note:'Outcome minus baseline',plot:micro.dots({v:t.rows.map(row=>row[1]),zero:0,tint:signs,label:'Paired mean by registered time'}),foot:'Numbers shows simultaneous intervals and physical times.'});
    if (r.method==='functional') return card({name:'Leading functional mode',value:show(100*last.rows[0][0]),side:'%',plot:micro.dots({v:t.rows.map(row=>row[2]),zero:0,tint:signs,label:'Leading mode in time order'}),foot:'Open Numbers for original physical times.'});
    return t.head.map((name,i)=>card({name:esc(name),value:show(t.rows[0][i]),foot:esc(t.title)})).join('');
  }
  if (r?.method === 'visits') {
    const [n, mean, sd, low, high] = r.tables[0].rows[0];
    return card({name: esc(r.tables[0].title), note: many(n, 'person'), value: show(mean), side: 'mean',
      plot: micro.dots({v: r.tables[1].rows.map(x => x[6]), zero: 0, tint: signs, label: 'Observed changes by person'}),
      foot: low === null ? 'Interval withheld. See the conduct notes.' : '95% interval ' + range(low, high)});
  }
  if (r?.method === 'trace') {
    const t = r.tables[0];
    return t.rows.slice(0, 12).map(x => card({name: esc(x[0]) + ' · ' + esc(x[1]), note: esc(t.title),
      value: show(x[6]), side: 'time mean', foot: esc(t.head[8]) + ' ' + show(x[8]) + ' · ' + x[2] + ' samples'})).join('');
  }
  return null;
}
function described(r) {
  const d=r.description;
  if (d?.schema!=='description/1' || r.withdrawn?.length || r.estimates_withheld) return '';
  return d.items.map(({column,unit,groups})=>{
    const name=esc(column), u=esc(unit||''), valid=groups.filter(g=>Number.isFinite(g.row_mean));
    if (!valid.length) return card({name,value:'–',foot:'No values'});
    if (!d.by) {
      const g=valid[0];
      return card({name,unit:u,note:many(g.rows,'row'),value:show(g.row_mean),side:'row mean',
        plot:r.sheet===digest ? shape(column,44) : '',
        foot:show(g.minimum)+' to '+show(g.maximum)+', SD '+show(g.sd)+', '+show(g.missing)+' missing'+
          (g.person_mean_95?' · Mean of persons, 95% interval '+g.person_mean_95.map(show).join(' to '):'')});
    }
    const means=valid.map(g=>g.row_mean);
    return card({name,unit:u,note:many(valid.length,'group'),value:show(Math.min(...means))+' to '+show(Math.max(...means)),
      plot:scientificPlot({kind:'forest',axis:'',title:'Row means by '+d.by,unit,points:valid.map((g,i)=>({
        x:i,label:g.group,estimate:g.row_mean,observation:null,lower:null,upper:null}))}),
      foot:groups.some(g=>g.person_mean_95)?'Numbers lists separate intervals for the mean of persons.':''});
  }).join('');
}
function grid() { const g = $('grid'), names = sql ? sql.columns.map(c => [c, null]) : columns(); g.hidden = !(at === 'sql' ? sql : at === 'sheet' && V && !file && !recordingView); if (g.hidden) return; g.setAttribute('aria-rowcount', total() + 1); g.setAttribute('aria-colcount', names.length);
  HEAD = sql ? 52 : 92; g.classList.toggle('bare', !!sql); const sub = c => c ? [c.unit, c.role || c.type].filter(Boolean).join(', ') : ''; g.innerHTML = `<div class="r h" role="row" style="width:${74 + names.length * 138}px"><span>Row</span>${names.map(([n, c]) => `<button role="columnheader" data-col="${esc(n)}" class="${!sql && n === col ? 'col' : ''}" title="${esc(n)}">${esc(n)}<small>${esc(sub(c))}</small>${sql ? '' : shape(n)}</button>`).join('')}</div><div id="body" style="position:relative;height:${rowsHigh()}px;width:${74 + names.length * 138}px"></div>`; fill(); }
const first = () => { const g = $('grid'), h = rowsHigh(), room = g.clientHeight - HEAD; return total() * RH <= MOST ? Math.floor(g.scrollTop / RH) : Math.round(g.scrollTop / Math.max(1, h - room) * (total() - Math.floor(room / RH))); };
function fill() { const b = $('body'); if (!b || $('grid').hidden) return; const n = Math.ceil(($('grid').clientHeight - HEAD) / RH) + 2, from = Math.max(0, Math.min(first(), total() - 1)), top = total() * RH <= MOST ? from * RH : $('grid').scrollTop, names = sql ? sql.columns : Object.keys(V.columns); let h = '';
  for (let i = from; i < Math.min(total(), from + n); i++) { const [num, r] = row(i); h += `<div class="r" role="row" aria-rowindex="${i + 2}" style="top:${top + (i - from) * RH}px"><span>${show(num)}</span>${names.map((c, k) => { const v = r?.[k], on = i === cell[0] && k === cell[1]; return `<span role="gridcell" ${on ? 'id="cell" aria-selected="true"' : ''} data-at="${i},${k}" class="${typeof v === 'number' ? 'n ' : ''}${!sql && c === col ? 'col ' : ''}${on ? 'at ' : ''}${v === null ? 'none' : ''}" title="${esc(v)}">${v === null ? 'missing' : esc(show(v))}</span>`; }).join('')}</div>`; } b.innerHTML = h; $('grid').setAttribute('aria-activedescendant', 'cell'); }
$('grid').addEventListener('scroll', () => requestAnimationFrame(fill));
$('grid').addEventListener('keydown', e => { const names = sql ? sql.columns : Object.keys(V.columns), page = Math.floor(($('grid').clientHeight - HEAD) / RH) - 1, m = {ArrowDown: [1, 0], ArrowUp: [-1, 0], ArrowRight: [0, 1], ArrowLeft: [0, -1], PageDown: [page, 0], PageUp: [-page, 0], Home: [0, -1e9], End: [0, 1e9]}[e.key]; if (e.key === 'Enter' && !sql && e.target.id === 'grid') { col = names[cell[1]]; draw(); $('grid').focus(); return; } if (!m) return; e.preventDefault(); cell = [Math.max(0, Math.min(total() - 1, cell[0] + (e.ctrlKey && m[0] ? m[0] * 1e9 : m[0]))), Math.max(0, Math.min(names.length - 1, cell[1] + m[1]))];
  const g = $('grid'), room = g.clientHeight - HEAD, plain = total() * RH <= MOST, y = cell[0] * RH; if (plain) { if (y < g.scrollTop) g.scrollTop = y; else if (y + RH > g.scrollTop + room) g.scrollTop = y + RH - room; } else { const f = first(); if (cell[0] < f || cell[0] >= f + page) g.scrollTop = cell[0] / Math.max(1, total() - page) * (rowsHigh() - room); } const x = cell[1] * 138; if (x < g.scrollLeft) g.scrollLeft = x; else if (x + 138 + 74 > g.scrollLeft + g.clientWidth) g.scrollLeft = x + 138 + 74 - g.clientWidth; fill(); });

// the picture of a result ------------------------------------------------------------------------------
let SPLIT = false; // cards or rows fill the lower half, the picture the upper
const {micro, card, ABOVE, BELOW, GREY, RULE, SOLID, INK, MUTE, Lines, nice, sideAxis, density, fitTo, floorAxis} = Kit, TONES = [1, 2, 3, 4, 0], scene = (eye, at, o = {}) => Kit.view(eye, at, {upper: SPLIT, ...o, span: (o.span || 12) * (innerWidth < 1181 ? 1.15 : 1)}), cam = (eye, at, span, high) => scene(eye, at, {span, high, read: true}), axisTag = (t, p) => [Kit.tag(t), p];
/** One solid shape per group, with every measurement lying in front of its own shape. */
function ridges(r) { const d = r.drawing, f = r.figure, L = new Lines(), tags = [], balls = [], hits = [], wide = 8.4, [gx, gy] = [d.names.indexOf(f.x), d.names.indexOf(f.y)], who = d.names.indexOf(f.subject), all = d.rows.map(q => q[gy]), room = (Math.max(...all) - Math.min(...all) || 1) * .14, lo = Math.min(...all) - room, hi = Math.max(...all) + room, unit = d.units[f.y], M = World.M || 128;
  const levels = [...new Set(d.rows.map(q => String(q[gx])))].sort(), n = levels.length, gap = Math.min(3.4, 8 / n), z = i => (i - (n - 1) / 2) * gap, rows = levels.map(v => d.rows.filter(q => String(q[gx]) === v)), mean = v => v.reduce((x, q) => x + q[gy], 0) / v.length, tone = i => n > 4 || f.person || f.equal ? 1 : TONES[i % 5];
  const h = fitTo(rows.map(v => density(v.map(q => q[gy]), lo, hi)), 3), top = i => h[i][Math.round((mean(rows[i]) - lo) / (hi - lo) * (M - 1))], X = floorAxis(L, tags, {lo, hi, wide, front: z(n - 1) + gap * .52, back: z(0) - .5, text: show, title: `${esc(f.y)}${unit ? `, ${esc(unit)}` : ''}`}), paths = new Map();
  const slices = levels.map((_, i) => ({h: h[i], z: z(i), width: wide, thick: Math.min(.7, gap * .3), tint: SOLID[tone(i)], cut: 0, wash: 0}));
  rows.forEach((v, i) => { const lane = []; for (const q of [...v].sort((a, b) => a[gy] - b[gy])) { const x = X(q[gy]); let k = 0; while (k < 7 && x - (lane[k] ?? -99) < .15) k++; lane[k] = x; const me = f.person && String(q[who]) === f.person, at = [x, .08, z(i) + gap * .24 + k * Math.min(.13, gap * .03)]; balls.push([...at, me ? -.15 : -.07, ...(me ? BELOW : SOLID[tone(i)]), 1]); hits.push({at, html: `<b>${esc(show(q[who]) || levels[i])}</b>${esc(levels[i])}: ${show(q[gy])}${unit ? ' ' + esc(unit) : ''}`}); if (!paths.has(q[who])) paths.set(q[who], []); paths.get(q[who]).push([i, at]); }
    const m = mean(v), front = z(i) + Math.min(.7, gap * .3) / 2 + .02; for (const o of [0, .025]) L.add([[X(m) + o, 0, front], [X(m) + o, top(i), front]], SOLID[0], 1, true); tags.push([`<span class="tag-group">${esc(levels[i])}<small> ${show(+m.toPrecision(4))}${unit ? ' ' + esc(unit) : ''}</small></span>`, [X(m), top(i) + .22 + (n - 1 - i) * .28, z(i)]]);
    const e = f.equal?.[levels[i]]; if (e !== undefined) for (const o of [0, .025]) L.add([[X(e) + o, 0, front], [X(e) + o, top(i), front]], BELOW, 1, true); });
  if (f.paired) for (const p of paths.values()) if (p.length > 1) L.add(p.sort((a, b) => a[0] - b[0]).map(q => q[1]), GREY, .3);
  const key = {t: `${esc(f.y)}, by ${esc(f.x)}`, n: `One solid shape per group: the taller, the more measurements there. Every ball is one measurement.${f.paired ? ' Thin lines join the same person.' : ''}`, i: [[INK[0], 'mean of the measurements', 'line'], ...f.equal ? [[INK[2], 'mean with the rest held equal', 'line']] : [], ...f.person ? [[INK[2], esc(f.person)]] : []]};
  stage(L, tags, {slices, balls, cam: scene([-3.4, 5.4, 12.5], [0, 1.15, .2], {span: 11.6, high: 7.6, blur: .3})}, key, hits); }
/** The sheet itself as a landscape: one solid shape per measured column. */
function landscape(named, home, given, title) { const q = (given || V?.quality.columns || []).filter(c => !identityField(c) && c.mean !== undefined && c.bins && Math.max(...c.bins) > 0).slice(0, 9), n = q.length, M = World.M || 128, L = new Lines(), tags = [], gap = Math.min(1.7, 9 / (n || 1)); if (!n) return stage(L, tags, {cam: scene([0, 5, 12], [0, 1, 0])}, null);
  const h = fitTo(q.map(c => Float32Array.from({length: M}, (_, i) => { const at = i / (M - 1) * (c.bins.length + 1) - 1, k = Math.floor(at), t = (1 - Math.cos((at - k) * Math.PI)) / 2; return ((c.bins[k] || 0) * (1 - t) + (c.bins[k + 1] || 0) * t) / Math.max(...c.bins); })), 2.3), z = i => (i - (n - 1) / 2) * gap;
  if (named) q.forEach((c, i) => tags.push([`<span class="tag-end flat-end" style="--k:${INK[1]}">${esc(c.name)}<small>${show(c.low)} to ${show(c.high)}</small></span>`, [4.2, .3, z(i)]]));
  stage(L, tags, {slices: q.map((c, i) => ({h: h[i], z: z(i), width: 8, thick: gap * .5, tint: ABOVE, cut: 0, wash: 0})), cam: scene([4.6, 5.6, 12.5], [0, 1, 0], {span: named ? 14.5 : 11, high: SPLIT ? 5.6 : 7.4, home, blur: named ? .4 : 1})}, named ? {t: title || `What was measured in ${esc(name)}`, n: 'One solid shape per column, from its lowest value to its highest.', i: [[INK[1], 'how often a value occurs']]} : null); }
/** A label tied to its point; names and row ends make room for each other. */
const tie = ([, p], i) => { const el = $('tags').children[i], t = el.firstElementChild, name = t?.classList.contains('tag-group'); return {el, at: () => p, room: name || t?.classList.contains('flat-end') ? [t.offsetWidth + 8, t.offsetHeight + 1, name ? -1 : 1] : null}; };
function stage(L, tags, world, key, hits) { $('tags').innerHTML = tags.map(([h]) => `<div>${h}</div>`).join(''); World.label(tags.map(tie)); World.scene({points: null, threads: L.out, ...world}); Kit.tell(key, hits); }
function shapeOf(r) {
  const f = r?.estimates;
  if (!f || r.withdrawn?.length || f.schema !== 'estimates/1' || f.method !== r.method ||
      !['trajectory','intervals'].includes(f.kind) || !Array.isArray(f.items) || !f.items.length ||
      typeof f.estimand !== 'string' || typeof f.unit !== 'string') return null;
  const bounded = f.level !== null;
  if (bounded && (!(f.level > 0 && f.level < 1) || !Number.isFinite(f.level) || !f.interval)) return null;
  return f.items.every((q,i) => q && Number.isFinite(q.v) && typeof q.name === 'string' &&
    (bounded ? Number.isFinite(q.low) && Number.isFinite(q.high) && q.low <= q.high : q.low === null && q.high === null) &&
    (f.kind !== 'trajectory' || Number.isFinite(q.day) && (!i || q.day > f.items[i-1].day))) ? f : null;
}
function intervalScene(items, head, unit, interval) {
  const L = new Lines(), tags = [], hits = [], balls = [], n = items.length;
  const values = items.flatMap(q => interval ? [q.low,q.v,q.high] : [q.v]);
  const lo = Math.min(...values), hi = Math.max(...values), pad = (hi - lo || 1) * .12;
  const X = floorAxis(L, tags, {lo:lo-pad, hi:hi+pad, wide:8, front:4, back:-4,
    text:show, title:esc(head + (unit ? ', '+unit : ''))});
  items.forEach((q,i) => {
    const z = (i-(n-1)/2)*Math.min(2,7/n), point = x => [X(x),.5,z];
    if (interval) {
      L.add([point(q.low),point(q.high)], ABOVE, 1, true);
      for (const x of [q.low,q.high]) L.add([[X(x),.32,z],[X(x),.68,z]], ABOVE, 1, true);
    }
    balls.push([...point(q.v),-.12,...SOLID[0],1]);
    if (n <= 12) tags.push(axisTag(esc(q.name), [4.2,.5,z]));
    hits.push({at:point(q.v),html:'<b>'+esc(q.name)+'</b>'+show(q.v)+(interval ? '<br>'+esc(interval)+' '+show(q.low)+' to '+show(q.high) : '')});
  });
  stage(L,tags,{balls,cam:cam([2,8,12],[0,.5,0],13,9)},
    {t:esc(head),n:interval ? 'Dots show estimates. Lines show '+esc(interval)+' intervals.' : 'Point estimates only. No interval displayed.',i:[]},hits);
}
function solid(r) {
  const f = shapeOf(r);
  if (!f || f.kind === 'intervals' && f.items.length > 40) return false;
  const label = f.level === null ? '' : f.interval+' '+show(100*f.level)+'%';
  if (f.kind === 'intervals') intervalScene(f.items,f.estimand,f.unit,label);
  else {
    const L = new Lines(), tags = [], hits = [], rows = f.items;
    if (rows.length < 2) return false;
    const values = rows.flatMap(q => label ? [q.v,q.low,q.high] : [q.v]);
    const lo = Math.min(...values), hi = Math.max(...values), pad = (hi-lo || 1)*.1;
    const a = rows[0].day, b = rows.at(-1).day, x = day => 9*((day-a)/(b-a)-.5), y = v => 5*(v-lo+pad)/(hi-lo+2*pad);
    sideAxis(L,tags,{lo:lo-pad,hi:hi+pad,y,x0:-4.5,x1:4.5,z:0,n:5,text:show,title:esc(f.unit)});
    for (const day of nice(a,b,6)) tags.push(axisTag(show(day),[x(day),-.35,0]));
    tags.push(axisTag('Study day',[0,-.85,0]));
    for (const k of label ? ['v','low','high'] : ['v']) L.add(rows.map(q => [x(q.day),y(q[k]),0]),ABOVE,k==='v'?1:.45,true);
    rows.forEach(q => hits.push({at:[x(q.day),y(q.v),0],html:'Day '+show(q.day)+' · '+show(q.v)+(label ? '<br>'+show(q.low)+' to '+show(q.high) : '')}));
    stage(L,tags,{cam:cam([0,3,14],[0,2.2,0],12,9)}, {t:esc(f.estimand),n:label ? esc(label)+' intervals' : 'Estimates only. Intervals withheld.',i:[]},hits);
  }
  return true;
}
/** One chosen column, big: how often each value occurs. */
function identityField(q) {
  return ['subject','session','trial','identifier'].includes(q.role) || ['session_id','trial_id'].includes(q.name);
}
function variableSummary(q, sheet) {
  const known = Number.isSafeInteger(q.missing) && Number.isSafeInteger(sheet.rows) && q.missing>=0 && q.missing<=sheet.rows;
  const missing = known ? show(q.missing)+(sheet.rows ? ' ('+(100*q.missing/sheet.rows).toFixed(1)+'%)' : '') : 'unknown';
  const meta = [q.type,q.role,q.unit].filter(Boolean).map(esc).join(' · ');
  const stats = !identityField(q) && q.mean !== undefined ?
    ` Mean ${show(q.mean)}, SD ${q.sd==null?'unavailable':show(q.sd)}, median ${show(q.median)}, from ${show(q.low)} to ${show(q.high)}.` : '';
  const d = sheet.distribution;
  const counts = `<p class="fine" data-variable-summary>${meta}. ${show(q.distinct)} distinct. Present ${known ? show(sheet.rows-q.missing) : 'unknown'}, missing ${missing}.${stats}</p>`;
  if (!d || d.column!==q.name || d.sheet!==sheet.sheet) return counts+'<button class="quiet" data-distribution>Inspect distribution</button>';
  if (!d.bins.length) return counts+`<p class="fine" data-distribution-summary>${show(d.distinct)} distinct · ${show(d.present)} recorded</p>`;
  return counts+`<details open data-distribution-summary><summary>Distribution · ${show(d.present)} recorded</summary>
    <p class="fine">Each range includes its start. Only the final range includes its end.</p>
    <table><thead><tr><th>From</th><th>To</th><th>Count</th></tr></thead><tbody>${d.bins.map(([a,b,n])=>`<tr><td>${esc(a)}</td><td>${esc(b)}</td><td>${show(n)}</td></tr>`).join('')}</tbody></table></details>`;
}
function column(q) { if (identityField(q)) return landscape(true); const c = V.columns[q.name] || {}, title = `${esc(q.name)}${c.unit ? `, ${esc(c.unit)}` : ''}`, L = new Lines(), tags = [], hits = []; if (!q.bins || !Math.max(...q.bins)) return landscape(true);
  if (q.mean !== undefined) { const M = World.M || 128, wide = 9, m = q.bins.length, step = (q.high - q.low) / m || 1, lo = q.low - step, hi = q.high + step, top = Math.max(...q.bins), h = Float32Array.from({length: M}, (_, i) => { const p = i / (M - 1) * (m + 2) - 1.5, k = Math.floor(p), t = (1 - Math.cos((p - k) * Math.PI)) / 2; return Math.max(0, ((q.bins[k] || 0) * (1 - t) + (q.bins[k + 1] || 0) * t) / top * 3 - .012); }), X = floorAxis(L, tags, {lo, hi, wide, front: .75, back: -.8, text: show, title}), at = v => h[Math.max(0, Math.min(M - 1, Math.round((v - lo) / (hi - lo) * (M - 1))))];
    for (const [v, t, r] of [[q.mean, 'mean', .4], [q.median, 'median', 1.5]]) { for (const o of [0, .025]) L.add([[X(v) + o, 0, .5], [X(v) + o, at(v) + r * .3, .5]], t === 'mean' ? SOLID[0] : BELOW, 1, true); tags.push([`<span class="tag-group">${t}<small> ${show(+v.toPrecision(4))}</small></span>`, [X(v), at(v) + r * .3 + .16, .5]]); }
    return stage(L, tags, {slices: [{h, z: 0, width: wide, thick: .9, tint: ABOVE, cut: 0, wash: 0}], cam: scene([-2.2, 4.4, 12.5], [0, 1.2, .2], {span: 10.4, high: 5.8, blur: .3})}, {t: title, n: 'The taller the solid, the more measurements there.', i: []}, hits); }
  const k = Object.keys(V.columns).indexOf(q.name), seen = V.found <= V.head.length ? [...V.head.reduce((o, r) => r[k] === null ? o : o.set(r[k], (o.get(r[k]) || 0) + 1), new Map())].sort((a, b) => b[1] - a[1]) : [], n = q.bins.length, top = Math.max(...q.bins), W = Math.min(9, n * 1.6), rods = q.bins.map((v, i) => [-W / 2 + (i + .5) * W / n, v / top * 2.7, 0, Math.min(.5, W / n * .3), ...ABOVE, 1]);
  rods.forEach((r, i) => { hits.push({at: [[r[0], 0, 0], [r[0], r[1], 0]], html: `<b>${esc(show(seen[i]?.[0]) || `Number ${i + 1} by count`)}</b>${many(q.bins[i], 'row')}`}); if (n <= 8) tags.push([`<span class="tag-group">${show(q.bins[i])}</span>`, [r[0], r[1] + .3, 0]], axisTag(esc(show(seen[i]?.[0])), [r[0], -.4, .8])); });
  stage(L, tags, {rods, cam: scene([-1.2, 4, 13], [0, 1.1, 0], {span: 10.5, high: 6, blur: .3})}, {t: title, n: `Rows with each value, the most common first${q.distinct > n ? `. ${n} of ${q.distinct} are shown` : ''}.`, i: []}, hits); }
/** Every saved version in the order it was made, one lane per kind. */
function timeline() { const L = new Lines(), tags = [], hits = [], rods = [], balls = [], all = [...entries].sort((a, b) => a.created_at < b.created_at ? -1 : 1).slice(-300), lanes = [...new Set(all.map(e => e.kind))], n = lanes.length, gap = Math.min(1.5, 7.5 / (n || 1)), z = i => (i - (n - 1) / 2) * gap, X = i => all.length < 2 ? 0 : (i / (all.length - 1) - .5) * 8.6, last = new Map();
  lanes.forEach((k, i) => { L.add([[-4.6, .01, z(i)], [4.6, .01, z(i)]], RULE, .28, true); if (innerWidth > 1180) tags.push([`<span class="tag-end flat-end" style="--k:${INK[1]}">${esc(KIND(k))}<small>${all.filter(e => e.kind === k).length}</small></span>`, [4.8, .2, z(i)]]); });
  all.forEach((e, i) => { const me = e.digest === record?.entry.digest, p = [X(i), .35 + Math.min(6, e.version) * .3, z(lanes.indexOf(e.kind))], id = e.kind + e.name; rods.push([p[0], p[1], p[2], me ? .055 : .025, ...(me ? BELOW : ABOVE), 1]); balls.push([...p, me ? -.2 : -.11, ...(me ? BELOW : ABOVE), 1]); if (last.has(id)) L.add([last.get(id), p], ABOVE, .55); last.set(id, p); hits.push({at: p, html: `<b>${esc(readable(e.name))}</b>${esc(KIND(e.kind))}, version ${e.version}<br>${when(e.created_at)}`}); });
  if (all.length) tags.push(axisTag(when(all[0].created_at), [-4.3, -.05, z(n - 1) + 1.1]), axisTag(when(all.at(-1).created_at), [3.6, -.05, z(n - 1) + 1.1]));
  stage(L, tags, {rods, balls, cam: scene([-4.2, 6, 12.5], [0, .7, 0], {span: 15.5, high: 7, blur: .3})}, {t: 'Everything that was saved, in order', n: 'One ball per saved version. The higher, the later the version. A line joins versions of the same thing.', i: record ? [[INK[2], 'open now']] : []}, hits); }
/** How likely a design is to show a difference, for every size of it. */
function power(t) { const rows = t.tables[1].rows, q = t.request, L = new Lines(), tags = [], hits = [], M = World.M || 128, W = 9, H = 3.4, a = rows[0][0], b = rows.at(-1)[0], x = v => ((v - a) / (b - a || 1) - .5) * W, y = v => v / 100 * H, at = v => { let i = rows.findIndex(r => r[0] >= v); if (i < 1) return rows[Math.max(0, i)][1]; const [p, s] = [rows[i - 1], rows[i]]; return p[1] + (s[1] - p[1]) * (v - p[0]) / (s[0] - p[0]); };
  sideAxis(L, tags, {lo: 0, hi: 100, y, x0: -W / 2, x1: W / 2, z: .55, n: 5, text: show, base: 0, title: 'Chance of seeing it, %'}); L.add([[-W / 2, y(80), .56], [W / 2, y(80), .56]], BELOW, .9, true); for (const v of nice(a, b, 6)) tags.push(axisTag(show(v), [x(v), -.3, .6])); tags.push(axisTag(`<b>True difference${q.unit ? `, ${esc(q.unit)}` : ''}</b>`, [0, -.8, .6])); const s = q.smallest; if (s >= a && s <= b) { for (const o of [0, .025]) L.add([[x(s) + o, 0, .58], [x(s) + o, y(at(s)) + .2, .58]], SOLID[0], 1, true); tags.push([`<span class="tag-group">matters from ${show(s)}<small> ${show(+at(s).toFixed(0))}%</small></span>`, [x(s), y(at(s)) + .35, .58]]); }
  rows.forEach(r => hits.push({at: [x(r[0]), y(r[1]), .5], html: `<b>${show(r[1])}%</b>if the true difference is ${show(r[0])} ${esc(q.unit || '')}`})); stage(L, tags, {slices: [{h: Float32Array.from({length: M}, (_, i) => y(at(a + i / (M - 1) * (b - a)))), z: 0, width: W, thick: 1, tint: ABOVE, cut: 0, wash: 0}], cam: scene([-1.8, 4, 14], [-.2, 1.5, 0], {span: 11.2, high: 6.6, read: true})}, {t: 'What this design can show', n: 'Worked out from the scatter you gave. The level line is 80%.', i: []}, hits); }
/** What an experiment found, beside the difference that was said to matter. */
function contrastMark(o) {
  const [name,v,low,high] = o.tables[0].rows[0];
  const bounded = Number.isFinite(low) && Number.isFinite(high) && low <= high;
  return {name,v,low:bounded ? low : null,high:bounded ? high : null};
}
function outcome(o, unit='') {
  const q = contrastMark(o);
  if (!Number.isFinite(q.v)) return tableOnly();
  intervalScene([q], 'Difference', unit, q.low === null ? '' : o.kept ? '95%' : 'exploratory 95%');
}
function carryoverCards(found,q,u) {
  if (!q.carryover_bound) return '';
  const withheld = () => card({name:'Carryover sensitivity',foot:'Conditional estimates unavailable. Check conduct and the frozen registration.'});
  const policy = found.providers?.[0]?.sensitivity;
  if (!found.kept || policy?.policy!=='period-two-shifts/1' || policy.bound!==q.carryover_bound) return withheld();
  const rows = found.tables.at(-1)?.rows;
  const bound = q.carryover_bound;
  if (rows?.length!==4 || !rows.every(row=>row.length===5 && row.every(Number.isFinite) &&
       Math.abs(row[0])===bound && Math.abs(row[1])===bound && row[3]<=row[2] && row[2]<=row[4]) ||
       new Set(rows.map(([x,y])=>x+','+y)).size!==4) return withheld();
  const [a,b] = q.conditions;
  return '<div data-carryover><p>Period-two shifts in '+u+'. Each 95% interval assumes the shifts shown. The registered bound may be too small.</p>'+
    rows.map(([x,y,v,low,high])=>card({name:'After '+esc(a)+' '+show(x)+', after '+esc(b)+' '+show(y),
      value:brief(v),unit:u,plot:micro.spans({v:[v],low:[low],high:[high],zero:0,tint:signs,label:'Conditional population contrast'}),
      foot:'Conditional 95% interval '+range(low,high)})).join('')+'</div>';
}
function conductCards(found,q,u) {
  const x = contrastMark(found), detail = found.tables[1].rows;
  const primary = card({name:esc(x.name), note:found.kept ? 'As registered' : 'Exploratory only',
    value:brief(x.v), unit:u, plot:micro.spans({v:[x.v],low:[x.low],high:[x.high],zero:0,tint:signs,label:'Difference from the reference condition'}),
    foot:(x.low === null ? 'No interval reported.' : '95%: '+range(x.low,x.high)+'.')+' What matters: '+brief(q.smallest)});
  let groups;
  if (q.design !== 'groups') {
    groups = card({name:q.design === 'one person' ? 'Each pair' : 'Each person',value:detail.length,
      plot:micro.dots({v:detail.map(x=>x[1]),zero:0,tint:signs,label:'Differences'}),foot:esc(x.name)});
  } else if (q.blocks?.length || q.second?.length) {
    groups = detail.map(row => card({name:esc(row.slice(0,-2).join(' · ')),value:show(row.at(-2)),unit:u,
      foot:'Observed mean across '+many(row.at(-1),'person')})).join('');
  } else {
    groups = detail.map(([name,mean,low,high,n]) => card({name:esc(name),value:show(mean),unit:u,
      foot:many(n,'person')+(Number.isFinite(low) && Number.isFinite(high) ? ' · 95%: '+range(low,high) : '')})).join('');
  }
  const conduct = found.tables[q.second?.length ? 3 : 2]?.rows?.[0];
  if (conduct?.length !== 5 || !conduct.every(Number.isFinite))
    return primary+groups+card({name:'Conduct',foot:'No verified conduct counts in this record.'});
  return primary+groups+carryoverCards(found,q,u)+card({name:'Kept to the plan',value:found.kept ? 'Yes' : 'No',
    foot:`${conduct[1]} of ${conduct[0]} without a value, ${conduct[2]} with another condition, ${conduct[3]} dated too early, ${conduct[4]} not registered`});
}
function resting() { for (const [kind, r] of rests) { if (kind === 'analyse_experiment') return outcome(r); if (kind === 'fit_model') return effects(r); if (r.figure?.kind || shapeOf(r)) return picture(r); } landscape(false); }
const mainEffect = b => b.tables[0].rows.find(r => r[0] === `${b.exposures[0]}, 10% above usual for a long time`);
/** What a model found: one solid per exposure, with every person in front of it. */
function effects(b) {
  const rows = b.exposures.map(x => b.tables[0].rows.find(r => r[0] === x+', 10% above usual for a long time'));
  if (!rows.length || rows.some(r => !r || !r.slice(1,4).every(Number.isFinite) || r.length<4 || r[2]>r[3])) return tableOnly();
  intervalScene(rows.map(([name,v,low,high]) => ({name,v,low,high})), 'Modeled change', b.unit || '', 'central 95% model draw');
}
/** The solid for a result, or false when it has none of its own. */
function tableOnly() {
  stage(new Lines(),[],{cam:cam([0,5,12],[0,1,0],12,7)}, {t:'Tabular result',n:'Open Numbers for the reported values and checks.',i:[]},[]);
}
function picture(r) { if (!r.figure?.kind && solid(r)) return; const L = new Lines(), tags = [], rods = [], balls = [], d = r.drawing, k = r.figure?.kind, W = 9, H = 5.2, scale = (a, lo, hi, from, to) => v => from + (v - lo) / (hi - lo || 1) * (to - from), span = v => { const lo = Math.min(...v), hi = Math.max(...v), m = (hi - lo || Math.abs(hi) || 1) * .06; return [lo - m, hi + m]; };
  const hits = [], vertical = (lo, hi, y, title) => sideAxis(L, tags, {lo, hi, y, x0: -W / 2, x1: W / 2, z: 0, n: 5, text: show, title: esc(title || '')}); let key;
  const withUnit = n => d.units[n] ? `${n}, ${d.units[n]}` : n;
  if (r.withdrawn?.length || r.estimates_withheld) return tableOnly();
  if (k === 'level' && r.method === 'trend') {
    const view=r.levels;
    if (view?.schema!=='trend/1' || view.nominal_level!==.95 || r.estimates_withheld || r.withdrawn?.length) return tableOnly();
    const T={rows:view.tests}, t=view.time, F=view.forecasts, end = t.at(-1), all = [...t, ...F.map(f => end + f[0])], [lo, hi] = span([...T.rows.flatMap(x => [x[1], x[3], x[4]]), ...F.flatMap(f => f.slice(1))]), x = scale(0, Math.min(...all), Math.max(...all), -W / 2, W / 2), y = scale(0, lo, hi, 0, H); vertical(lo, hi, y, view.outcome);
    T.rows.forEach((q, i) => balls.push([x(t[i]), y(q[1]), .05, -.09, ...GREY, 1])); for (const [c, a] of [[2, .95], [3, .35], [4, .35]]) L.add(T.rows.map((q, i) => [x(t[i]), y(q[c]), 0]), ABOVE, a); if (F.length) { const s = T.rows.at(-1); for (const [c, e, a] of [[1, 2, .95], [2, 3, .4], [3, 4, .4], [4, 4, .16], [5, 4, .16]]) L.add([[x(end), y(s[e]), 0], ...F.map(f => [x(end + f[0]), y(f[c]), 0])], BELOW, a); tags.push(axisTag('forecast', [x(end + F.at(-1)[0]), y(F.at(-1)[1]) + .3, 0])); }
    T.rows.forEach((q, i) => hits.push({at: [x(t[i]), y(q[1]), 0], html: `<b>${esc(show(q[0]))}</b>Test ${show(q[1])}<br>Level ${show(q[2])}, ${show(q[3])} to ${show(q[4])}`})); key = {t: `${esc(view.outcome)} over time`, n: 'The level is what is left when the scatter of single tests is taken out. Thin lines show nominal 95% model limits. Calibration is unknown.', i: [[MUTE, 'tests'], [INK[1], 'level', 'line'], ...F.length ? [[INK[2], 'forecast', 'line']] : []]}; tags.push(axisTag(esc(T.rows[0][0]), [x(t[0]), -.35, 0]), axisTag(esc(T.rows.at(-1)[0]), [x(end), -.35, 0])); }
  else if (k === 'groups' && d) return ridges(r);
  else if (['points', 'persons'].includes(k) && d && d.types[r.figure.x] !== 'category') { const [gx, gy] = [d.names.indexOf(r.figure.x), d.names.indexOf(r.figure.y)], who = r.figure.subject ? d.names.indexOf(r.figure.subject) : -1, people = who < 0 ? [] : [...new Set(d.rows.map(q => q[who]))], repeat = people.length && people.length < d.rows.length, [lo, hi] = span(d.rows.map(q => q[gy])), [a, b] = span(d.rows.map(q => q[gx])), y = scale(0, lo, hi, 0, H), x = scale(0, a, b, -W / 2, W / 2), Z = q => repeat ? (people.indexOf(q[who]) / Math.max(1, people.length - 1) - .5) * .5 : 0; vertical(lo, hi, y, withUnit(r.figure.y));
    for (const v of nice(a, b, 6)) { L.add([[x(v), 0, 0], [x(v), H, 0]], RULE, .13, true); tags.push(axisTag(show(v), [x(v), -.35, 0])); } tags.push(axisTag(`<b>${esc(withUnit(r.figure.x))}</b>`, [0, -.85, 0])); const path = new Map(); for (const q of d.rows) { const p = [x(q[gx]), y(q[gy]), Z(q)]; const me = r.figure.person && String(q[who]) === r.figure.person; balls.push([p[0], p[1], p[2], me ? -.16 : -.075, ...(me ? BELOW : r.figure.person ? GREY : ABOVE), 1]); if (me) tags.push(axisTag(`<b>${esc(r.figure.person)}</b>`, [p[0], p[1] + .32, p[2]])); if (repeat) { if (!path.has(q[who])) path.set(q[who], []); path.get(q[who]).push(p); } hits.push({at: p, html: `${who < 0 ? '' : `<b>${esc(show(q[who]))}</b>`}${esc(r.figure.x)}: ${show(q[gx])}<br>${esc(r.figure.y)}: ${show(q[gy])}`}); } for (const p of path.values()) L.add(p.sort((u, v) => u[0] - v[0]), GREY, .45, true); key = {t: `${esc(withUnit(r.figure.y))} against ${esc(withUnit(r.figure.x))}`, n: repeat ? 'One ball per measurement. A line joins one person’s measurements.' : 'One ball per person.', i: [...r.figure.person ? [[INK[2], esc(r.figure.person)], [MUTE, 'others']] : [[INK[1], 'measured']], ...r.figure.line ? [['var(--ink)', `model${r.tables[0].rows.length > 2 ? ', other terms held still' : ''}`, 'line']] : []]}; if (r.figure.line) for (const o of [0, .015, .03]) L.add(r.figure.line.map(p => [x(p[0]), y(p[1]) + o, .3]), RULE, 1, true); }
  else if (k === 'plans') { const C = r.curves, D = r.days, [lo, hi] = span(C.flatMap(c => [...c.low, ...c.high])), x = scale(0, 1, D.at(-1), -W / 2, W / 2), y = scale(0, lo, hi, 0, H), tone = j => SOLID[TONES[j % 5]]; vertical(lo, hi, y, `${r.outcome || 'Expected'}${r.unit ? `, ${r.unit}` : ''}`); for (const v of nice(1, D.at(-1), 6)) tags.push(axisTag(show(v), [x(v), -.35, 0])); tags.push(axisTag('<b>Days from now</b>', [0, -.85, 0]));
    let last = -9; const ends = C.map((c, j) => [y(c.middle.at(-1)), j]).sort((a, b) => a[0] - b[0]); C.forEach((c, j) => { for (let o = 0; o < 14; o++) L.add(c.middle.map((v, i) => [x(D[i]), y(v), -o * .05]), tone(j), o ? .5 : 1, true); for (const e of [c.low, c.high]) L.add(e.map((v, i) => [x(D[i]), y(v), 0]), tone(j), .4, true); const every = Math.ceil(D.length / 40); D.forEach((t, i) => { if (i % every === 0) hits.push({at: [x(t), y(c.middle[i]), 0], html: `<b>${esc(c.plan)}</b>Day ${t}: ${show(c.middle[i])}<br>95%: ${show(c.low[i])} to ${show(c.high[i])}<br>${c.share.map((s, n) => `${esc(r.exposures[n])} ${show(s[i])}%`).join(', ')}`}); }); }); for (const [h, j] of ends) { last = Math.max(h, last + .42); tags.push([`<span class="tag-group">${esc(C[j].plan)}<small> ${show(C[j].middle.at(-1))}</small></span>`, [W / 2 + 1.25, last, 0]]); }
    key = {t: `Average of ${many(r.persons.length, 'person')} under each plan`, n: 'Thick: expected level. Thin: 95% range. Single tests scatter around it.', i: C.map((c, j) => [INK[TONES[j % 5]], esc(c.plan), 'line'])}; }
  else if (k === 'map') { const f = r.figure, m = Math.max(...f.x.map(Math.abs), ...f.y.map(Math.abs)) || 1, s = 4.2 / m; f.x.forEach((v, i) => balls.push([v * s, .12, -f.y[i] * s, -.11, ...ABOVE, 1])); L.add([[-4.6, 0, 0], [4.6, 0, 0]], RULE, .5); L.add([[0, 0, -4.6], [0, 0, 4.6]], RULE, .5); tags.push(axisTag('<b>Component 1</b>', [4.4, .3, .5]), axisTag('<b>Component 2</b>', [0, .3, -4.9])); f.persons.forEach((p, i) => hits.push({at: [f.x[i] * s, .12, -f.y[i] * s], html: `<b>${esc(p)}</b>Component 1: ${show(f.x[i])}<br>Component 2: ${show(f.y[i])}`})); key = {t: 'Who resembles whom', n: 'One ball per person. Close together means alike across all the measures.'}; if (f.persons.length <= 40) f.persons.forEach((p, i) => tags.push(axisTag(esc(p), [f.x[i] * s, .3, -f.y[i] * s]))); }
  else return tableOnly();
  $('tags').innerHTML = tags.map(([h]) => `<div>${h}</div>`).join(''); World.label(tags.map(tie)); World.scene({points: null, rods, balls, threads: L.out, cam: k === 'map' ? cam([0, 13, 8], [0, 0, 0], 10.5, 8.6) : k === 'plans' ? cam([-.8, 4.2, 14], [.9, 2.3, 0], 13.8, 8.4) : cam([-.2, 3.4, 14], [-.2, 2.3, 0], 11, 8.4)}); Kit.tell(key, hits); }

const brief = v => show(+v.toPrecision(3)), range = (a, b) => `${brief(a)} to ${brief(b)}`, signs = q => q > 0 ? INK[1] : INK[2];
/** What a model found, one card per question. */
function modelEvidence(b,revision) {
  const q=b.request, e=b.evaluation;
  const date=v=>['date','datetime'].includes(b.time?.kind)?new Date(v*86400000).toISOString().slice(0,10):show(v);
  const gap=e?.difference, valid=Array.isArray(gap) && gap.length===3 && gap.every(Number.isFinite);
  return `<details open><summary>Validation · ${esc(revision.slice(0,12))}</summary>
    <p>${esc(q.outcome)} · ${esc(b.unit||'unit unspecified')} · ${many(b.persons.length,'participant')}</p>
    <p>Full fit through ${date(b.until)} · source ${esc(q.sheet.slice(0,12))}</p>
    ${e?.done?`<p>Training cutoff ${date(e.until)}. Later checks used ${many(e.tests,'test')} from ${many(e.persons,'person','people')}.</p>
      ${valid?`<p>Mean CRPS difference against ${esc(e.best_simple)} · ${show(gap[0])} (95% interval ${range(gap[1],gap[2])}). Negative favors this model. Each person counts once.</p>`:'<p>Baseline comparison inconclusive.</p>'}
      <p>${esc(e.verdict||'No comparative verdict')}. Numbers includes scores and coverage on held-out observations.</p>`
      :`<p role="status">No held-out validation. ${esc(e?.why||'Treat projections as exploratory.')}</p>`}
    ${b.usable===false?'<p role="alert">A simpler forecast performed better. Projection is unavailable.</p>':''}
    <details><summary>Diagnostics and fit inputs</summary>
      ${(b.checks||[]).map(c=>`<p>${esc(c.name)} · ${esc(c.rows.map(row=>row.map(show).join(' ')).join(' / '))}</p>`).join('')}
      <pre style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(JSON.stringify(q,null,2))}</pre>
    </details></details>`;
}
function sweepPanel(b) {
  if(!b.exposures.length || !b.usable) return '';
  return `<details><summary>Compare exposure levels</summary>
    <form id="sweep"><p>Baseline is each participant’s usual exposure. Only the chosen exposure changes throughout the horizon. Other exposures stay at usual levels.</p>
      <label>Exposure<select name="variable">${pick(b.exposures.map(x=>[x,x]))}</select></label>
      <label>Days<input name="days" type="number" required min="1" max="365" value="28"></label>
      <label>Alternatives as percentages of usual<input name="levels" required placeholder="90, 110"></label>
      <fieldset><legend>Participants · leave empty for the full cohort</legend>
        <div class="ticks">${b.persons.map(id=>`<label><input type="checkbox" name="person" value="${esc(id)}">${esc(id)}</label>`).join('')}</div>
      </fieldset>
      <p class="fine">Enter up to five alternatives. The model checks support before projecting. Changes are hypothetical.</p>
      <button class="go"${busy?' disabled':''}>Preview comparisons</button></form></details>`;
}
function sweepRequest(form, model) {
  const days=Number(form.get('days')), only=form.get('variable'), who=form.getAll('person');
  const values=form.get('levels').split(',').map(x=>x.trim());
  const levels=values.map(Number);
  if(!model.body.exposures.includes(only) || !Number.isInteger(days) || days<1 || days>365) throw Error('Choose an exposure and 1 to 365 days.');
  if(levels.length>5 || new Set(levels).size!==levels.length || levels.includes(100) ||
      values.some(v=>!/^\d+(?:\.\d+)?$/.test(v)) || levels.some(v=>v>300))
    throw Error('Enter one to five distinct percentages from 0 to 300. The 100% baseline is included.');
  const plans=[100,...levels].map(percent=>({name:percent===100?'As usual':percent+'%',phases:[{days,percent,only}]}));
  return {model:model.digest,days,plans,...(who.length?{who}:{}),accept_exploratory:false};
}
function scenarioContext(p) {
  if(!p?.request) return '';
  return `<details><summary>Scenario assumptions · ${esc(p.model.slice(0,12))}</summary>
    <p>${p.plan?'Constrained search':'Hypothetical comparison'} · ${esc(p.origin)}. Differences depend on the fitted model and the exposure assumptions.</p>
    <pre style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(JSON.stringify(p.request,null,2))}</pre></details>`;
}
function estimates(b) { const E = Object.fromEntries(b.tables[0].rows.map(r => [r[0], r])), P = b.tables.at(-1), u = esc(b.unit || ''), out = [], F = b.tables.find(t => t.title.startsWith('Forecasts')), n = b.persons.length;
  b.exposures.forEach((x, k) => { const e = E[`${x}, 10% above usual for a long time`], f = E[`${x}, fading time in days`], v = P.rows.map(r => r[5 + 3 * k]); out.push(card({name: `10% more ${esc(x)}`, note: 'kept up', value: (e[1] > 0 ? '+' : '') + brief(e[1]), unit: u, plot: micro.dots({v, zero: 0, tint: signs, label: `Effect in each of ${n} persons`}), foot: `95%: ${range(e[2], e[3])}. Single persons: ${range(Math.min(...v), Math.max(...v))}`}), card({name: `${esc(x)} fades in`, value: show(+f[1].toPrecision(2)), unit: 'days', side: range(+f[2].toPrecision(2), +f[3].toPrecision(2)), foot: 'After this time about a third of the effect is left'}), card({name: 'Recorded range', note: esc(x), value: `${b.support[k][0].toFixed(0)} to ${b.support[k][1].toFixed(0)}`, unit: '%', foot: 'of usual. Plans inside this range rest on records'})); });
  if (F) out.push(card({name: 'Error on later tests', note: `${b.evaluation.tests} tests`, value: brief(F.rows[0][2]), unit: u, plot: micro.bars({v: F.rows.map(r => r[2]), tint: (q, i) => i ? MUTE : INK[1], label: F.rows.map(r => `${r[0]}: ${show(r[2])}`).join('. ')}), foot: `Lower is better. Blue: this model. Then ${F.rows.slice(1).map(r => esc(r[0].toLowerCase())).join('; ')}`}), card({name: 'Later tests inside the range', value: show(+F.rows[0][5].toFixed(0)), unit: '%', foot: 'Should be near 95. The model had not seen these tests'}));
  const lv = P.rows.slice(0, 40); out.push(card({name: 'Own levels', note: `${n} persons`, value: range(+Math.min(...P.rows.map(r => r[2])).toPrecision(3), +Math.max(...P.rows.map(r => r[2])).toPrecision(3)), plot: micro.spans({v: lv.map(r => r[2]), low: lv.map(r => r[3]), high: lv.map(r => r[4]), label: 'Own level of each person'}), foot: `${u ? `In ${u}. ` : ''}One dot per person${P.rows.length > 40 ? ', the first 40' : ''}`})); const s = E['Scatter of one test (SD)'], d = E['Unexplained drift in 28 days (SD)']; out.push(card({name: 'One test scatters by', value: brief(s[1]), unit: u, foot: `95%: ${range(s[2], s[3])}. A smaller change in one test says little`})); if (d) out.push(card({name: 'Drift nothing explains', note: 'in 28 days', value: brief(d[1]), unit: u, foot: `95%: ${range(d[2], d[3])}. Sleep, illness, technique, or what was not recorded`})); return out.join(''); }
/** Who responds more, and what moves together. */
/** What a newer revision changed. */
const changes = r => r.tables[0].rows.map(q => card({name: esc(q[0]), value: (q[7] > 0 ? '+' : '') + brief(q[7]), plot: micro.spans({v: [q[1], q[4]], low: [q[2], q[5]], high: [q[3], q[6]], tint: (v, i) => i ? INK[1] : MUTE, label: 'Older and newer estimate'}), foot: `${brief(q[1])}, then ${brief(q[4])}. ${q[8] ? 'More than the uncertainty' : 'Within the uncertainty'}`})).join('');
/** Each plan against the first. */
const differences = p => p.curves.length < 2 ? '' : (p.plan ? Object.entries(p.plan.percent).map(([c, v]) => card({name: 'Plan found', note: esc(c), value: v.map(x => x.toFixed(0)).join(', '), unit: '%', plot: micro.bars({v, mark: 100, tint: () => INK[1], label: `${c} in each phase, percent of usual`}), foot: `For ${p.plan.phases.join(', ')} days. The line is as usual`})).join('') : '') + p.tables.find(t => t.title.startsWith('Difference from')).rows.map(q => { const who = p.tables.at(-1).rows.filter(x => x[1] === q[0]).map(x => x[2]); return card({name: esc(q[0]), note: `day ${p.days.length}`, value: (q[1] > 0 ? '+' : '') + brief(q[1]), unit: esc(p.unit || ''), side: range(q[2], q[3]), plot: micro.dots({v: who, zero: 0, tint: signs, label: `Difference in each of ${who.length} persons`}), foot: `Higher in ${who.filter(v => v > 0).length} of ${who.length} persons`}); }).join('');

// screens ----------------------------------------------------------------------------------------------
const when = t => new Date(t).toLocaleString('en-GB', {day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'});
let displayedTables = [];
function tablePage(t, index, start=0) {
  const total=t.rows.length, stop=Math.min(total,start+500);
  const button=(offset,label)=>`<button class="quiet" data-page="${offset}" data-index="${index}">${label}</button>`;
  const pager=total>500 ? `<div class="row">${start ? button(start-500,'Previous') : ''}<span aria-live="polite">Rows ${start+1}–${stop} of ${total}</span>${stop<total ? button(stop,'Next') : ''}</div>` : '';
  return `<h2 tabindex="-1" style="margin:18px 0 8px">${esc(t.title)}</h2>${pager}<table><thead><tr>${t.head.map(h => `<th scope="col">${esc(h)}</th>`).join('')}</tr></thead><tbody>${t.rows.slice(start,stop).map(r => `<tr>${r.map(v => `<td>${esc(show(v))}</td>`).join('')}</tr>`).join('')}</tbody></table>`;
}
const table = (t,i) => `<div data-result-table>${tablePage(t,i)}</div>`;
/** The first sentence is the answer; the rest explains it. */
const headline = t => { const i = t.length > 110 ? t.indexOf('. ') : -1; return i < 0 ? `<h1 class="h1b">${esc(t)}</h1>` : `<h1 class="h1b">${esc(t.slice(0, i + 1))}</h1><p>${esc(t.slice(i + 2))}</p>`; };
const exits = (d, kinds) => `<div class="rule"><h2>Take it with you</h2><div class="row">${kinds.map(([k, t]) => `<button class="quiet" data-export="${k}" data-digest="${d}">${t}</button>`).join('')}</div></div>`;
const bring = () => `<form id="bring"><label><span>${V ? 'Bring in another file' : 'File'}<small class="hint">CSV, Excel or Parquet. One row per measurement works best.</small></span><input type="file" name="file" accept=".csv,.tsv,.txt,.xlsx,.parquet" required></label></form>`;
let rests = [], paper = null, asked = null, draft = null, trial = null, found = null, hunt = false, model = null, other = null, making = null, planned = null, told = null, numbers = !World.ok, chose = false, step = 'filter', method = 'describe', given = {};
function workflow(a) {
  if (a.capability === 'calibrate') {
    if (a.review) return '';
    const datasets = Object.entries(a.datasets);
    if (!datasets.length) return '<p>Bring in the squad\'s training and test files under Connect first.</p>';
    return `<form id="choose-twin"><label>Dataset<select name="dataset" required>${pick(datasets, '', 'Choose a dataset')}</select></label>
      <label>Person ID<input name="athlete" required maxlength="128"></label><label>Test metric<input name="metric" required maxlength="128"></label>
      <label>Exposure<select name="dose" required><option value="">Choose an exposure</option><option value="volume_load">Volume load</option><option value="session_rpe">Session RPE</option><option value="sets">Sets</option></select></label>
      <button class="go">Review calibration</button></form>`;
  }
  if (a.capability === 'export') {
    const items = [...START.briefs, ...START.results, ...START.outcomes, ...START.plans].sort((x, y) => y.at.localeCompare(x.at));
    return items.length ? `<div class="shelf">${items.map(x => `<button data-export=".zip" data-digest="${x.digest}">Export ${esc(x.name)}<small>${when(x.at)} / ${x.digest.slice(0,12)}</small></button>`).join('')}</div>` : '<p>Save a result or brief first.</p>';
  }
  if (a.capability === 'compare_models' || a.capability === 'restore_sheet') {
    const compare = a.capability === 'compare_models';
    const options = Object.entries(compare ? START.models : START.sheets).flatMap(([title, versions]) =>
      versions.slice(1).map((old, i) => `<button data-inspect="${old.digest}" ${compare ? `data-newer="${versions[i].digest}"` : ''}>${esc(title)} / ${when(old.at)}<small>${compare ? 'Compare with ' + when(versions[i].at) : 'View revision'} / ${old.digest.slice(0,12)}</small></button>`));
    return options.length ? `<div class="shelf">${options.join('')}</div>` : '<p>Save at least two revisions under the same name first.</p>';
  }
  return a.understood ? '<div class="row"><button class="go" data-review>Open it to check and run</button></div>' : '';
}
const pulse = PulseStudy({post, show, esc, tell, draw, work: (...args) => work(...args), active: () => Desk.on && at === 'pulse'});
let entries = [], record, checked, comparison;
/** Stored names and kinds in words: a path becomes parts, an underscore a space. */
const readable = n => String(n).split('/').filter((x, i, all) => i || all.length < 2 || !/^(analyse|twin|sheet|model|plan)$/.test(x)).map(x => x.replaceAll('_', ' ')).join(' · ').replace(/[A-Z]{2,}(?: [A-Z]{2,})+/g, x => x.toLowerCase()), KIND = k => ({squad:'Plan comparison', rank:'Match Day ranking', analyse: 'Results', add_sheet: 'Sheets', sheet: 'Sheets', dataset: 'Squad data', fit_model: 'Models', project_model: 'Plans', search_plans: 'Plans found', register_experiment: 'Experiments', analyse_experiment: 'Experiment results', write_brief: 'Briefs', pulse_study: 'Twin studies', twin: 'Digital twins'})[k] || human(String(k));
const workflowMethods = new Set(Object.keys(TITLES));
let editing = null;
let planDraft = {question:'',steps:[],handoff:''}, planPreview = null;
function emptyLink() { return {requires:[], role:'methodologist', note:''}; }
const kindOf = values => {
  const known=values.filter(v=>v!==null);
  if (!known.length) return null;
  if (known.every(Number.isFinite))
    return known.every(Number.isSafeInteger)?'integer':known.some(v=>Number.isInteger(v)&&!Number.isSafeInteger(v))?null:'number';
  return known.every(v=>typeof v==='boolean')?'boolean':known.every(v=>typeof v==='string')?'category':null;
};
function takeTable(k) {
  const t=port.tables[k];
  port.table=k;
  port.available=Object.fromEntries(t.head.map((h,i)=>{
    const unit=/\(([^()]*)\)$/.exec(h)?.[1];
    const type=t.head.indexOf(h)===t.head.lastIndexOf(h)?kindOf(t.rows.map(r=>r[i])):null;
    return [h,{type,role:null,unit:START.units.includes(unit)?unit:null}];
  }));
  port.columns=Object.fromEntries(Object.entries(port.available).filter(([,v])=>v.type));
}
function toggleColumn(key,enabled) {
  if (!Object.hasOwn(port.available,key) || !port.available[key].type) return;
  if (enabled) port.columns={...port.columns,[key]:port.available[key]};
  else delete port.columns[key];
}
const portPanel = () => `<div class="rule"><h2>Use a result table of step ${port.source}</h2>
  <label>Table<select data-port-table>${pick(port.tables.map((t, i) => [i, t.title]), port.table)}</select></label>
  <details data-port-fields><summary>Columns, roles and units · ${Object.keys(port.columns).length} selected</summary>
  ${Object.entries(port.available).map(([c,x])=>!x.type ? `<p>${esc(c)} · unavailable. Check duplicate names, missing or mixed values and numeric precision.</p>` :
    `<fieldset><legend><label><input type="checkbox" data-port-use="${esc(c)}" ${Object.hasOwn(port.columns,c)?'checked':''}>${esc(c)} · ${esc(x.type)}</label></legend>
    <fieldset ${Object.hasOwn(port.columns,c)?'':'disabled'}>
    <label>Role<select data-port-role="${esc(c)}">${pick((numeric([c, x]) ? ['outcome'] : ['group']).map(v => [v, human(v)]), x.role, 'none')}</select></label>
    ${numeric([c, x]) ? `<label>Unit<input list="units" autocomplete="off" data-port-unit="${esc(c)}" value="${esc(x.unit || '')}"></label>` : ''}</fieldset></fieldset>`).join('')}</details>
  <p class="fine">Use one measurement per description. Enter its original unit for each statistic. Leave counts without units or roles. Summary rows cannot establish independent subjects or a time axis. Other numerical columns need a verified unit in the heading.</p>
  <button class="quiet" data-wf="unport">Cancel</button></div>`;
const resultPorts = {
  decimate: 'filtered_signal', drift_alignment: 'aligned_signal',
  trace_projection: 'reconstruction_error', random_slopes: 'score_gain',
  registered_curves: 'aligned_time_mean'
};
async function reviseTable(draft, from, run, preview) {
  if (JSON.stringify(draft)!==from.snapshot) throw Error('The workflow changed. Choose the table again.');
  if (!Object.keys(from.columns).length) throw Error('Select at least one table column.');
  const source=from.source, index=from.replace;
  const step={sheet:draft.steps[source-1].sheet,input:{source,table:from.numbers[from.table],columns:structuredClone(from.columns)},run};
  let next=structuredClone(draft);
  if (index===undefined) {
    if (next.steps.length>=6) throw Error('This workflow already has six steps.');
    next.links ??= next.steps.map(emptyLink);
    next.steps.push(step);
    next.links.push({...emptyLink(),requires:[source],role:'computational'});
  } else {
    if (next.steps[index]?.input?.source!==source) throw Error('The numerical source changed.');
    next=await reviseSource(next,index,step,preview);
  }
  await preview({...next,question:next.question.trim().length<5?'Check numerical dependencies':next.question});
  return next;
}
async function reviseSource(draft, index, request, preview) {
  const next=structuredClone(draft);
  const changed=new Set([index+1]);
  next.steps[index]=structuredClone(request);
  for (const [i,step] of next.steps.entries()) {
    const source=(step.input || step.run).source;
    if (!changed.has(source)) continue;
    if (draft.steps[index].run.method!==request.run.method)
      throw Error('The method changed. Reconnect its numerical outputs before replacing it.');
    step.sheet=next.steps[source-1].sheet;
    changed.add(i+1);
  }
  if (changed.size>1) {
    // Validate all descendants on a copy. Never retain a binding by ordinal alone.
    const inspect=async plan=>{
      const result=await preview({...plan,question:plan.question.trim().length>=5?plan.question:'Check numerical dependencies'});
      return plan.steps.map(step=>{
        if (!step.input || !changed.has(step.input.source)) return null;
        const {source,table}=step.input;
        const output=result.tables.filter(t=>t.title.startsWith(source+'. '))[table-1];
        if (!output) throw Error('A connected result table is unavailable.');
        return [output.title,output.head];
      });
    };
    const before=await inspect(draft), after=await inspect(next);
    if (JSON.stringify(before)!==JSON.stringify(after))
      throw Error('A connected table changed. Review its columns and reconnect it first.');
  }
  return next;
}
// The graph of a workflow: sheets on the left, every step to the right of what it uses. Full lines carry numbers, dashed lines carry evidence.
let mapping = false, chosen = 0;
const readsFrom = step => (step.input || step.run).source || 0, stepName = step => TITLES[step.run.method] || 'Result summary';
const sheetName = id => Object.entries(START.sheets).find(([, all]) => all.some(r => r.digest === id))?.[0] || id.slice(0, 10);
function graph() {
  const W = 172, H = 116, GX = 52, GY = 20, {steps, links} = planDraft, uses = i => links?.[i]?.requires || [];
  const sheets = [...new Set(steps.filter(s => !readsFrom(s)).map(s => s.sheet))], depth = [], columns = [sheets.length];
  const spot = steps.map((s, i) => { const d = depth[i] = 1 + Math.max(0, ...[readsFrom(s), ...uses(i)].filter(Boolean).map(j => depth[j - 1])); columns[d] ??= 0; return [d, columns[d]++]; });
  const xy = ([c, r]) => [c * (W + GX), r * (H + GY) + (Math.max(...columns) - columns[c]) * (H + GY) / 2];
  const line = (from, to, kind) => { const [x1, y1] = xy(from), [x2, y2] = xy(to), a = x1 + W, m = (x2 - a) / 2; return `<path class="${kind}" d="M${a} ${y1 + H / 2}C${a + m} ${y1 + H / 2} ${x2 - m} ${y2 + H / 2} ${x2} ${y2 + H / 2}"/>`; };
  const paths = steps.map((s, i) => line(readsFrom(s) ? spot[readsFrom(s) - 1] : [0, sheets.indexOf(s.sheet)], spot[i], 'data') + uses(i).filter(j => j !== readsFrom(s)).map(j => line(spot[j - 1], spot[i], 'evidence')).join('')).join('');
  const place = p => { const [x, y] = xy(p); return `style="left:${x}px;top:${y}px;width:${W}px;height:${H}px"`; };
  const width = columns.length * (W + GX) - GX, height = Math.max(...columns) * (H + GY) - GY;
  return `<header><h2>Workflow, ${many(steps.length, 'step')}</h2><button class="quiet" data-wf="unmap" style="margin-left:auto">Close</button></header>
    <p class="fine">Full line: the step reads these numbers. Dashed line: evidence it leans on. Drag from the dot of a step to a later step to add evidence, or tick it in the controls.</p>
    <div class="wf" style="width:${width}px;height:${height}px"><svg width="${width}" height="${height}" aria-hidden="true">${paths}<path class="evidence" id="wf-pull"/></svg>
    ${sheets.map((id, i) => `<div class="wf-node wf-sheet" ${place([0, i])}><small>Sheet</small><b>${esc(sheetName(id))}</b><small>${esc(id.slice(0, 10))}</small></div>`).join('')}
    ${steps.map((s, i) => { const from = readsFrom(s), more = uses(i).filter(j => j !== from), text = from ? s.input ? `Table ${s.input.table} of step ${from}` : `${human(s.run.port)} of step ${from}` : `Sheet ${sheetName(s.sheet)}`, q = planPreview && lead({method: s.run.method, tables: planPreview.tables?.filter(t => t.title.startsWith(`${i + 1}. `)) || []});
      return `<div class="wf-node" data-wf-node="${i}" ${place(spot[i])}><button data-wf="choose" data-index="${i}" aria-pressed="${i === chosen}" aria-label="Step ${i + 1}, ${esc(stepName(s))}. Reads ${esc(text)}.${more.length ? ` Uses evidence from step ${more.join(', ')}.` : ''}"><small>Step ${i + 1}${planPreview ? ', calculated' : ''}</small><b>${esc(stepName(s))}</b>${q ? `<b class="wf-num">${show(+q.v.toPrecision(3))}<small> ${esc(q.unit)}</small></b>` : ''}<small>${esc(text)}</small></button>${i < steps.length - 1 ? `<i data-wf-pull="${i}" title="Drag to a later step"></i>` : ''}</div>`; }).join('')}</div>`;
}
function link(from, to) {                      // 0-based steps
  if (from === to) return;
  if (from > to) return tell('A step can only use an earlier step.');
  planDraft.links ??= planDraft.steps.map(emptyLink);
  const needs = planDraft.links[to].requires;
  if (needs.includes(from + 1)) return tell('These two steps are linked already.');
  needs.push(from + 1); needs.sort((a, b) => a - b); planPreview = null; chosen = to; draw();
}
hear('pointerdown', e => {
  const dot = e.target.closest?.('[data-wf-pull]');
  if (!dot || busy || e.button) return;
  e.preventDefault();
  const box = dot.closest('.wf').getBoundingClientRect(), at = dot.getBoundingClientRect(), x = at.x + at.width / 2 - box.x, y = at.y + at.height / 2 - box.y, over = q => document.elementFromPoint(q.clientX, q.clientY)?.closest('[data-wf-node]');
  const move = q => { $('wf-pull')?.setAttribute('d', `M${x} ${y}L${q.clientX - box.x} ${q.clientY - box.y}`); document.querySelectorAll('.wf-over').forEach(n => n.classList.remove('wf-over')); over(q)?.classList.add('wf-over'); };
  const stop = q => { ['pointermove', 'pointerup', 'pointercancel'].forEach(n => removeEventListener(n, n === 'pointermove' ? move : stop)); $('wf-pull')?.removeAttribute('d'); document.querySelectorAll('.wf-over').forEach(n => n.classList.remove('wf-over')); const to = q.type === 'pointerup' && over(q); if (to) link(+dot.dataset.wfPull, +to.dataset.wfNode); };
  addEventListener('pointermove', move); addEventListener('pointerup', stop); addEventListener('pointercancel', stop);
});
function chosenStep() {
  const i = chosen = Math.min(chosen, planDraft.steps.length - 1), step = planDraft.steps[i], from = readsFrom(step), free = planDraft.steps.length < 6 && editing === null;
  return `<fieldset class="rule"><legend>Step ${i+1}, ${esc(stepName(step))}</legend>
    <details><summary>Who takes over, and why</summary><label>Handoff role<select data-wf-role="${i}">${pick(['steward','methodologist','computational','simulation','critic','writer'].map(v=>[v,human(v)]),planDraft.links?.[i]?.role || 'methodologist')}</select></label>
    <label>Evidence note<input maxlength="400" data-wf-note="${i}" value="${esc(planDraft.links?.[i]?.note || '')}"></label></details>
    ${planDraft.steps.slice(0,i).map((parent,j)=>`<label class="tick"><input type="checkbox" data-wf-link="${i}" ${from===j+1?'disabled':''} value="${j+1}" ${planDraft.links?.[i]?.requires.includes(j+1)?'checked':''}> Uses evidence from ${j+1}, ${esc(stepName(parent))}</label>`).join('')}
    <div class="row">${step.input ? `<button class="quiet" data-wf="editTable" data-index="${i}">Edit table step</button>` : from ? '' : `<button class="quiet" data-wf="edit" data-index="${i}">Edit</button>`}
    ${resultPorts[step.run.method] && !step.input && (step.run.method!=='registered_curves' || step.run.gaussian_grid) && free ? `<button class="quiet" data-wf="summary" data-index="${i}">Summarize ${esc(human(resultPorts[step.run.method]))}</button>` : ''}
    ${free && !port ? `<button class="quiet" data-wf="port" data-index="${i}">Use a result table</button>` : ''}
    <button class="quiet" data-wf="remove" data-index="${i}">Remove</button></div></fieldset>`;
}
function handoffReview(review) {
  return (review.methods_review || []).map(method => {
    const node = method.handoff;
    if (!node) return '';
    const {role,note,requires} = node.handoff;
    const input = node.input, prior = requires.filter(i => i!==input?.source);
    const scope = review.data_review[node.revision];
    return `<details data-reviewed-step="${node.step}"><summary>${node.step}. ${esc(human(method.method))} &middot; ${esc(role)}</summary>
      <p>${esc(scope.name)} (${esc(scope.origin)}) &middot; revision ${esc(node.revision.slice(0,12))}</p>
      ${note ? '<p>'+esc(note)+'</p>' : ''}
      ${prior.length ? '<p>Evidence only from steps '+prior.join(', ')+'</p>' : ''}
      ${input ? '<p>Numbers from step '+input.source+' via '+esc(input.port)+' &middot; receipt '+esc(input.receipt.slice(0,12))+'</p>' : ''}
      ${(method.result_tables || []).map(t=>`<p>${esc(t.title)} &middot; showing ${t.sample.length} of ${t.rows} rows</p>
        <div style="overflow:auto"><table><thead><tr>${t.columns.map(c=>'<th>'+esc(c)+'</th>').join('')}</tr></thead>
        <tbody>${t.sample.map(row=>'<tr>'+row.map(x=>'<td>'+esc(x??'Missing')+'</td>').join('')+'</tr>').join('')}</tbody></table></div>`).join('')}
      <p>Result receipt ${esc(node.receipt.slice(0,12))}. Handoff roles record the plan and do not grant approval.</p></details>`;
  }).join('');
}
function workflowControls() {
  const eligible = workflowMethods.has(answer?.method), steps = planDraft.steps.length;
  if (!steps && !eligible) return '';
  if (!mapping || !steps) return `${port ? portPanel() : ''}<div class="rule"><h2>Research workflow</h2>
    ${editing!==null ? `<p>Editing step ${editing+1}. Calculate the replacement before applying it.</p>
      ${eligible ? '<button class="quiet" data-wf="replace">Replace this step</button>':''}
      <button class="quiet" data-wf="cancel">Cancel edit</button>` :
      eligible && steps<6 ? '<button class="quiet" data-wf="add">Add this analysis</button>':''}
    ${steps && editing===null ? `<button class="quiet" data-wf="map">Open the workflow, ${many(steps,'step')}</button>`:''}</div>`;
  return `<div class="rule"><label>Question<textarea data-wf-text="question" maxlength="500">${esc(planDraft.question)}</textarea></label>
      ${chosenStep()}<details${planDraft.handoff ? ' open' : ''}><summary>Handoff notes</summary><textarea aria-label="Handoff notes" data-wf-text="handoff" maxlength="1500">${esc(planDraft.handoff)}</textarea></details>
      ${editing===null ? '<button class="quiet" data-wf="preview">Run preview</button><button class="quiet" data-wf="review">Local data and methods review</button>':''}
      ${planPreview?`<p>${esc(planPreview.reading)}</p>${handoffReview(planPreview)}<details><summary>Review inputs and assumptions</summary>
      <pre style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(JSON.stringify(planPreview.inputs ? planPreview : planPreview.request,null,2))}</pre>
      ${planPreview.cautions.map(text=>`<p>${esc(text)}</p>`).join('')}</details>
      <button class="go" data-wf="freeze">${planPreview.inputs?'Approve reviewed workflow':'Freeze workflow'}</button>`:''}</div>`;
}
hear('input', e=>{
  if(e.target.matches('[data-evidence-search]')) return filterEvidence(e.target.value);
  if(e.target.closest('#plan,#hunt,#sweep') && planned) {
    document.querySelector('[data-keepplan]')?.remove();
    if(!$('scenario-change')){
      const note=document.createElement('p');
      note.id='scenario-change'; note.setAttribute('role','status');
      note.textContent='Inputs changed. The displayed scenario uses the previous request. Preview again before saving changes.';
      $('say').prepend(note);
    }
  }
  if(e.target.closest('#twin-work')) {
    const form=e.target.closest('form');
    if(e.target.name!=='explore') form.elements.explore.checked=false;
    twinDraft=Object.fromEntries(new FormData(form)); twinPending=twinResult=null;
    form.parentElement.querySelector('[data-save-twin]')?.remove();
    if(e.target.name==='tool') draw();
    else if(!form.parentElement.querySelector('[role=status]') && form.nextElementSibling) {
      const note=document.createElement('p'); note.setAttribute('role','status');
      note.textContent='Inputs changed. Preview again to update the previous result below.';
      form.after(note);
    }
    return;
  }
  if(e.target.closest('#register')) designDraft=read($('register').querySelector('[data-group]'));
  if(e.target.matches('[data-method-search]')) {
    const box=e.target.closest('details'), query=e.target.value.toLowerCase().trim();
    let count=0;
    for(const item of box.querySelectorAll('[data-way]')) {
      item.hidden=!(item.dataset.way+' '+item.textContent.toLowerCase()).includes(query);
      if(!item.hidden) count++;
    }
    box.querySelector('[role=status]').textContent=many(count,'method');
    return;
  }
  const p = e.target.dataset;
  if (p.portMethod !== undefined) { method=e.target.value; given={}; answer=null; return draw(); }
  if (p.portTable !== undefined) { takeTable(+e.target.value); given = {}; return draw(); }
  if (p.portUse !== undefined) {
    toggleColumn(p.portUse,e.target.checked); given={}; draw();
    const fields=document.querySelector('[data-port-fields]');
    if (fields) {
      fields.open=true;
      [...fields.querySelectorAll('[data-port-use]')].find(n=>n.dataset.portUse===p.portUse)?.focus();
    }
    return;
  }
  if (p.portRole !== undefined) { port.columns[p.portRole].role = e.target.value || null; return; }
  if (p.portUnit !== undefined) { port.columns[p.portUnit].unit = e.target.value.trim() || null; return; }
  if (e.target.closest('#method')) {
    if (!port && !e.target.matches('[data-method]')) formDrafts.set(digest+'/'+method,read($('method').querySelector('[data-group]')));
    document.querySelectorAll('[data-wf="replace"],[data-wf="add"],[data-keep]').forEach(b=>b.remove());
    if (answer) {
      const warning = document.createElement('p');
      warning.setAttribute('role','status');
      warning.textContent = 'Inputs changed. The displayed result uses the previous inputs. Calculate again before saving.';
      $('say').prepend(warning);
      $('numbers').hidden = $('sheet').hidden = true;
    }
    answer=null;
  }
  const d=e.target.dataset;
  const index=d.wfRole ?? d.wfNote ?? d.wfLink;
  if (index!==undefined) {
    planDraft.links ??= planDraft.steps.map(emptyLink);
    const link=planDraft.links[index];
    if (d.wfRole!==undefined) link.role=e.target.value;
    if (d.wfNote!==undefined) link.note=e.target.value;
    if (d.wfLink!==undefined) link.requires=Array.from(document.querySelectorAll(`[data-wf-link="${index}"]:checked`),el=>Number(el.value));
    planPreview=null;
    document.querySelector('[data-wf="freeze"]')?.remove();
    if (mapping) $('sheet').innerHTML=graph();
  }
  if (e.target.dataset.wfText) {
    planDraft[e.target.dataset.wfText] = e.target.value;
    planPreview=null;
    document.querySelector('[data-wf="freeze"]')?.remove();
  }
});
hear('click', e=>{
  const b=e.target.closest('[data-wf]');
  if (!b || busy) return;
  const action=b.dataset.wf, i=Number(b.dataset.index);
  if (action==='choose' || action==='map' || action==='unmap') {
    if (action==='choose') chosen=i; else mapping=action==='map';
    draw(); document.querySelector(mapping?`[data-wf="choose"][data-index="${chosen}"]`:'[data-wf="map"]')?.focus(); return;
  }
  work(async()=>{
    if (action==='freeze') {
      if (!planPreview) throw Error('Preview the current workflow first.');
      const saved=planPreview.inputs ? await post({do:'execute_workflow_review',review:planPreview}) :
        await post({do:'ask',capability:'workflow',keep:true,request:planDraft,preview:planPreview.preview});
      planPreview=null; mapping=false; await ledger(saved.digest); at='records'; return;
    }
    planPreview=null;
    if (action==='preview' || action==='review') {
      const request=structuredClone(planDraft);
      const result=await post(action==='review'?{do:'review_workflow',request}:{do:'ask',capability:'workflow',request});
      if (JSON.stringify(request)===JSON.stringify(planDraft)) planPreview=result;
    }
    if (action==='summary') {
      const step=planDraft.steps[i], port=resultPorts[step.run.method];
      if (!port || planDraft.steps.length>=6) throw Error('Choose an available numerical result.');
      planDraft.links ??= planDraft.steps.map(emptyLink);
      planDraft.steps.push({sheet:step.sheet,run:{method:'result_summary',source:i+1,port}});
      planDraft.links.push({...emptyLink(),requires:[i+1],role:'computational'}); chosen=planDraft.steps.length-1;
    }
    if (action==='port' || action==='editTable') {
      const replace=action==='editTable' ? i : undefined;
      const original=planDraft.steps[i], source=replace===undefined ? i+1 : original.input.source;
      const snapshot=JSON.stringify(planDraft);
      const steps=planDraft.steps.slice(0,source), found=await post({do:'ask',capability:'workflow',request:{question:'Result tables of a step',steps,links:(planDraft.links || steps.map(emptyLink)).slice(0,source)}});
      if (snapshot!==JSON.stringify(planDraft)) throw Error('The workflow changed. Choose the table again.');
      const outputs=found.tables.filter(t=>t.title.startsWith(source+'. '));
      const tables=outputs.filter(t=>t.rows.length>1), numbers=tables.map(t=>outputs.indexOf(t)+1);
      if (!tables.length) throw Error('This step has no table with several rows.');
      const selected=replace===undefined ? 0 : numbers.indexOf(original.input.table);
      if (selected<0) throw Error('The connected table is no longer available.');
      port={source,tables,numbers,replace,snapshot};
      takeTable(selected); given={}; answer=null;
      if (replace!==undefined) {
        port.columns=structuredClone(original.input.columns);
        for (const [key,spec] of Object.entries(port.columns)) {
          if (!Object.hasOwn(port.available,key) || !port.available[key].type)
            throw Error('An original input is no longer a usable column. Reconnect the source table.');
          port.available[key]=spec;
        }
        method=original.run.method; given={...original.run}; delete given.method;
      }
      mapping=false;
    }
    if (action==='unport') { port=null; given={}; mapping=true; }
    if (action==='add') {
      planDraft.steps.push(structuredClone(answer.request));
      planDraft.links?.push(emptyLink()); chosen=planDraft.steps.length-1;
    }
    if (action==='cancel') editing=null;
    if (action==='replace' && editing!==null) {
      const original=structuredClone(planDraft);
      const next=await reviseSource(original,editing,answer.request,
        request=>post({do:'ask',capability:'workflow',request}));
      if (JSON.stringify(original)!==JSON.stringify(planDraft)) throw Error('The workflow changed. Review your edit again.');
      planDraft=next;
      tell('Step updated. Preview all dependent results again before freezing.');
      editing=null;
    }
    if (action==='remove') {
      if (planDraft.links?.some(link=>link.requires.includes(i+1))) throw Error('Remove dependent links before removing this analysis.');
      planDraft.steps.splice(i,1);
      planDraft.steps.forEach(step=>{const from=step.input||step.run; if(from.source>i+1) from.source--;});
      planDraft.links?.splice(i,1);
      planDraft.links?.forEach(link=>{link.requires=link.requires.map(j=>j>i+1?j-1:j);});
      editing=null; mapping=planDraft.steps.length>0;
    }
    if (action==='edit') {
      const step=planDraft.steps[i];
      await open(step.sheet,true); method=step.run.method; given={...step.run}; delete given.method;
      answer=null; editing=i; mapping=false;
    }
    if (action==='fork') {
      editing=null; planDraft=structuredClone(record.details.request);
      await open(planDraft.steps[0].sheet,true); answer=null; at='stats'; mapping=true; chosen=0;
    }
  });
});
let archivePage=null, archiveSelection=null, savedTwin=null;
function replayReceipt(check) {
  const strict=check.comparison==='exact-scientific-payload';
  const verdict=strict ? (check.matches?'Scientific payload matches exactly':'Scientific payload differs') :
    (check.matches?'Recorded comparison passed':'Recorded comparison failed');
  const context=check.same_environment===undefined ? '' :
    (check.same_environment?'Recorded environment matches.':'Recorded environment differs or is incomplete.');
  const delta=check.largest_relative_difference;
  return `${(check.restrictions || check.withdrawn || []).map(c=>`<p>${esc(c)}</p>`).join('')}
    <p role="status"><b>${verdict}</b> ${context}
    ${!strict && check.comparison==='legacy-relative' ? (check.exact_payload?'Compared payload matches exactly.':'Relative comparison only. The payload differs.') : ''}</p>
    ${check.where?`<p>Largest difference at ${esc(check.where)}${Number.isFinite(delta)?' · relative difference '+esc(String(delta)):''}</p>`:''}
    ${check.recorded?`<details><summary>Replay environments</summary><pre>${esc(JSON.stringify({recorded:check.recorded,current:check.current},null,2))}</pre></details>`:''}`;
}
function libraryView(library) {
  const groups=Object.entries(library).map(([name,rows])=>`
    <section aria-label="${esc(name)}"><h2>${esc(name)} · ${rows.length}</h2>
      ${rows.map(row=>`<details><summary>${esc(row.id)} · ${esc(row.name || '')} · ${esc(row.status || 'Status unrecorded')}</summary>
        <pre style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(JSON.stringify(row,null,2))}</pre></details>`).join('')}
    </section>`).join('');
  return {say:`<h1>Historical scientific library</h1>
    <p>Read-only synthetic example DS-SYNTH-001. Status, usage and limitations refer to that example only. Current analyses have separate eligibility checks.</p>
    ${Object.values(library).some(rows=>rows.length)?groups:'<p role="status">No synthetic definitions installed.</p>'}`,
    panel:'<button class="quiet" data-close-archive>Back to evidence</button>'};
}
function reportShelf() {
  if(!archivePage) return '<button class="quiet" data-archive-page="0">Browse local frozen reports</button><button class="quiet" data-science-library>Historical scientific library</button>';
  const {items,offset,next}=archivePage;
  return `<div class="rule"><h2>Frozen reports</h2><p>Read-only · configured local research archive</p>
    <div class="shelf">${items.map((x,i)=>`<button data-archive-index="${i}">${esc(x.entity_id)} · v${x.version}<small>${when(x.created_at)} · ${esc(x.content_hash.slice(0,12))}</small></button>`).join('')||'<p>No frozen reports here.</p>'}</div>
    <div class="row">${offset?`<button class="quiet" data-archive-page="${offset-50}">Previous</button>`:''}
    ${next?`<button class="quiet" data-archive-page="${next}">Next</button>`:''}
    <button class="quiet" data-close-archive>Back to evidence</button></div></div>`;
}
function reportView({identity,report,difference}) {
  const alternatives=report.alternatives || [];
  const value=x=>x===null?'<em>Not recorded</em>':`<pre style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(x)}</pre>`;
  const changes=difference?`<section aria-label="Frozen version comparison">
    <h2>v${identity.version} compared with v${difference.other.version}</h2>
    <p class="fine" style="overflow-wrap:anywhere">Comparison content · ${esc(difference.other.content_hash)}</p>
    <p role="status">${many(difference.changes.length,'changed field')} in the frozen content.</p>
    ${difference.changes.map(c=>`<details${['title','summary','conclusion','data_revision'].includes(c.field)?' open':''}>
      <summary>${esc(c.field.replaceAll('_',' '))}</summary>
      <strong>Selected · v${identity.version}</strong>${value(c.selected)}
      <strong>Compared · v${difference.other.version}</strong>${value(c.compared)}
    </details>`).join('')}</section>`:'';
  return {say:`<div class="scope">Historical report · v${identity.version}</div><h1 class="h1b">${esc(report.title)}</h1>
    <p>Frozen ${when(identity.created_at)}. Historical claims retain their original scope. No analysis was rerun.</p>
    <p class="fine" style="overflow-wrap:anywhere">Frozen content · ${esc(identity.content_hash)}</p>
    <div class="row">${report.html?`<button class="quiet" data-report-download="html">Export HTML</button>`:''}
    <button class="quiet" data-report-download="document">Export stored JSON</button></div>
    ${report.sha256?`<p class="fine" style="overflow-wrap:anywhere">Rendered HTML SHA-256 · ${esc(report.sha256)}</p>`:''}
    ${alternatives.length?`<label>Another frozen version<select id="archive-alternative">
      ${pick(alternatives.map((v,i)=>[i,'v'+v.version+' · '+v.content_hash.slice(0,12)]),difference?.index ?? 0)}
    </select></label><button class="quiet" data-compare-archive>Compare frozen versions</button>`:''}
    ${report.context?`<details><summary>Study and data at freeze</summary>
      ${Object.entries(report.context).map(([key,record])=>`<strong>${esc(key)}</strong>${value(record)}`).join('')}</details>`:''}
    ${changes}
    <div style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(report.text)}</div>
    <details><summary>Stored document</summary><pre style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(report.document)}</pre></details>`,
    panel:reportShelf()};
}
let evidenceQuery='';
function filterEvidence(value) {
  evidenceQuery=value;
  const terms=value.toLowerCase().trim().split(/\s+/), box=$('evidence-index');
  let count=0;
  for(const group of box.querySelectorAll('details')) {
    let shown=0;
    for(const button of group.querySelectorAll('[data-record]')) {
      const text=(button.dataset.record+' '+button.title+' '+button.textContent+' '+group.querySelector('summary').textContent).toLowerCase();
      button.hidden=!terms.every(word=>text.includes(word));
      if(!button.hidden) shown++;
    }
    group.hidden=!shown;
    group.open=value.trim()?!!shown:group.hasAttribute('data-expanded');
    count+=shown;
  }
  box.querySelector('[role=status]').textContent=many(count,'version');
}
function evidenceSources(details) {
  if(!details?.sources?.length) return '';
  return `<details><summary>Source records</summary><div class="shelf">${details.sources.map(x=>`<button data-record="${x.digest}">${esc(readable(x.name))}<small>v${x.version} · ${x.digest.slice(0,12)}</small></button>`).join('')}</div></details>`;
}
function sheetRevision(d,other) {
  if(!d.columns || d.rows===undefined) return '';
  const fields=Object.keys(d.columns);
  let changes='';
  if(other?.columns) {
    const names=new Set([...fields,...Object.keys(other.columns)]);
    changes=[...names].flatMap(k=>{
      const a=d.columns[k], b=other.columns[k];
      if(!a || !b) return [esc(k)+(a?' only in selected revision':' only in comparison')];
      return ['type','role','unit'].filter(key=>a[key]!==b[key]).map(key=>
        esc(k)+' · '+key+' · '+esc(a[key]||'unset')+' vs '+esc(b[key]||'unset'));
    }).map(s=>'<li>'+s+'</li>').join('');
  }
  return `<h2>Dataset</h2><p>${many(d.rows,'row')} · ${many(fields.length,'variable')} · ${many(d.issues.length,'quality flag')}</p>
    ${other?.columns?`<p>Compared with ${many(other.rows,'row')} and ${many(Object.keys(other.columns).length,'variable')}.</p>
      ${changes?'<ul>'+changes+'</ul>':'<p>Same variable names, types, roles and units. Values may differ.</p>'}`:''}`;
}
let verification = null;
function integrityControls(result) {
  const action = '<button class="quiet" data-integrity>Check every file</button>';
  if (!result) return action;
  const bad = result.damaged, missing = result.missing;
  const ok = result.sqlite === 'ok' && !bad.length && !missing.length;
  const examples = list => list.slice(0,10).map(x=>esc(x)).join(', ');
  return action+`<div data-check-result role="status"><p>${ok?'Workspace intact at last check.':'Workspace integrity check failed.'}
    Checked ${result.objects} objects and ${result.files} stored files. SQLite · ${esc(result.sqlite)}</p>
    ${ok?'':`<p>Damaged · ${bad.length} ${examples(bad)}</p><p>Missing · ${missing.length} ${examples(missing)}</p>
    <p>Showing up to ten identities per list. Preserve the workspace and check a separate backup before restoring.</p>`}
    <p class="fine">This checks stored data and references. It cannot confirm scientific validity or the original external files.</p></div>`;
}
async function ledger(id) {
  verification = null;
  archiveSelection=archivePage=savedTwin=null;
  entries = (await post({do:'records'})).entries;
  checked = comparison = null;
  record = id ? await post({do:'records', digest:id}) : null;
}
function programmeForm() {
  const squads = entries.filter(e=>e.kind==='dataset');
  if (!squads.length) return '<p>Import a squad in Squad labs to compare programmes.</p>';
  return `<details><summary>Compare a programme</summary><form id="programme">
    <label>Squad<select name="dataset">${squads.map(e=>`<option value="${e.digest}">${esc(e.name)} · v${e.version}</option>`).join('')}</select></label>
    ${[['metric','Metric'],['who','Participants · comma-separated IDs'],['against','Comparison IDs · optional'],['start','Start','date'],['end','End','date']].map(([k,t,type])=>`<label>${t}<input type="${type||'text'}" name="${k}" ${k==='against'?'':'required'}></label>`).join('')}
    <label>Window · days<input type="number" name="window" min="3" max="56" value="14" required></label>
    <label>Smallest change · %<input type="number" name="smallest" min="0.01" max="50" step="any" value="5" required></label>
    <button class="go">Compare and save</button></form></details>`;
}
const saved = () => `${START.results.length ? `<details><summary>${many(START.results.length, 'saved result')}</summary><div class="shelf">${START.results.map(x => `<button data-result="${x.digest}">${esc(x.name.replace('/', ', '))}<small>${when(x.at)}</small></button>`).join('')}</div></details>` : ''}`;
// what a person wants to know, and the methods that answer it
const WAYS = {'Compare': 'compare adjust repeated_conditions resample generalized aipw standardize sequential', 'Links': 'describe count relate regress mixed weighted imputed reduce random_slopes', 'Over time': 'visits trend change_point interrupted growth paired_curve cohort_forecast place', 'Each person': 'respond response_spread bayesian_persons new_participant', 'Can I trust it': 'reliability paired_agreement hidden_cause negative_control missing_outcomes checked_exposure input_shares', 'Strength and heart': 'capacity load_velocity work_balance heart_variability trace', 'Sensors': 'decimate alignment drift_alignment device_drift sensor_fusion registered_curves functional trace_projection', 'Decisions': 'synthesis random_effects measurement_value information_value timetable multifidelity exposure_twin learned_twin'};
const ways = () => { const listed = new Set(Object.values(WAYS).join(' ').split(' ')), rest = Object.keys(TITLES).filter(k => METHODS[k] && !listed.has(k)); return [...Object.entries(WAYS).map(([t, k]) => [t, k.split(' ').filter(x => METHODS[x])]), ...rest.length ? [['More', rest]] : []]; };
let topic = 0;
/** The opening screen, laid out like the Studio's own: one question, topics, and the data itself on the stage. */
const opening = () => { const all = ways(), at = Math.min(topic, all.length - 1), quick = k => (METHODS[k].description || '').replaceAll('``', '').split('. ')[0].replace(/\.$/, '');
  return {home: true, landscape: true, say: `<div class="scope"><select data-open aria-label="Sheet">${pick(revisions(), digest)}</select></div><h1 class="big">What do you want to find out?</h1><div class="lens topics">${all.map(([t], i) => `<button data-topic="${i}" aria-pressed="${i === at}">${t}</button>`).join('')}</div><div class="ask">${all[at][1].map((k, i) => `<button data-way="${k}" title="${esc(quick(k))}" style="--i:${i}">${esc(TITLES[k])}</button>`).join('')}</div>${planDraft.steps.length ? '<div class="row"><button class="quiet" data-wf="map">Open your workflow</button></div>' : ''}${saved()}`,
    panel: methodSearch()+`<div class="cards">${V.quality.columns.filter(c => !identityField(c) && c.mean !== undefined).slice(0, 6).map(c => card({name: esc(c.name), note: `${c.rows ?? V.rows - c.missing} values`, value: show(+c.mean.toPrecision(4)), unit: esc(V.columns[c.name].unit || ''), plot: micro.bars({v: c.bins || [], h: 30, tint: () => MUTE, label: `Spread of ${c.name}`}), foot: `Mean. From ${show(c.low)} to ${show(c.high)}`})).join('')}</div>`}; };
/** The one number that answers the question, where a method has one. */
// The one number of a result: [table, row, column] where it is not the first estimate.
function lead(r) {
  const f = shapeOf(r);
  if (!f || f.kind !== 'intervals' || f.items.length !== 1) return null;
  return {v:f.items[0].v, words:f.items[0].name, unit:f.unit};
}
const hero = r => { const q = lead(r); return q ? `<div class="num">${show(+q.v.toPrecision(q.v >= 1000 ? 4 : r.method === 'compare' ? 2 : 3))}${q.unit ? `<small>${esc(q.unit)}</small>` : ''}</div>${r.method === 'compare' ? '' : `<p class="lead">${esc(q.words)}</p>`}` : ''; };
/** How the numbers of an answer in SQL are spread, column by column. */
const spread = q => q.columns.map((name, i) => { const v = q.head.map(r => r[i]).filter(x => x !== null); if (v.length < 2 || !v.every(x => typeof x === 'number')) return {name}; const low = Math.min(...v), high = Math.max(...v), bins = Array(16).fill(0); if (low === high) return {name}; for (const x of v) bins[Math.min(15, Math.floor((x - low) / (high - low) * 16))]++; return {name, low, high, bins, mean: 0}; });
/** What a request holds, one plain line each. */
const facts = o => Object.entries(o || {}).filter(([,v])=>v!==null && v!=='' && !(Array.isArray(v) && !v.length)).map(([k,v])=>`<div><dt>${esc(human(k))}</dt><dd>${esc(typeof v==='object'?Array.isArray(v) && v.every(x=>typeof x!=='object')?v.join(', '):many(Object.keys(v).length,'entry','entries'):/^[0-9a-f]{40,}$/.test(v)?String(v).slice(0,12):show(v))}</dd></div>`).join('');
function revisions() {
  return Object.entries(START.sheets).flatMap(([title,history])=>history.map(({digest:id},index)=>
    [id,title+(index?' · earlier revision':'')+' · '+id.slice(0,10)]));
}
function methodSearch() {
  return `<details><summary>Search all methods</summary><label>Method, question or required role<input type="search" data-method-search></label>
    <div class="shelf">${Object.keys(METHODS).map(id=>`<button data-way="${esc(id)}">${esc(TITLES[id]||human(id))}
      <small>${esc((METHODS[id].description||'').replaceAll(String.fromCharCode(96),''))}</small>
      <small>${esc((START.requirements?.[id]?.roles||[]).join(' · '))}</small></button>`).join('')}</div><p role="status"></p></details>`;
}
function studyLab(simulation) {
  const groups=simulation ? ['Planning under uncertainty','Sport performance'] : ['Intervention assumptions','Multimodal twins','Individual trajectories'];
  return {stage:true, landscape:true, say:`<h1 class="big">${simulation?'Simulation Lab':'Scenario Lab'}</h1>
    <p>${simulation?'Compare simulated options, evaluate information or schedule measurements under a budget. Check the assumptions behind each input.':'Compare a hypothetical exposure with a baseline. A modeled difference depends on assumptions and does not establish an intervention effect.'}</p>
    ${V?`<label>Study data<select data-open>${pick(revisions(),digest)}</select></label>`:''}
    <div class="row"><button class="quiet" data-go="models">Fit or inspect a model</button>
    ${DATA?`<button class="quiet" data-go="${simulation?'sim':'plan'}">Squad study</button>`:''}</div>
    <div class="shelf">${Object.entries(START.models).map(([title,revs])=>`<button data-mode="${simulation?'search':'project'}" data-model="${revs[0].digest}">${esc(title)}<small>Open model and check eligibility for projection · ${revs[0].digest.slice(0,12)}</small></button>`).join('')}</div>`,
    panel:twinWork()+studyTasks(groups)+`<details><summary>Saved comparisons and searches</summary><div class="shelf">${START.plans.map(x=>`<button data-plan="${x.digest}" data-kind="${x.kind}">${esc(x.name)}<small>${when(x.at)} · ${x.digest.slice(0,12)}</small></button>`).join('')||'<p>No saved scenarios.</p>'}</div></details>`};
}
const twinOptions={simulate:'Compare plans',sensitivity:'Sensitivity',sweep:'Taper grid',stress:'Missed sessions'};
let twinDraft={tool:'simulate'}, twinResult=null, twinPending=null;
function twinTable(head,rows) {
  return `<div style="overflow:auto" tabindex="0"><table><thead><tr>${head.map(k=>'<th scope="col">'+esc(k)+'</th>').join('')}</tr></thead>
    <tbody>${rows.map(row=>'<tr>'+row.map(v=>'<td>'+esc(v==null?'Unavailable':show(v))+'</td>').join('')+'</tr>').join('')}</tbody></table></div>`;
}
function twinReadout(tool,r) {
  const result=r.result, unit=esc(r.unit||''), summary=r.summary;
  let view='';
  if(tool==='simulate') {
    view=`<p>Day ${summary.day} · ${summary.draws} draws. Expected level and difference from ${esc(summary.reference)} (${unit}). Ranges are central model draw intervals.</p>`+
      twinTable(['Plan','Mean','Low 95%','High 95%','Difference','Low 95%','High 95%','MCSE'],
        summary.rows.map(x=>[x.scenario,x.mean,x.expected_low95,x.expected_high95,x.delta_mean,x.delta_low95,x.delta_high95,x.mcse_delta]))+
      '<p>One simulated test includes measurement scatter.</p>'+twinTable(['Plan','Median','Low 95%','High 95%'],
        summary.rows.map(x=>[x.scenario,x.test_median,x.test_low95,x.test_high95]));
  } else if(tool==='sensitivity') {
    view=`<p>Sobol indices under independent design ranges. First-order and total contributions need not add to one. 95% ranges describe simulation error across ${result.replicates} replicates.</p>`+
      twinTable(['Input','First','Low','High','Total','Low','High'],result.inputs.map(x=>[x.name,x.first,x.first_low,x.first_high,x.total,x.total_low,x.total_high]))+
      `<p>SD (${unit}) · model ${show(result.sd.model)} · drift ${show(result.sd.drift)} · one test ${show(result.sd.single_test)}</p>`;
  } else if(tool==='sweep') {
    view=`<p>Mean difference from repeating the usual week (${unit}). Columns show taper days, rows show the fraction cut. * Outside recorded loads.</p>`+
      twinTable(['Cut',...result.x],result.y.map((v,i)=>[v,...result.delta[i].map((x,j)=>
        (x===null?'Withheld':show(x))+(result.outside[i][j]?' *':''))]));
  } else if(tool==='stress') {
    view=`<p>Worst modeled loss in posterior mean (${unit}) · ${show(result.loss)}. From missed sessions ${show(result.loss_from_missed)}, from dose deviation ${show(result.loss_from_deviation)}.</p>
      <p>Missed day indices · ${result.missed_days.join(', ')||'none'}. The first day is index 0.</p>`+
      twinTable(['Day index','Modeled contribution'],result.session_effects.map(x=>[x.day,x.effect]));
  }
  return `<h2>${esc(twinOptions[tool])}</h2><p>${esc(r.status)} · ${esc(r.origin)} · twin ${esc(r.twin.slice(0,12))}</p>
    ${r.limits.map(l=>'<p>'+esc(l.message)+'</p>').join('')}${view}
    <p>Conditional simulations only. No causal effect or training prescription follows.</p>
    <details><summary>Engine inputs and full output</summary><pre style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(JSON.stringify(r,null,2))}</pre></details>`;
}
function twinWork() {
  if(!START.twins?.length) return '';
  const t=twinDraft.tool, option=x=>[x.digest,String(x.name)+' · v'+x.version+' · '+x.digest.slice(0,8)];
  const number=(k,label,v,min,max,step='1')=>`<label>${label}<input type="number" required name="${k}" value="${esc(twinDraft[k]??v)}" min="${min}" max="${max}" step="${step}"></label>`;
  return `<details${twinResult||twinDraft.twin?' open':''}><summary>Individual twin simulations</summary>
    <form id="twin-work">
      <label>Twin and measure<select name="twin">${pick(START.twins.map(option),twinDraft.twin)}</select></label>
      <label>Use a supported squad fit<select name="pool">${pick(START.pools.map(option),twinDraft.pool,'Individual fit')}</select></label>
      <label>Question<select name="tool" data-twin-tool>${pick(Object.entries(twinOptions),t)}</select></label>
      ${number('weeks','Horizon in weeks',4,1,12)}
      ${t==='sensitivity'?'<p>Independent lower and upper limits</p>'+number('vlow','Volume multiplier · low',.95,0,5,'any')+number('vhigh','Volume multiplier · high',1.05,0,5,'any')+number('alow','Adherence · low',.95,0,1,'any')+number('ahigh','Adherence · high',1,0,1,'any'):
        number('volume','Volume relative to usual',1,.01,5,'any')+(t==='sweep'?
        `<label>Taper days<input required name="lengths" value="${esc(twinDraft.lengths||'0,3,7,14')}"></label><label>Fractions cut<input required name="cuts" value="${esc(twinDraft.cuts||'0.2,0.4,0.6')}"></label>`:
        number('taper_days','Days of final taper',3,0,42)+number('taper_cut','Fraction cut',.2,0,1,'any')+
        (t==='stress'?number('missed','Maximum missed sessions',1,0,20)+number('deviation','Dose deviation fraction',.1,0,1,'any'):
        number('adherence','Alternative adherence',1,0,1,'any')+number('dose_cv','Alternative dose CV',0,0,1,'any')))}
      ${t==='stress'?'':number('seed','Draw seed',1,0,2147483647)}
      <label><input type="checkbox" name="explore">Allow exploratory results outside support for this preview</label>
      <button class="go"${busy?' disabled':''}>Preview</button>
    </form>
    ${twinResult?twinReadout(t,twinResult)+(twinResult.digest?exits(twinResult.digest,[['.zip','Complete record']]):'<button class="quiet" data-save-twin>Save reviewed simulation</button>'):''}
  </details>`;
}
function twinInputs(d) {
  const design={tool:d.tool,twin:d.twin,pool:d.pool||null,accept_exploratory:!!d.explore};
  for(const k of ['weeks','volume','taper_days','taper_cut','adherence','dose_cv','missed','deviation','seed'])
    if(k in d) design[k]=Number(d[k]);
  if(d.tool==='sensitivity') design.ranges={volume:[+d.vlow,+d.vhigh],adherence:[+d.alow,+d.ahigh]};
  if(d.tool==='sweep') for(const k of ['lengths','cuts']) {
    const values=d[k].split(',').map(x=>x.trim());
    if(values.some(x=>!x || !Number.isFinite(Number(x)))) throw Error('Supply comma-separated numbers.');
    design[k]=values.map(Number);
  }
  return design;
}
const freshDesign=()=>({seed:crypto.getRandomValues(new Uint32Array(1))[0] >>> 1});
let designDraft=freshDesign(), designCheck=null;
function registrationPanel() {
  const result=designCheck, q=result?.request;
  if(result) return `<div class="rule"><h2>Review before registration</h2>
    <p>${esc(q.question)}</p><p>${esc(q.design)} · ${many(q.persons.length,'participant')} · ${esc(q.conditions.join(' vs '))}</p>
    <p>${esc(q.outcome)} · ${esc(q.unit||'unit unspecified')}</p>
    <p>${esc(result.reading)}</p>
    <p>Planning power ${show(result.power)}% · approximate 95% half-width ${show(result.half_width)} ${esc(q.unit||'')}</p>
    <p>${esc(result.analysis)}</p>
    <ul>${result.cautions.map(c=>`<li>${esc(c)}</li>`).join('')}</ul>
    <details><summary>Participants, schedule and assumptions</summary><pre style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(JSON.stringify(q,null,2))}</pre></details>
    <details><summary>Power by true difference</summary><table><thead><tr>${result.curve.head.map(v=>'<th>'+esc(v)+'</th>').join('')}</tr></thead>
    <tbody>${result.curve.rows.map(row=>'<tr>'+row.map(v=>'<td>'+show(v)+'</td>').join('')+'</tr>').join('')}</tbody></table></details>
    <p class="fine">No registration saved. The allocation is concealed until registration. Saving is permanent.</p>
    <button class="quiet" data-edit-design>Revise design</button>
    <button class="go" data-freeze-design${busy?' disabled':''}>Draw and register</button></div>`;
  return `<form id="register"><h2>Plan an experiment</h2>
    ${V?`<button class="quiet" type="button" data-cohort>Use participants from ${esc(name)}</button><p class="fine">Replaces the participant list and clears any previous block assignments. Check the order before review.</p>`:''}
    ${group(START.register,START.register,designDraft)}
    <button class="go"${busy?' disabled':''}>Check power and precision</button></form>`;
}
async function openConduct(id) {
  const result=await post({do:'result',kind:'analyse_experiment',digest:id});
  const registration=await post({do:'result',kind:'register_experiment',digest:result.experiment});
  if (result.sheet!==digest) await open(result.sheet,true);
  trial=registration;
  found=result;
  making=null;
  at='trials';
}
function conductIssues(found,trial,digest) {
  if (!found || found.sheet!==digest || found.experiment!==trial.digest) return '';
  const check=found.conduct_detail;
  if (!check || check.schema!=='conduct-detail/1' || check.experiment!==trial.digest ||
      check.sheet!==digest || !Array.isArray(check.sessions))
    return '<p class="fine">Session details unavailable. Inspect the frozen conduct counts.</p>';
  const given=names=>names.map(n=>n===null?'Unrecorded':esc(n)).join(' · ');
  return `<details data-conduct-detail><summary>Flagged sessions · ${check.flagged}</summary>
    <p>${check.extra} rows outside the schedule. Masking and protocol judgments remain in the saved analysis.</p>
    ${check.flagged>check.sessions.length?'<p>First 200 flagged sessions in participant and session order.</p>':''}
    ${check.sessions.map(s=>`<div class="rule"><b>${esc(s.person)} · session ${s.session}</b>
      <p>${esc(s.date||'Date missing')} · ${esc(s.reasons.join(' · '))}</p>
      <p>Planned · ${given(s.planned)}<br>Received · ${given(s.received)}</p></div>`).join('')}</details>`;
}
function conductPanel(q) {
  const fields=Object.entries(V.columns), subject=fields.find(([,c])=>c.role==='subject');
  const outcome=V.columns[q.outcome], trialField=fields.find(([,c])=>c.type==='integer' && c.role==='trial');
  const defaults=found?.sheet===digest ? {...found.request,masking_confirmed:false} :
    {outcome:outcome?q.outcome:undefined,session:q.design!=='groups'?trialField?.[0]:undefined};
  return conductIssues(found,trial,digest)+`<form id="judge"><h2>Actual conduct</h2><p class="fine">${esc(trial.analysis)}</p>
    <p>Registration ${trial.digest.slice(0,12)} · ${esc(q.outcome)} ${esc(q.unit||'')}</p>
    ${found?.sheet===digest?'<p>Saved conduct mapping restored. Confirm masking again for a new analysis.</p>':''}
    <label>Recorded observations<select data-open>${pick(Object.entries(START.sheets).flatMap(([n,versions])=>versions.map(v=>[v.digest,n+' · '+v.digest.slice(0,12)])),digest)}</select></label>
    ${subject?`<p>Participant identity · ${esc(subject[0])}</p>`:'<p role="alert">Assign the subject role in Data Studio.</p>'}
    ${!outcome?'<p>The registered outcome name is absent. A substitute will be recorded as a departure.</p>':''}
    <p class="fine">Use the conditions actually received. Leave them blank if unknown. Do not copy planned assignments into observations.</p>
    ${group(START.judge,START.judge,defaults,['experiment','sheet'])}
    <button class="go"${busy||!subject?' disabled':''}>Analyse as registered</button></form>`;
}
const SCREENS = {
  localPlan:()=>studyLab(false), localSim:()=>studyLab(true),
  records() {
    if(archiveSelection?.library) return libraryView(archiveSelection.library);
    if(archiveSelection) return reportView(archiveSelection);
    const e=record?.entry, p=record?.programme, effect=p?.effect, d=record?.details;
    const previous = entries.filter(a=>e && d.tables && a.kind===e.kind && a.name===e.name && a.digest!==e.digest);
    const compared = comparison?.details;
    const versions = previous.length ? `<details${compared?' open':''}><summary>Compare revisions</summary>
      ${previous.map(a=>`<button class="quiet" data-compare-record="${a.digest}">v${a.version} · ${when(a.created_at)}</button>`).join('')}
      ${compared ? `<h2>v${comparison.entry.version} · ${comparison.entry.digest.slice(0,12)}</h2><p>${esc(compared.reading || '')}</p>
        <dl class="facts">${facts(compared.request?.run || compared.request)}</dl>
        ${[...new Set([...(compared.restrictions || []), ...(compared.cautions || [])])].map(c=>`<p>${esc(c)}</p>`).join('')}
        <p>Open Numbers to inspect each version separately. Check the units, sample and assumptions before comparing.</p>` : ''}</details>` : '';
    const versionsShown = comparison ? [record,comparison] : record ? [record] : [];
    const tables = versionsShown.flatMap(({entry,details}) => (details.tables || []).map(t=>({...t,title:'v'+entry.version+' · '+t.title})));
    const kinds = [...new Set(entries.map(a=>a.kind))], shelf = k => { const all = entries.filter(a=>a.kind===k); return `<details${k===(e?.kind || kinds[0])?' open data-expanded':''}><summary>${esc(KIND(k))}<small class="hint"> ${all.length}</small></summary><div class="plans">${all.map(a=>`<button data-record="${a.digest}" aria-pressed="${a.digest===e?.digest}" title="${esc(a.name)}"><span>${esc(readable(a.name))}<small>v${a.version}, ${when(a.created_at)}</small></span></button>`).join('')}</div></details>`; };
    const say = e ? `<div class="scope">${esc(KIND(e.kind))}</div><h1 class="h1b">${esc(readable(e.name))}</h1><p>v${e.version} · ${when(e.created_at)} · ${e.digest.slice(0,12)}</p>
      ${effect?`<h2>${p.compared?'Adjusted difference in change':'Mean change'}</h2><div class="num">${effect.mean>0?'+':''}${show(+effect.mean.toPrecision(3))}<small>%</small></div><p>95% interval ${show(effect.low95)} to ${show(effect.high95)}%</p><p>${d.limits.map(l=>esc(l.message)).join(' ')}</p><p>${p.left_out.length} excluded</p>`:''}
      <div class="row">${['analyse','sheet','fit_model','register_experiment','analyse_experiment','write_brief','project_model','search_plans'].includes(e.kind) ? `<button class="go" data-open-record="${e.digest}">Reopen</button>` : ''}${e.kind==='workflow'?'<button class="quiet" data-wf="fork">Fork workflow</button>':''}
      <button class="quiet" data-recompute="${e.digest}">Replay</button><button class="quiet" data-export=".zip" data-digest="${e.digest}">Export ZIP</button></div>
      ${checked ? replayReceipt(checked) : ''}
      ${d.reading?`<p>${esc(d.reading)}</p>`:''}${[...new Set([...(d.restrictions || []), ...(d.cautions || [])])].map(c=>`<p>${esc(c)}</p>`).join('')}
      ${['simulation','stress','sensitivity','sweep'].includes(e.kind)&&!d.withdrawn?.length?`<button class="quiet" data-saved-twin="${e.digest}">Inspect simulation</button>`:''}
      ${savedTwin?.digest===e.digest?twinReadout(e.kind==='simulation'?'simulate':e.kind,savedTwin):''}
      ${sheetRevision(d,compared)}${evidenceSources(d)}${versions}<h2>What went in</h2><dl class="facts">${facts({...d.status && {status:d.status}, ...d.origin && {origin:d.origin}, ...d.request?.run || d.request})}</dl>
      <details><summary>Evidence</summary><pre style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(JSON.stringify(d,null,2))}</pre></details>
      <div class="row"><button class="quiet" data-at="records">All of History</button></div>`
      : `<h1 class="h1b">Evidence</h1><div class="num">${show(entries.length)}</div><p>saved versions. Nothing is overwritten: a change makes a new version, and any of them can be calculated again.</p>${programmeForm()}`;
    return {say, stage:true, render:timeline, table:tables.length ? {tables,checks:versionsShown.flatMap(({entry,details})=>(details.checks || []).map(c=>({...c,name:'v'+entry.version+' · '+c.name})))} : null, panel:integrityControls(verification)+reportShelf()+`<div id="evidence-index"><label>Find saved evidence<input type="search" data-evidence-search value="${esc(evidenceQuery)}"></label><p role="status"></p>${kinds.map(shelf).join('')}</div>`,
      cards:p?.athletes.map(a=>Kit.card({name:esc(a.athlete),foot:show(a.before)+' → '+show(a.after)+' · '+show(a.change)+'%'})).join('')};
  },
  pulse: pulse.screen,
  ask() {
    const n = columns().filter(numeric), g = columns().filter(x => ['group', 'condition'].includes(x[1].role)), title = a => a.completed ? 'Calibration saved' : a.understood ? 'This is what would run' : a.declined ? 'The lab does not answer this' : 'Not understood';
    const tries = [n[0] && g[0] && `Compare ${n[0][0]} between ${g[0][0]}`, n[0] && `Describe ${n[0][0]}`, n[1] && `Relate ${n[0][0]} and ${n[1][0]}`, Object.keys(START.models).length && 'What would happen if they did 20% more for 6 weeks?', 'Synthetic twin study'].filter(Boolean);
    return {home: !asked, landscape: !!asked, say: `<h1 class="${asked ? 'h1b' : 'big'}">What do you want to know?</h1><form id="wonder"><textarea name="q" rows="2" maxlength="500" required aria-label="Your question" placeholder="${esc(tries[0])}">${esc(asked?.q || '')}</textarea><button class="go"${busy ? ' disabled' : ''}>Turn it into a request</button></form>
      ${asked ? `<div class="answer"><h2>${title(asked)}</h2><p>${esc(asked.say)}</p>${asked.missing.length ? `<p><b>Still to choose:</b> ${esc(asked.missing.join(', '))}.</p>` : ''}${asked.model_choices?.length ? `<label><span>Choose a model</span><select data-ask-model><option value="">Select a model</option>${pick(asked.model_choices.map(m => [m.digest, m.name]))}</select></label>` : workflow(asked)}${asked.review ? `<dl class="facts">${facts(asked.review.inputs.run || asked.review.inputs)}</dl><details><summary>Review ${esc(asked.review.tool)}</summary><pre style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(JSON.stringify(asked.review.inputs, null, 2))}</pre></details><button class="go" data-execute>Run and save evidence</button>` : ''}</div>` : ''}
      <div class="ask">${tries.filter(q => q !== asked?.q).slice(0, asked ? 3 : 5).map((q, i) => `<button style="--i:${i}" data-try="${esc(q)}">${esc(q)}</button>`).join('')}</div><p class="fine">Your words only fill in a form. Nothing runs before you have seen it, and nothing leaves this computer.</p>`, panel: ''}; },
  sheet() { if (file) return admission(); if (!V) return {say: `<h1 class="big">Bring in a table</h1><p>Any subjects, any measurements, at any times. You see what was understood before anything is stored, and the file itself is kept unchanged.</p>${bring()}`, panel: ''};
    if (recordingView) return signalScreen(recordingView);
    const q = V.quality.columns.find(c => c.name === col), revs = START.sheets[name] || [], made = V.made;
    return {split: true, stage: true, render: () => column(q), say: `<div class="scope"><select data-open aria-label="Sheet">${pick(revisions(), digest)}${!revisions().some(([id])=>id===digest) ? `<option selected value="${digest}">${esc(name)}, earlier revision</option>` : ''}</select></div>${!identityField(q) && q.mean !== undefined ? `<div class="num">${show(+q.mean.toPrecision(3))}<small>${esc(q.unit || '')}</small></div><p class="lead">mean of ${esc(col)}</p>` : `<div class="num">${show(q.distinct)}</div><p class="lead">different values of ${esc(col)}</p>`}<h1 class="h1b">${many(V.rows, 'row')}, ${many(columns().length, 'column')}</h1><p>${V.origin === 'SYNTHETIC' ? 'Synthetic data.' : V.origin === 'EMPIRICAL' ? 'Measured data.' : 'Where the data comes from is not stated.'} ${made.how === 'file' ? `From ${esc(made.file)}.` : made.how === 'sql' ? 'From an SQL question.' : `From an earlier revision, ${many(made.steps.length, 'step')}.`}</p>
      ${waveformChoice()}
      ${V.set_aside.length ? `<details><summary>${many(V.set_aside.length, 'cell')} could not be read and are missing now</summary><ul>${V.set_aside.slice(0, 30).map(x => `<li>Row ${x.row}, ${esc(x.column)}: “${esc(x.value)}” is ${esc(x.reason)}</li>`).join('')}</ul></details>` : ''}
      ${V.quality.issues.length ? `<details open><summary>${many(V.quality.issues.length, 'thing')} to look at</summary><ul>${V.quality.issues.map(i => `<li>${esc(i.message)}</li>`).join('')}</ul></details>` : '<p>No quality problem was found.</p>'}
      ${made.how === 'steps' ? `<details><summary>What was done</summary><ul>${made.report.map(x => `<li>${STEP[x.do]}: ${x.rows_before.toLocaleString('en-GB')} to ${x.rows_after.toLocaleString('en-GB')} rows${x.note ? `. ${esc(x.note)}` : ''}</li>`).join('')}</ul></details>` : ''}
      <details><summary>${many(revs.length, 'revision')}</summary><div class="shelf">${revs.map((r, i) => `<button data-${r.digest === digest ? 'none' : 'rev'}="${r.digest}">${r.digest.slice(0, 8)}${r.digest === digest ? ', shown' : ''}<small>${when(r.at)}</small></button>`).join('')}</div>${revs[0]?.digest !== digest ? '<button class="quiet" data-restore>Make this one current</button>' : ''}</details>${bring()}`,
    panel: `<div class="row"><button class="quiet" data-at="stats">Analyse</button><button class="quiet" data-fit-sheet>Model</button><button class="quiet" data-at="trials">Experiment</button></div><h2>${esc(col)}</h2>${variableSummary(q,V)}<div class="rule"><h2>Change the sheet</h2><form id="step"><label><span>Step</span><select data-step>${pick(Object.entries(STEP), step)}</select></label>${group(STEPS[step], START.steps, step === 'describe' ? {column: col, ...Object.fromEntries(['type', 'role', 'unit', 'label'].map(k => [k, V.columns[col][k] ?? undefined]))} : {})}<button class="go"${busy ? ' disabled' : ''}>Make a new revision</button><p class="fine">The earlier revision stays. You can always go back.</p></form></div>${exits(digest, [['.csv', 'CSV'], ['.xlsx', 'Excel'], ['.parquet', 'Parquet']])}`}; },
  stats() { if (!V && !answer && !mapping) return {say: `<h1 class="big">No sheet yet</h1><p>Statistics work on a sheet.</p><button class="go" data-at="sheet">Bring in a table</button>`, panel: ''};
    if (mapping && !planDraft.steps.length) return {
      say:'<h1 class="big">Research Canvas</h1><p>Calculate an analysis, then choose Add this analysis to make it the first step. You can link its results to later steps and review the workflow before freezing it.</p>',
      panel:'<button class="go" data-at="stats">Open Statistics</button><button class="quiet" data-at="records">Open saved workflows</button>'+workflowControls()};
    if (mapping && planDraft.steps.length) return {say: `<h1 class="big">Your workflow</h1><p>Each step keeps its own numbers, and a later step can read them. Nothing is saved until you freeze it.</p>${planPreview ? `<p>${esc(planPreview.reading)}</p>` : ''}`, sheet: graph(), panel: workflowControls()};
    if (!answer && !chose && !port && editing === null) return opening();
    const r = answer, people = V && Object.entries(V.columns).find(c => c[1].role === 'subject'), missing = {growth: 'r', mixed: 'r', trend: 'julia', respond: 'julia'}[method], off = missing && !START.engines.find(e => e.engine === missing)?.available;
    return {stage: true, split: !!r && (!r.panels || ['reduce','reliability','load_velocity'].includes(r.method)), table: r, picture: r, cards: scientificPanels(r) || (r?.method === 'describe' ? described(r) : ADVANCED[r?.method] && !OWN.has(r.method) ? null : observed(r)), key: r?.description ? {t:'Each measurement', n:r.description.by?'Dots show group means over rows.':'Bars show the frequency of observed values.'} : r?.method === 'trace' ? {t: 'Processed windows', n: 'First 12 windows in acquisition order. Numbers contains every window.'} : r?.method === 'visits' ? {t: 'Observed change', n: 'Each dot represents the change for one person. Open Numbers for all visits and linked measurements.'} : null, landscape: !r, say: `${r ? `<div class="scope">${esc(r.sheet_name || name)}, ${esc(TITLES[r.method])}</div>${hero(r)}${headline(r.reading)}${r.left_out ? `<p>${many(r.left_out, 'row')} left out. See the method notes for exclusions.</p>` : ''}${r.drawing && r.drawing.all > r.drawing.rows.length ? `<p>The picture shows ${r.drawing.rows.length.toLocaleString('en-GB')} of ${r.drawing.all.toLocaleString('en-GB')} rows. The numbers use all of them.</p>` : ''}${adjustmentView(r)}<ul>${r.cautions.map(c => `<li>${esc(c)}</li>`).join('')}</ul>` : `<div class="scope">${esc(name)}</div><h1 class="big">${esc(TITLES[method])}</h1><p>${people ? `Each ${esc(people[0])} counts once, however many rows they have.` : 'Set which column holds the subject first, in Sheet. Most methods need to know which rows belong together.'}</p>`}
      ${saved()}<div class="row"><button class="quiet" data-way="">All questions</button></div>`,
    panel: methodContext(method,r) + (V ? `<form id="method">${port?`<label>Method for this table<select data-port-method>${pick(Object.entries(TITLES),method)}</select></label>`:`<h2>${esc(TITLES[method])}</h2>`}<p class="fine">${esc((METHODS[method].description || '').replaceAll('``', ''))}</p>${group(METHODS[method], START.methods, given)}${off ? `<p class="fine"><b>${missing === 'r' ? 'R' : 'Julia'} is not installed here, so this method cannot run.</b></p>` : ''}<button class="go"${busy || off ? ' disabled' : ''}>${busy ? 'Working…' : port ? (port.replace===undefined?'Add as a step':'Apply table edit') : 'Calculate'}</button></form>` : '') + (r ? `<div class="rule">${r.digest ? `<p class="fine">Saved as ${r.digest.slice(0, 12)}.</p>` : '<button class="quiet" data-keep>Save this result</button>'}</div>${r.digest ? exits(r.digest, [['.zip', 'Complete record']]) : ''}` : '') + workflowControls()}; },
  models() { const all = Object.entries(START.models), julia = START.engines.find(e => e.engine === 'julia')?.available, less = t => `<p class="fine">${esc(t)}</p>`, p = planned?.model === model?.digest ? planned : null, b = model?.body;
    const list = all.length ? `<div class="scope"><select data-model aria-label="Model">${all.map(([n, r]) => `<option value="${r[0].digest}"${model && n === b.name ? ' selected' : ''}>${esc(n)}</option>`).join('')}</select></div>` : '';
    if (making || !model) return {stage: true, landscape: true, say: V ? `<div class="scope">Tests in <select data-open aria-label="Sheet with the tests">${pick(revisions(), digest)}</select></div><h1 class="big">What would happen if?</h1><p>Describe who was tested, and what they were exposed to: training, matches, heat, sleep. The model learns how much each person responds and how fast it fades. Then it has to forecast later tests it has not seen.</p>${all.length ? `<button class="quiet" data-model="${all[0][1][0].digest}">Back to the models</button>` : ''}` : '<h1 class="big">No sheet yet</h1><p>A model needs repeated tests of at least five persons.</p><button class="go" data-at="sheet">Bring in a table</button>',
      panel: twinWork()+(V ? studyTasks()+`<form id="fit"><h2>New model of ${esc(name)}</h2>${group(START.fit, START.fit, making || {name: name}, ['sheet', 'seed'])}${julia ? '' : less('Julia is not installed here, so models cannot run.')}<button class="go"${busy || !julia ? ' disabled' : ''}>Fit and judge it</button>${less('This takes about half a minute.')}</form>` : '')};
    const revs = START.models[b.name] || [], i = revs.findIndex(r => r.digest === model.digest), old = revs[i + 1], r = told || p || b, why = model.now.why;
    return {stage: true, split: !p || !!told, render: told || p ? null : () => effects(b), table: r, picture: told ? null : p, cards: told ? changes(told) : p ? null : estimates(b), key: told ? {t: 'Older and newer', n: 'Dots: the two estimates. Lines hold 95%.', i: [[MUTE, 'older'], [INK[1], 'newer']]} : p ? null : {t: 'What the model found', n: 'Ranges show central 95% model draw intervals.'},
      say: `${list}${!told && !p && mainEffect(b) ? `<div class="num">${mainEffect(b)[1] > 0 ? '+' : ''}${brief(mainEffect(b)[1])}<small>${esc(b.unit || '')}</small></div><p class="lead">for 10% more ${esc(b.exposures[0])}, kept up</p>` : ''}${headline(r.reading)}${!told && !p && why.length ? `<p><b>Not current.</b> ${why.map(w => esc(w.text)).join(' ')}</p>${why.some(w => w.reason !== 'revision') ? `<button class="quiet" data-refit${busy ? ' disabled' : ''}>Fit again with what is new</button>` : ''}` : ''}${p && !told ? `<div class="cards">${differences(p)}</div>` : ''}<ul>${r.cautions.map(c => `<li>${esc(c)}</li>`).join('')}</ul>
        <div class="row">${told || p ? '<button class="quiet" data-findings>What the model found</button>' : ''}${old && !told ? `<button class="quiet" data-changed="${old.digest}">What changed since the one before</button>` : ''}<button class="quiet" data-new>New model</button></div>
        ${revs.length > 1 ? `<details><summary>${many(revs.length, 'revision')}</summary><div class="shelf">${revs.map(x => `<button data-model="${x.digest}">${x.digest.slice(0, 8)}${x.digest === model.digest ? ', shown' : ''}<small>${when(x.at)}</small></button>`).join('')}</div></details>` : ''}${START.plans.length ? `<details><summary>${many(START.plans.length, 'saved plan')}</summary><div class="shelf">${START.plans.map(x => `<button data-plan="${x.digest}" data-kind="${x.kind}">${esc(x.name)}<small>${when(x.at)}</small></button>`).join('')}</div></details>` : ''}`,
      panel: twinWork()+modelEvidence(b,model.digest) + scenarioContext(p) + sweepPanel(b) + (b.exposures.length && b.usable !== false ? `<form id="${hunt ? 'hunt' : 'plan'}"><div class="row"><button type="button" class="quiet" data-hunt="" aria-pressed="${!hunt}">Compare plans</button><button type="button" class="quiet" data-hunt="1" aria-pressed="${hunt}">Find a plan</button></div>${less(`In percent of what each person usually does. Recorded: ${Object.entries(b.support).map(([k, s]) => `${esc(b.exposures[k])} ${s[0].toFixed(0)} to ${s[1].toFixed(0)}%`).join(', ')}.`)}${hunt ? group(START.search, START.search, p?.plan ? p.request : draft || {}, ['model', 'seed']) : group(START.project, START.project, p && !p.plan ? p.request : draft ? draft : {days: 28, plans: [{name: 'As usual', phases: [{days: 28, percent: 100}]}, {name: 'A fifth more', phases: [{days: 28, percent: 120}]}]}, ['model', 'seed'])}<button class="go"${busy ? ' disabled' : ''}>${hunt ? 'Find' : 'Compare'}</button></form>` : less(b.exposures.length?'Plans unavailable for this model.':'This model has no exposure, so there is nothing to plan with.')) + studyTasks() + `<div class="rule">${p ? p.digest ? less(`Saved as ${p.digest.slice(0, 12)}.`) : '<button class="quiet" data-keepplan>Save this plan</button>' : ''}</div>${exits(p?.digest || model.digest, [['.zip', 'Complete record']])}`}; },
  trials() { const list = START.experiments, shelf = (t, items, key) => items.length ? `<details><summary>${t}</summary><div class="shelf">${items.map(x => `<button data-${key}="${x.digest}">${esc(x.name)}<small>${when(x.at)}</small></button>`).join('')}</div></details>` : '', shelves = shelf(many(list.length, 'registered experiment'), list, 'trial') + shelf(many(START.outcomes.length, 'result'), START.outcomes, 'found');
    if (!trial) return {say: `<h1 class="big">Does it work?</h1><p>Write it down first: who, what, how often, and which difference matters. Chance then decides who gets what and when. Use a fresh random seed, under more choices, for an independent allocation. Keep assignments concealed. An effect requires adherence and valid design assumptions.</p>${shelves}`, panel: registrationPanel()};
    const q = trial.request, r = found || trial, u = esc(q.unit || ''), c = trial.tables[1].rows;
    const cards = found ? conductCards(found,q,u)
      : card({name: 'Chance of seeing it', note: `if it is ${show(q.smallest)} ${u}`, value: trial.power.toFixed(0), unit: '%', plot: micro.line({v: c.map(x => x[1]), low: undefined, zero: 80, label: 'Chance against the true difference'}), foot: `From a difference of ${show(c[0][0])} to ${show(c.at(-1)[0])} ${u}. The line is 80%`}) + card({name: 'Range of the answer', value: `±${brief(trial.half_width)}`, unit: u, foot: 'Expected half-width of the 95% range'}) + card({name: 'Sessions', value: String(trial.tables[0].rows.length), foot: `${many(q.persons.length, 'person')}, ${esc(q.conditions.join(' and '))}`});
    return {stage: true, split: true, render: () => found ? outcome(found,q.unit) : power(trial), table: r, cards, key: {t: found ? 'What was found' : 'What this design can show', n: found ? (found.kept ? 'Conduct checks passed.' : 'Departures from the plan. Exploratory only.') : 'Worked out from the scatter you gave. Who gets what is under Numbers.'}, say: `<div class="scope">${esc(q.name)}, registered ${when(list.find(x => x.digest === trial.digest)?.at || Date.now())}</div>${found ? `<div class="num">${found.tables[0].rows[0][1] > 0 ? '+' : ''}${brief(found.tables[0].rows[0][1])}<small>${u}</small></div>` : `<div class="num">${trial.power.toFixed(0)}<small>%</small></div><p class="lead">chance of seeing a difference of ${show(q.smallest)} ${u}</p>`}${headline(r.reading)}<p>${esc(q.question)}</p>${q.measurement_dates?.length ? `<p>Scheduled days · ${esc(q.measurement_dates.join(', '))}</p>` : ''}${found?.earlier_looks ? `<p><b>Analysed ${many(found.earlier_looks, 'time')} before on other data.</b> Looking several times makes false alarms more likely.</p>` : ''}<ul>${r.cautions.map(x => `<li>${esc(x)}</li>`).join('')}</ul><div class="row"><button class="quiet" data-untrial>New experiment</button><button class="quiet" data-fork-design>Use design for a new registration</button>${found ? `<button class="quiet" data-trial="${trial.digest}">Back to the registration</button>` : ''}</div>${shelves}`,
      panel: (V ? conductPanel(q) : '<p class="fine">Bring in the results as a sheet to analyse them.</p>') + exits(r.digest, [['.zip', 'Complete record']])}; },
  briefs() { const all = [...START.outcomes.map(x => ['Experiment', x]), ...START.results.map(x => ['Records', x]), ...Object.entries(START.models).map(([n, r]) => ['Model', {...r[0], name: n}]), ...START.plans.map(x => ['Expected', x])], shelf = START.briefs.length ? `<details><summary>${many(START.briefs.length, 'brief')}</summary><div class="shelf">${START.briefs.map(x => `<button data-paper="${x.digest}">${esc(x.name)}<small>${when(x.at)}</small></button>`).join('')}</div></details>` : '';
    if (!paper) return {say: `<h1 class="big">Say what you found</h1><p>Choose the results that bear on one question and write your conclusion. Each result keeps its own words and cautions beside yours.</p>${shelf}`, panel: all.length ? `<form id="brief"><h2>Write a brief</h2>${group(START.write, START.write, {}, ['results'])}<fieldset><legend>Results it rests on</legend><div class="shelf">${all.map(([k, x]) => `<label class="tick"><input type="checkbox" name="rests" value="${x.digest}"> <span>${k}: ${esc(x.name.replace('/', ', '))}<small> ${when(x.at)}</small></span></label>`).join('')}</div></fieldset><button class="go"${busy ? ' disabled' : ''}>Write the brief</button><p class="fine">It cannot be changed afterwards. A new version is a new brief.</p></form>` : '<p class="fine">Save a result first.</p>'};
    const p = paper; return {stage: true, split: true, render: resting, table: p, key: {t: 'What it rests on', n: 'The words of each stored result, not edited.'}, cards: p.tables[0].rows.map(x => card({name: esc(x[0]), note: esc(x[2]), foot: `<b>${esc(x[1])}</b>`})).join(''), say: `<div class="scope">${esc(p.title)}</div><p>${esc(p.question)}</p>${headline(p.reading)}<p class="fine">Conclusion written by a person.</p>${p.alternatives ? `<p><b>Other explanations.</b> ${esc(p.alternatives)}</p>` : ''}${p.next_step ? `<p><b>Next step.</b> ${esc(p.next_step)}</p>` : ''}<ul>${[...p.changed.map(n => `The sheet ${n} had changed after these results were computed.`), ...p.cautions].map(x => `<li>${esc(x)}</li>`).join('')}</ul><div class="row"><button class="quiet" data-unpaper>New brief</button></div>${shelf}`, panel: exits(p.digest, [['.zip', 'Complete record']])}; },
  sql() { const names = Object.entries(START.sheets); if (!names.length) return SCREENS.stats(); const slug = n => n.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^[^a-z]+|_+$/g, '').slice(0, 30) || 't';
    return {stage: true, split: !!sql, render: sql ? () => landscape(true, false, spread(sql), 'What came back') : () => landscape(true), say: `<h1 class="h1b">Ask in SQL</h1><p>Questions only read. A sheet is changed with steps, which are recorded.</p><form id="sql"><textarea name="q" rows="7" aria-label="SQL" spellcheck="false">${esc(SCREENS.text ?? `SELECT *\nFROM ${slug(name || names[0][0])}\nLIMIT 100`)}</textarea><div class="row"><button class="go"${busy ? ' disabled' : ''}>Ask</button></div></form>${sql ? `<div class="num">${show(sql.head.length)}</div><p class="lead">${sql.more ? 'rows, the first of more' : sql.head.length === 1 ? 'row' : 'rows'}</p><form id="saveq" class="row"><input name="name" required maxlength="80" placeholder="Name of a new sheet" aria-label="Name of a new sheet" style="flex:1;min-width:120px;border:1px solid var(--line);border-radius:10px;padding:9px 12px;background:none"><button class="quiet">Keep as a sheet</button></form>` : ''}`,
      panel: `<h2>Tables</h2><div class="plans">${names.map(([n]) => `<button data-table="${slug(n)}" title="Put this table in the question"><span>${slug(n)}<small>${esc(n)}</small></span></button>`).join('')}</div>`, tables: Object.fromEntries(names.map(([n, r]) => [slug(n), r[0].digest]))}; }};
let recordingView = null;
function wavePlot(w, channel, i, fields) {
  const samples = w.rows.filter(r=>Number.isFinite(r[i+1])), values = samples.map(r=>r[i+1]);
  const unit = fields[channel].unit, clockUnit = fields[w.clock].unit;
  const label = channel+' ('+unit+')', title = '<h2>'+esc(label)+'</h2>';
  if (!values.length) return title+'<p>No recorded values in this window.</p>';
  const a=w.rows[0][0], b=w.rows.at(-1)[0], lo=Math.min(...values), hi=Math.max(...values);
  const x=v=>a===b?310:80+495*(v-a)/(b-a), y=v=>hi===lo?75:120-94*(v-lo)/(hi-lo);
  const dots=samples.map(r=>`<circle cx="${x(r[0])}" cy="${y(r[i+1])}" r="2" fill="currentColor"><title>${esc(r[0]+' '+clockUnit+' · '+r[i+1]+' '+unit)}</title></circle>`).join('');
  return title+`<svg viewBox="0 0 600 157" width="100%" role="img" aria-label="${esc(label+' against '+w.clock+' in '+clockUnit)}">
    <path d="M76 16V129H580" fill="none" stroke="currentColor" opacity=".45"/>
    <g fill="currentColor" font-size="13"><text x="70" y="${y(hi)+4}" text-anchor="end">${show(hi)}</text>
    ${lo===hi?'':'<text x="70" y="124" text-anchor="end">'+show(lo)+'</text>'}
    <text x="80" y="148">${esc(a+' '+clockUnit)}</text><text x="575" y="148" text-anchor="end">${esc(b+' '+clockUnit)}</text></g>${dots}</svg>
    <p class="fine">${samples.length} measured · ${w.rows.length-samples.length} missing</p>`;
}
function acquisitionValue({subject,session,trial,sheet=digest}) {
  return JSON.stringify({sheet,subject,session,trial});
}
function waveformChoice() {
  const force=V.made.force;
  if (!force && !columns().some(([,v])=>v.role==='trial')) return '';
  const trial=force ? '<select name="trial">'+pick(force.trials.map(t=>[acquisitionValue(t),[t.subject,t.session,t.trial].join(' · ')]),recordingView?.acquisition && acquisitionValue(recordingView.acquisition))+'</select>' : '<input name="trial" required maxlength="80">';
  return `<form id="waveform"><label>Inspect trial${trial}</label><button class="quiet">Show samples</button></form>`;
}
async function inspectTrial(trial, offset) {
  const selection=typeof trial==='string' ? {waveform_trial:trial} : {acquisition:trial};
  const result=await post({do:'ask',capability:'view_sheet',request:{sheet:digest,...selection,offset}});
  if (result.sheet===digest) recordingView=result.waveform;
}
function signalScreen(w) {
  const stop=w.offset+w.rows.length, page=(i,title)=>`<button class="quiet" data-window-start="${i}">${title}</button>`;
  const channels=w.channels.map((c,i)=>wavePlot(w,c,i,V.columns)).join('');
  const table=`<table><thead><tr>${[w.clock,...w.channels].map(c=>`<th scope="col">${esc(c)} (${esc(V.columns[c].unit)})</th>`).join('')}</tr></thead>
    <tbody>${w.rows.map(r=>'<tr>'+r.map(v=>'<td>'+esc(v??'Missing')+'</td>').join('')+'</tr>').join('')}</tbody></table>`;
  return {say:`<h1 class="h1b">Trial ${esc(w.trial)}</h1>${w.acquisition ? `<p>Subject ${esc(w.acquisition.subject)} · Session ${esc(w.acquisition.session)}</p>` : ''}<p>${esc(name)} · ${digest.slice(0,12)}</p>
    ${waveformChoice()}${V.made.force ? forceSummary(V.made.force) : ''}`,
    sheet:`<header><h2 tabindex="-1" id="wave-range">Samples ${w.offset+1}–${stop} of ${w.count}</h2>
      ${w.offset?page(Math.max(0,w.offset-500),'Previous'):''}${stop<w.count?page(stop,'Next'):''}</header>
      <p>Each dot is a measured sample. Channels share the recorded clock. Each vertical scale is independent.</p>${channels}
      <details><summary>Sample values</summary>${table}</details>`,
    panel:`<button class="quiet" data-wave-close>Back to data</button><h2>Window analysis</h2>
      <p>Use only processed, aligned windows. No zero or baseline correction is applied.</p>
      ${w.window_filter ? `<label>Analysis scope<select id="wave-scope">
        <option value="page" ${w.rows.length<2?'disabled':''}>Shown samples ${w.offset+1}–${stop} (save a filtered revision)</option>
        <option value="revision">All trials in this revision</option></select></label>` : '<p>All trials in this revision. Filter the sheet first to restrict it.</p>'}
      ${w.channels.filter(c=>['N','m/s'].includes(V.columns[c].unit)).map(c=>`<button class="quiet" data-wave-analysis="${esc(c)}">Configure ${esc(c)}</button>`).join('')}`};
}
const forceChannels = {force_z_n:'Vertical', force_left_n:'Left', force_right_n:'Right', force_combined_n:'Combined'};
function forceSpec(fields) {
  const spec = {channels:{}, constants:{}, clock:fields.clock, clock_unit:fields.clock_unit,
    instrument:fields.instrument.trim(), protocol:fields.protocol.trim(), calibration:fields.calibration.trim(),
    orientation:fields.orientation.trim(), sampling_hz:fields.hz ? Number(fields.hz) : null};
  for (const role of ['subject','session','trial']) {
    if (fields[role]) spec[role] = fields[role];
    if (fields[role+'_id'].trim()) spec.constants[role+'_id'] = fields[role+'_id'].trim();
  }
  for (const key of Object.keys(forceChannels)) {
    if (fields[key]) spec.channels[key] = {source:fields[key],unit:fields[key+'_unit']};
  }
  return spec;
}
function forceSummary(q) {
  return `<h2>Acquisition</h2><p>${many(q.samples,'sample')} · ${show(q.sampling_hz)} Hz (${esc(human(q.sampling_source))})</p>
    <p>${esc(q.instrument_id)} · ${esc(q.protocol_id)}</p><p>Declared calibration · ${esc(q.mapping.calibration)}<br>Orientation and zero · ${esc(q.mapping.orientation)}</p>
    <p>Declarations have not been independently verified. These are raw measurements.</p>
    ${q.warnings.map(w=>`<p>${esc(w)}</p>`).join('')}`;
}
function forceAdmission() {
  const values = file.fields || {}, review = file.review, names = Object.keys(file.seen.columns);
  const option = (key, options, empty) => `<select name="${key}" aria-label="${esc(human(key))}">${pick(options.map(x=>[x,x]),values[key],empty)}</select>`;
  const entry = (key,label,required=true) => `<label><span>${label}</span><input name="${key}" maxlength="${['orientation','calibration'].includes(key)?300:80}" value="${esc(values[key])}"${required?' required':''}></label>`;
  const back = '<button type="button" class="quiet" data-force-back>Back to columns</button>';
  if (review) return {
    say:'<h1 class="h1b">Review recording</h1>'+forceSummary(review),
    sheet:`<header><h2>Acquisition order</h2></header>
      <p>${Object.entries(review.mapping.channels).map(([k,v])=>esc(v.source+' ('+v.unit+') → '+forceChannels[k]+' (N)')).join(' · ')}</p>
      <table><thead><tr>${['Subject','Session','Trial','Samples','Start (s)','End (s)','Shortest gap (s)','Longest gap (s)','Min (N)','Max (N)'].map(t=>'<th scope="col">'+t+'</th>').join('')}</tr></thead>
      <tbody>${review.trials.map(t=>'<tr>'+[t.subject,t.session,t.trial,t.n,t.t0,t.t1,t.dmin,t.dmax,t.fmin,t.fmax].map(v=>'<td>'+esc(show(v))+'</td>').join('')+'</tr>').join('')}</tbody></table>
      <p>Range across selected channels. Source SHA-256</p><p style="overflow-wrap:anywhere">${esc(review.source_sha256)}</p>`,
    panel:`<form id="force-save"><label>Name<input name="name" required maxlength="80" value="${esc(file.name.replace(/\.[^.]+$/, ''))}"></label>
      <label>Origin<select name="origin" required><option value="">Choose origin</option><option value="EMPIRICAL">Measured</option><option value="SYNTHETIC">Synthetic</option></select></label>
      <label>Permission or licence<input name="rights" maxlength="500" required></label>
      <label><input type="checkbox" name="allow_export"> Permission includes export</label><button class="go">Admit reviewed recording</button><button type="button" class="quiet" data-force-edit>Edit mapping</button></form>`};
  return {
    say:`<h1 class="h1b">Force recording</h1><p>${esc(file.name)} · ${many(file.seen.rows,'sample')}</p>
      <p>Choose a column or give one fixed identity for the recording. Use a unique trial ID within each subject and session. Select only channels present in the file.</p>${back}`,
    sheet:`<header><h2>Map sample columns</h2></header><form id="force-review">
      ${['subject','session','trial'].map(k=>`<div class="row"><label>${human(k)}${option(k,names,'Fixed value')}</label>${entry(k+'_id','Fixed '+k,false)}</div>`).join('')}
      <div class="row"><label>Clock${option('clock',names,'Choose column')}</label><label>Clock unit${option('clock_unit',['s','ms','sample'],'Choose unit')}</label></div>
      <label>Sampling rate (Hz) · required for sample index<input name="hz" type="number" step="any" min="0" value="${esc(values.hz)}"></label>
      ${Object.entries(forceChannels).map(([k,label])=>`<div class="row"><label>${label} force${option(k,names,'Not recorded')}</label><label>Unit${option(k+'_unit',['N','kN','lbf'],'Choose unit')}</label></div>`).join('')}
      ${entry('instrument','Instrument ID')}${entry('protocol','Protocol ID')}${entry('calibration','Calibration status and date')}${entry('orientation','Axis direction and zero reference')}
      <button class="go">Check recording</button></form>`,
    panel:'<h2>First values</h2>'+names.map((n,i)=>`<p><b>${esc(n)}</b><br>${esc(file.seen.head.slice(0,3).map(r=>r[i]??'missing').join(', '))}</p>`).join('')};
}
async function forceSubmit(t) {
  const current = file, values = Object.fromEntries(new FormData(t));
  if (t.id === 'force-review') current.fields = values;
  const request = {force:forceSpec(current.fields), part:current.part || null};
  const body = {do:'file', file:current.name, data:current.data, request};
  if (t.id === 'force-review') {
    current.review = (await post({...body,capability:'read_file'})).force;
  } else {
    Object.assign(request,{name:values.name.trim(),origin:values.origin,rights:values.rights.trim(),allow_export:values.allow_export==='on',force_review:current.review.review});
    const saved = await post({...body,capability:'add_sheet'});
    if (file === current) { file=null; await reload(); await open(saved.digest); }
  }
}
function admission() { if (file.force) return forceAdmission(); const c = file.seen.columns, t = ['number', 'integer', 'category', 'date', 'datetime', 'boolean'], r = ['subject', 'time', 'group', 'condition', 'trial', 'outcome', 'exposure', 'covariate', 'protocol', 'note']; return {say: `<h1 class="h1b">Is this what it means?</h1><button type="button" class="quiet" data-force>Map a force recording</button><p>${esc(file.name)}: ${many(file.seen.rows, 'row')}. Types, roles and units are a proposal. Correct them here. Whatever does not fit becomes missing and is listed.</p>${file.seen.parts.length > 1 ? `<label class="scope">Part of the workbook <select data-part>${pick(file.seen.parts.map(p => [p, p]), file.part)}</select></label>` : ''}`,
  sheet: `<header><h2>Columns</h2></header><table id="admit"><thead><tr><th>Bring in</th><th>Column</th><th>Type</th><th>Role</th><th>Unit</th><th>First values</th></tr></thead><tbody>${Object.entries(c).map(([n, x], i) => `<tr data-c="${esc(n)}"><td><input type="checkbox" checked aria-label="Bring in ${esc(n)}"></td><td>${esc(n)}</td><td><select aria-label="Type of ${esc(n)}">${pick(t.map(v => [v, v]), x.type)}</select></td><td><select aria-label="Role of ${esc(n)}">${pick(r.map(v => [v, v]), x.role, 'none')}</select></td><td><input list="units" size="7" value="${esc(x.unit)}" aria-label="Unit of ${esc(n)}"></td><td>${esc(file.seen.head.slice(0, 4).map(h => h[i] ?? 'missing').join(', '))}</td></tr>`).join('')}</tbody></table>`,
  panel: `<form id="admission"><label><span>Name</span><input name="name" required maxlength="80" value="${esc(file.name.replace(/\.[^.]+$/, ''))}"></label><label><span>Where it comes from</span><select name="origin"><option value="EMPIRICAL">Measured</option><option value="SYNTHETIC">Synthetic</option><option value="UNSTATED" selected>Not stated</option></select></label><label><span>Who allows its use</span><input name="rights" maxlength="500" placeholder="Consent, agreement, licence"></label><label><input type="checkbox" name="allow_export"> Permission includes export</label><button class="go"${busy ? ' disabled' : ''}>Bring it in</button><button type="button" class="quiet" data-cancel>Leave it</button></form>`}; }
function draw() {
  if (!Desk.on) return;
  // Read focus at redraw time so a late preview cannot move it back after a Tab.
  const field = at === 'pulse' && document.activeElement?.dataset.pulseField;
  const s = SCREENS[at](); SPLIT = !!s.split && (!!s.cards || at === 'sheet' || !!sql && at === 'sql'); document.body.classList.toggle('stage', !!s.stage); root.classList.toggle('split', SPLIT); root.classList.toggle('mapped', at === 'stats' && !!s.sheet); $('say').innerHTML = `<div class="lens" role="group" aria-label="Tools">${LENS[toolsFor(at)].map(([k, t]) => `<button data-at="${k}" aria-pressed="${k === at}">${t}</button>`).join('')}${at === 'models' && DATA ? '<button data-go="twin">Squad twins</button>' : ''}</div>${s.say}`; $('panel').innerHTML = s.panel; $('source').textContent = at === 'records' ? 'Workspace history' : at === 'pulse' ? 'Synthetic study · '+pulse.person() : at === 'models' && model && !making ? `${model.body.sheet_name}${model.body.origin === 'SYNTHETIC' ? ', synthetic data' : ''}` : V ? `${name}${V.origin === 'SYNTHETIC' ? ', synthetic data' : ''}` : '';
  if (field) {
    const control = $('panel').querySelector('[data-pulse-field="' + CSS.escape(field) + '"]');
    if (control && !control.disabled) control.focus({preventScroll:true});
  }
  Kit.rail(Desk.place = at === 'stats' && mapping ? 'canvas' : homeOf(at), !!DATA, true); $('q').placeholder = 'Ask: compare jump between squads';
  const parent = V?.made.how === 'steps' && at === 'sheet' && !file ? V.parents[0] : null; $('back').hidden = !parent; const wide = !!s.table; $('numbers').hidden = !wide; const on = s.sheet || wide && numbers; $('sheet').hidden = !on; $('numbers').setAttribute('aria-pressed', !!(wide && numbers));
  displayedTables = s.table?.tables || [];
  $('sheet').className = s.sheet ? 'admit' : ''; if (on) $('sheet').innerHTML = s.sheet || `<header><h2>Numbers</h2><button class="quiet" data-numbers style="margin-left:auto">Close</button></header>${s.table.tables.map(table).join('')}${s.table.checks.length ? '<h2 style="margin:22px 0 4px">Checks</h2>' + s.table.checks.map(c => `<p>${esc(c.name)}: ${esc(c.rows.map(r => r.map(show).join(' ')).join('; '))}</p>`).join('') : ''}`;
  const cards = !!s.cards; $('board').hidden = !cards;
  if (!cards) $('board').innerHTML = '';
  root.classList.toggle('boarded', cards); root.classList.toggle('home', !!s.home); if (cards) $('board').innerHTML = `${SPLIT && s.key?.n ? `<p class="fine">${s.key.n}</p>` : ''}<div class="cards">${s.cards}</div>`;
  if (at==='records' && !archiveSelection) filterEvidence(evidenceQuery);
  if (s.render) s.render(); else if (s.picture && !(cards && !SPLIT)) { if (!cards) picture(s.picture); else if (['describe', 'visits', 'trace'].includes(s.picture.method) || !solid(s.picture)) landscape((s.picture.sheet || s.picture.request?.sheet) === digest); } else landscape(!!s.landscape && !cards, !!s.home); if (cards && !SPLIT) Kit.tell(s.key); grid(); }
async function showPaper(p) { rests = []; for (const digest of p.request?.results || []) { const kind = START.outcomes.some(x => x.digest === digest) ? 'analyse_experiment' : START.results.some(x => x.digest === digest) ? 'analyse' : START.plans.find(x => x.digest === digest)?.kind || 'fit_model'; try { rests.push([kind, await post({do: 'result', kind, digest})]); } catch { /* its own words stay in the brief even when the record cannot be opened */ } } paper = p; }
/** A saved result, together with the sheet it was calculated from and the form that asked for it. */
async function reopen(d) { const r = await post({do: 'result', digest: d}); if (r.sheet && r.sheet !== digest) try { await open(r.sheet, true); } catch { /* the sheet was withdrawn: the result still stands on its own */ } answer = r; mapping = false; if (METHODS[r.method]) { method = r.method; given = {...r.request?.run}; delete given.method; } }
const work = async (f, quiet) => { if (busy) return; busy = true; holdNavigation(true); const cancel = $('stop-review'); cancel.hidden = false; if (!quiet) document.querySelectorAll('#panel .go,#say .go').forEach(b => { b.disabled = true; b.textContent = 'Working…'; }); try { await f(); } catch (e) { tell(e.message); } cancel.hidden = true; busy = false; holdNavigation(false); draw(); };
const base64 = f => new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(r.result.slice(r.result.indexOf(',') + 1)); r.onerror = () => no(Error('The file could not be read.')); r.readAsDataURL(f); });
const show_model = async d => { model = {digest: d, body: await post({do: 'result', kind: 'fit_model', digest: d}), now: await post({do: 'ask', capability: 'check_model', request: {model: d}})}; model.body.exposures = model.body.request.exposures.map(e => e.column); planned = told = making = draft = null; };
const fit = async request => { const o = await post({do: 'ask', keep: true, capability: 'fit_model', request}); await reload(); await show_model(o.digest); };
const look = async (part) => { file.seen = await post({do: 'file', capability: 'read_file', file: file.name, data: file.data, request: {path: file.name, ...part && {part}}}); file.part = part || file.seen.parts[0]; };

// hands ------------------------------------------------------------------------------------------------
hear('click', e => { const cellAt = e.target.closest?.('[data-at]'); if (cellAt && cellAt.closest('#grid')) { cell = cellAt.dataset.at.split(',').map(Number); fill(); return; } const b = e.target.closest?.('button'); if (!b || b.disabled) return; const d = b.dataset;
  if ('distribution' in d) return work(async()=>{
    const sheet=V, column=col;
    const dist=await post({do:'distribution',sheet:sheet.sheet,column});
    if (V!==sheet || col!==column || dist.sheet!==sheet.sheet || dist.column!==column ||
        dist.rows!==sheet.rows || dist.present+dist.missing!==sheet.rows) throw Error('The distribution does not match the selected revision.');
    sheet.distribution=dist;
  });
  if (d.savedTwin && record?.entry.digest===d.savedTwin) return work(async()=>{
    savedTwin=await post({do:'twin_experiment',kind:record.entry.kind,open:d.savedTwin});
  });
  if ('scienceLibrary' in d) return work(async()=>{
    archiveSelection={library:await post({do:'historical_library'})};
  });
  if ('archivePage' in d) return work(async()=>{
    archivePage=await post({do:'frozen_reports',offset:Number(d.archivePage)});
    archiveSelection=null;
  });
  if ('archiveIndex' in d) return work(async()=>{
    const identity=archivePage.items[Number(d.archiveIndex)];
    const report=await post({do:'frozen_reports',identity});
    archiveSelection={identity,report};
  });
  if ('compareArchive' in d && archiveSelection) return work(async()=>{
    const active=archiveSelection, index=Number($('archive-alternative').value);
    const other=active.report.alternatives[index];
    active.difference=null;
    const result=await post({do:'frozen_reports',identity:active.identity,compare:other});
    if (archiveSelection===active) active.difference={index,other,changes:result.changes};
  });
  if ('closeArchive' in d) { archiveSelection=archivePage=savedTwin=null; draw(); return; }
  if (archiveSelection && ['html','document'].includes(d.reportDownload)) {
    const {identity,report}=archiveSelection, html=d.reportDownload==='html';
    if(!report[d.reportDownload]) return;
    const anchor=document.createElement('a'), file=new Blob([report[d.reportDownload]],{type:html?'text/html;charset=utf-8':'application/json'});
    anchor.download='report-v'+identity.version+'-'+identity.content_hash.slice(0,12)+(html?'.html':'.json');
    anchor.href=URL.createObjectURL(file); anchor.click(); setTimeout(()=>URL.revokeObjectURL(anchor.href),30000);
    return;
  }
  if ('saveTwin' in d && twinPending && twinResult?.preview) {
    const design=twinPending, preview=twinResult.preview;
    return work(async()=>{
      const result=await post({do:'twin_experiment',design,preview,keep:true});
      if(twinPending===design) twinResult=result;
      await reload();
    });
  }
  if ('cohort' in d) {
    designDraft=read($('register').querySelector('[data-group]'));
    return work(async()=>{
      const data=await post({do:'cohort',sheet:digest});
      if(data.sheet===digest) designDraft={...designDraft,persons:data.persons,blocks:[]};
    });
  }
  if ('editDesign' in d) { designCheck=null; draw(); return; }
  if ('freezeDesign' in d && designCheck) {
    const reviewed=designCheck.request;
    return work(async()=>{
      trial=await post({do:'ask',keep:true,capability:'register_experiment',request:reviewed});
      found=designCheck=null; designDraft=freshDesign(); await reload();
    });
  }
  if ('forkDesign' in d) {
    designDraft={...trial.request,name:'',...freshDesign()};
    designCheck=trial=found=null; draw(); return;
  }
  if (d.studyMethod) { chooseStudyMethod(d.studyMethod); draw(); return; }
  if ('waveClose' in d) { recordingView=null; draw(); return; }
  if ('windowStart' in d) { work(()=>inspectTrial(recordingView.acquisition ?? recordingView.trial,+d.windowStart)).then(()=>$('wave-range')?.focus()); return; }
  if ('waveAnalysis' in d) {
    const view=recordingView, page=$('wave-scope')?.value==='page';
    work(async ()=>{
      if (page) {
        if (view.acquisition.sheet!==digest) throw Error('Reopen the acquisition in this revision.');
        const child=await post({do:'ask',keep:true,capability:'change_sheet',
          request:{sheet:digest,steps:[view.window_filter]}});
        if (child.rows!==view.rows.length) throw Error('The filtered revision does not match the displayed window.');
        await reload();
        await open(child.digest,true);
      }
      at='stats'; mapping=false; chose=true; method='trace'; given={outcome:d.waveAnalysis}; answer=null; port=null; recordingView=null;
    });
    return;
  }
  if (file && ('force' in d || 'forceBack' in d || 'forceEdit' in d)) {
    file.force = !('forceBack' in d); file.review = null; draw(); return;
  }
  if (b.id === 'lamp') { Kit.lamp(!document.documentElement.classList.contains('dark')); draw(); }
  else if (d.page !== undefined) {
    const container=b.closest('[data-result-table]'), t=displayedTables[+d.index];
    if (!container || !t || !(+d.page>=0 && +d.page<t.rows.length)) return;
    container.innerHTML=tablePage(t,+d.index,+d.page);
    container.querySelector('h2').focus();
  }
  else if (b.id === 'numbers' || 'numbers' in d) { numbers = !numbers; draw(); } else if (b.id === 'back') work(async () => { const p = V.parents[0]; await post({do: 'ask', keep: true, capability: 'restore_sheet', request: {sheet: p, name}}); await reload(); await open(p, true); });
  else if (d.topic !== undefined) { topic = +d.topic; draw(); }
  else if (d.way !== undefined) { chose = !!d.way; answer = null; given = {}; if (d.way) chooseStudyMethod(d.way); draw(); }
  else if (d.compareRecord) work(async()=>{
    const selected = record, other = await post({do:'records',digest:d.compareRecord});
    if (selected === record && other.entry.kind === record.entry.kind && other.entry.name === record.entry.name) comparison=other;
  });
  else if (d.record) work(()=>ledger(d.record));
  else if (d.openRecord && record?.entry.digest === d.openRecord) work(async()=>{
    const id=d.openRecord;
    switch(record.entry.kind) {
      case 'analyse': await reopen(id); at='stats'; break;
      case 'sheet': await open(id,true); file=sql=null; at='sheet'; break;
      case 'project_model':
      case 'search_plans': {
        const item=await post({do:'result',kind:record.entry.kind,digest:id});
        await show_model(item.model); planned=item; hunt=record.entry.kind==='search_plans'; at='models'; break;
      }
      case 'fit_model': await show_model(id); at='models'; break;
      case 'register_experiment': trial=await post({do:'result',kind:'register_experiment',digest:id}); found=making=null; at='trials'; break;
      case 'analyse_experiment': await openConduct(id); break;
      case 'write_brief': await showPaper(await post({do:'result',kind:'write_brief',digest:id})); at='briefs'; break;
    }
  });
  else if (d.reopen) work(async () => { await reopen(d.reopen); at = 'stats'; });
  else if (d.try) askQuestion(d.try, model?.digest);
  else if (d.table) { const t = $('say').querySelector('textarea'); t.setRangeText(d.table, t.selectionStart, t.selectionEnd, 'end'); t.focus(); }
  else if ('integrity' in d) work(async()=>{
    verification=null;
    document.querySelector('[data-check-result]')?.remove();
    verification=await post({do:'records',action:'integrity'});
  });
  else if (d.recompute) work(async()=>{checked=await post({do:'records',action:'replay',digest:d.recompute});});
  else if ('fitSheet' in d) { at='models'; making={name}; other=null; draw(); }
  else if (d.at) { mapping = false; at = d.at; making = null; if (at==='records') return work(()=>ledger()); if (at !== 'sheet') file = null; if (at === 'sheet' && sql && digest) sql = null; const last = Object.values(START.models)[0]; if (at === 'pulse') { numbers = !World.ok; pulse.enter(); } else if (at === 'models' && !model && last) work(() => show_model(last[0].digest)); else draw(); } else if (d.col !== undefined) { if (!sql) { col = d.col; draw(); } } else if (d.more) { b.parentElement.querySelector(':scope>.many').insertAdjacentHTML('beforeend', b.previousElementSibling.innerHTML); b.textContent = 'Add another'; }
  else if (d.rev) work(() => open(d.rev, true)); else if ('restore' in d) work(async () => { await post({do: 'ask', keep: true, capability: 'restore_sheet', request: {sheet: digest, name}}); await reload(); }); else if ('cancel' in d) { file = null; draw(); }
  else if (d.result) work(() => reopen(d.result)); else if ('keep' in d) work(async () => { answer = await post({do: 'ask', keep: true, capability: 'analyse', request: answer.request, preview: answer.preview}); await reload(); tell('Saved with the sheet revision it came from.'); });
  else if ('less' in d) { const i = b.parentElement; if (i.parentElement.children.length > +i.parentElement.dataset.least) i.remove(); else tell('One has to stay.'); }
  else if (d.model) { at='models'; work(async()=>{ await show_model(d.model); hunt=d.mode==='search'; }); } else if ('new' in d) { making = {name}; other = null; draw(); } else if ('findings' in d) { planned = told = null; draw(); } else if (d.changed) work(async () => { told = await post({do: 'ask', capability: 'compare_models', request: {older: d.changed, newer: model.digest}}); });
  else if ('refit' in d) work(() => { const now = x => x && Object.values(START.sheets).find(r => r.some(q => q.digest === x))?.[0].digest || x, q = model.body.request; return fit({...q, sheet: now(q.sheet), exposure_sheet: now(q.exposure_sheet)}); });
  else if (d.trial) work(async () => { trial = await post({do: 'result', kind: 'register_experiment', digest: d.trial}); found = null; }); else if ('untrial' in d) { designCheck=null; designDraft=freshDesign(); trial = found = making = null; draw(); } else if (d.found) work(()=>openConduct(d.found));
  else if (d.paper) work(async () => { await showPaper(await post({do: 'result', kind: 'write_brief', digest: d.paper})); }); else if ('unpaper' in d) { paper = null; draw(); }
  else if (d.inspect) work(async () => {
    if (d.newer) {
      await show_model(d.newer);
      told = await post({do: 'ask', capability: 'compare_models', request: {older: d.inspect, newer: d.newer}});
      at = 'models';
    } else { await open(d.inspect); at = 'sheet'; }
  });
  else if ('execute' in d) work(async () => {
    const review = asked.review, cancel = document.getElementById('stop-review');
    cancel.hidden = false;
    try {
      const saved = await post({do: 'execute_review', review});
      await reload();
      if (review.tool === 'calibrate') {
        asked = {q: asked.q, understood: false, declined: false, missing: [], completed: true,
          say: 'Saved twin ' + saved.digest.slice(0, 12) + '. Validation status ' + saved.status + '. The full record is under History.'};
      } else if (review.tool === 'analyse') {
        await open(saved.sheet); at = 'stats'; method = saved.method; given = {...saved.request.run}; delete given.method;
        answer = await post({do: 'result', digest: saved.digest});
      } else {
        at = 'models'; await show_model(saved.model || saved.digest);
        if (saved.model) { planned = saved; hunt = !!saved.plan; }
      }
      tell('Saved evidence ' + saved.digest.slice(0, 12));
    } finally { cancel.hidden = true; }
  });
  else if ('stopReview' in d) post({do: 'cancel_review'}).catch(e => tell(e.message));
  else if ('review' in d) work(async () => { const a = asked, r = a.request; if (a.sheet && a.sheet !== digest) await open(a.sheet);
    if (a.screen === 'briefs') paper = null; else if (a.screen === 'stats') { method = r.method; given = {...r}; delete given.method; answer = null; } else if (a.screen === 'trials') {trial=found=making=designCheck=null; designDraft={...freshDesign(),...r};} else if (a.screen === 'models') { if (r.model) { await show_model(r.model); hunt = a.capability === 'search_plans'; draft = r; } else making = {name, ...r}; } at = a.screen; });
  else if ('hunt' in d) { hunt = !!d.hunt; draw(); } else if (d.plan) work(async () => { at='models'; const o = await post({do: 'result', kind: d.kind, digest: d.plan}); hunt = !!o.plan; if (model?.digest !== o.model) await show_model(o.model); planned = o; told = null; }); else if ('keepplan' in d) work(async () => { planned = await post({do: 'ask', keep: true, capability: planned.plan ? 'search_plans' : 'project_model', request: planned.request, preview: planned.preview}); await reload(); tell('Saved with the model it came from.'); });
  else if (d.export) work(async () => { const o = await post({do: 'export', digest: d.digest, kind: d.export}); tell(`${o.already ? 'Already there' : 'Written'}: ${o.path}`); }, true); });
const askQuestion = (q, selected) => work(async () => {
  if (/^(?:open |explore )?(?:synthetic )?(?:pulse study|digital twin|twin study)$/i.test(q.trim())) {
    at = 'pulse'; numbers = !World.ok; await pulse.review(); return;
  }
  asked = {q, ...await post({do: 'ask', capability: 'plan_question', request: {question: q, ...digest && {sheet: digest}, ...selected && {model: selected}}})};
});
hear('change', e => { const t = e.target, d = t.dataset; if ('askModel' in d) { if (t.value) askQuestion(asked.q, t.value); } else if ('open' in d) work(async () => { await open(t.value); if (at==='trials' && found?.sheet!==digest) found=null; if (at === 'models') { making = {name}; other = null; } }); else if ('step' in d) { step = t.value; draw(); } else if ('model' in d) work(() => show_model(t.value)); else if (t.closest('[data-f=exposure_sheet]')) work(async () => { making = read(t.closest('form').querySelector('[data-group]')); other = t.value ? (await post({do: 'ask', capability: 'view_sheet', request: {sheet: t.value, limit: 1}})).columns : null; }, true); else if ('method' in d) { method = t.value; given = {}; answer = null; draw(); } else if ('part' in d) work(() => look(t.value)); else if (t.type === 'file' && t.files[0]) work(async () => { const f = t.files[0]; file = {name: f.name, data: await base64(f)}; at = 'sheet'; try { await look(); } catch (x) { file = null; throw x; } }); });
hear('submit', e => { e.preventDefault(); const t = e.target; if (t.id === 'ask') { const q = $('q').value.trim(); if (q) { at = 'ask'; $('q').value = ''; askQuestion(q); } } else if (t.id === 'programme') {
    const r=Object.fromEntries(new FormData(t)), ids=s=>s.split(',').map(v=>v.trim()).filter(Boolean);
    const athletes=ids(r.who);
    if (!athletes.length) return tell('Select participants first.');
    const request={...r, metric:r.metric.trim(), who:{athletes}, against:ids(r.against).length?{athletes:ids(r.against)}:null, window:+r.window, smallest:+r.smallest};
    work(async()=>{const saved=await post({do:'records',action:'programme',request}); await ledger(saved.digest);});
  } else if (t.id === 'step') { const s = {do: step, ...read(t.querySelector('[data-group]'))}; if (step === 'describe' && !s.role) s.role = 'none'; work(async () => { const o = await post({do: 'ask', keep: true, capability: 'change_sheet', request: {sheet: digest, steps: [s]}}); await reload(); await open(o.digest, true); const r = o.made.report[0]; tell(`${STEP[step]}: ${r.rows_before.toLocaleString('en-GB')} to ${r.rows_after.toLocaleString('en-GB')} rows.${r.note ? ' ' + r.note : ''}`); }); }
  else if (t.id === 'choose-twin') {
    const twin = Object.fromEntries(new FormData(t)), q = asked.q;
    work(async () => { asked = {q, ...await post({do: 'ask', capability: 'plan_question', request: {question: q, twin}})}; });
  }
  else if (t.id === 'method' && port) { const run = {method, ...read(t.querySelector('[data-group]'))}, from = port;
    work(async () => {
      const revision=JSON.stringify(from);
      const next=await reviseTable(planDraft,from,run,request=>post({do:'ask',capability:'workflow',request}));
      if (from!==port || revision!==JSON.stringify(port) || from.snapshot!==JSON.stringify(planDraft) ||
          JSON.stringify(run)!==JSON.stringify({method,...read($('method').querySelector('[data-group]'))}))
        throw Error('Inputs changed. Check the table and calculate again.');
      planDraft=next; planPreview=null; port=null; given={};
      mapping=true; chosen=from.replace ?? next.steps.length-1;
      tell('Workflow updated. Preview the results before freezing.');
    }); }
  else if (t.id === 'method') { given = read(t.querySelector('[data-group]')); work(async () => { answer = await post({do: 'ask', capability: 'analyse', request: {sheet: digest, run: {method, ...given}}}); }); }
  else if (t.id === 'brief') { const request = {...read(t.querySelector('[data-group]')), results: [...t.querySelectorAll('[name=rests]:checked')].map(x => x.value)}; work(async () => { const p = await post({do: 'ask', keep: true, capability: 'write_brief', request}); await reload(); await showPaper(p); }); }
  else if (t.id === 'wonder') askQuestion(t.elements.q.value.trim(), model?.digest);
  else if (t.id === 'twin-work') {
    twinDraft=Object.fromEntries(new FormData(t));
    work(async()=>{
      const design=twinPending=twinInputs(twinDraft);
      twinResult=null;
      const result=await post({do:'twin_experiment',design});
      if(twinPending===design) twinResult=result;
    });
  }
  else if (t.id === 'register') {
    designDraft=read(t.querySelector('[data-group]'));
    const request=designDraft;
    work(async()=>{ const result=await post({do:'design',request}); if(designDraft===request) designCheck=result; });
  }
  else if (t.id === 'judge') { const request = {experiment: trial.digest, sheet: digest, ...read(t.querySelector('[data-group]'))}; work(async () => { found = await post({do: 'ask', keep: true, capability: 'analyse_experiment', request}); await reload(); }); }
  else if (t.id === 'fit') { making = read(t.querySelector('[data-group]')); work(() => fit({sheet: digest, ...making})); }
  else if (t.id === 'sweep') {
    const form=new FormData(t);
    work(async()=>{
      const request=sweepRequest(form,model);
      const result=await post({do:'ask',capability:'project_model',request});
      if(result.model===model.digest) { hunt=false; told=draft=null; planned=result; }
    });
  }
  else if (t.id === 'plan' || t.id === 'hunt') { const capability = t.id === 'hunt' ? 'search_plans' : 'project_model'; const request = {model: model.digest, ...read(t.querySelector('[data-group]'))}; work(async () => { told = null; planned = await post({do: 'ask', capability, request}); }); }
  else if (t.id === 'waveform') work(()=>inspectTrial(V.made.force ? JSON.parse(t.elements.trial.value) : t.elements.trial.value,0));
  else if (t.id === 'force-review' || t.id === 'force-save') work(()=>forceSubmit(t));
  else if (t.id === 'admission') { const cols = Object.fromEntries([...document.querySelectorAll('#admit tbody tr')].filter(r => r.querySelector('input').checked).map(r => { const [ty, ro] = r.querySelectorAll('select'), u = r.querySelectorAll('input')[1].value.trim(); return [r.dataset.c, {type: ty.value, role: ro.value || null, unit: u || null}]; })); const f = t.elements; const request = {path: file.name, name: f.name.value.trim(), origin: f.origin.value, rights: f.rights.value.trim(), allow_export: f.allow_export.checked, columns: cols, ...file.seen.parts.length > 1 && {part: file.part}}; work(async () => { const o = await post({do: 'file', capability: 'add_sheet', file: file.name, data: file.data, request}); file = null; await reload(); await open(o.digest); }); }
  else if (t.id === 'sql') { const q = t.elements.q.value, tables = SCREENS.sql().tables, used = Object.fromEntries(Object.entries(tables).filter(([n]) => new RegExp(`\\b${n}\\b`, 'i').test(q))); SCREENS.text = q; work(async () => { sql = {...await post({do: 'ask', capability: 'query_sheets', request: {sheets: Object.keys(used).length ? used : tables, sql: q, limit: 1000}}), q, used}; cell = [0, 0]; }); }
  else if (t.id === 'saveq') { const n = t.elements.name.value.trim(); work(async () => { const o = await post({do: 'ask', keep: true, capability: 'save_query', request: {sheets: Object.keys(sql.used).length ? sql.used : SCREENS.sql().tables, sql: sql.q, name: n}}); await reload(); await open(o.digest); at = 'sheet'; }); } });
hear('studio-flat', () => { numbers=true; if (!document.activeElement?.closest('form')) draw(); }, window);
hear('keydown', e => {
  if (e.key==='Escape' && numbers && !$('numbers').hidden) { numbers=false; draw(); $('numbers').focus(); }
});
let sized; hear('resize', () => { clearTimeout(sized); sized = setTimeout(() => { if (!document.activeElement?.closest('form')) draw(); }, 150); }, window);
document.body.insertAdjacentHTML('beforeend', `<datalist id="units">${START.units.map(u => `<option value="${esc(u)}">`).join('')}</datalist>`);
const newest = Object.values(START.sheets).map(r => r[0]).sort((a, b) => a.at < b.at ? 1 : -1)[0]; if (newest) await open(newest.digest);
window.Research = {get state() { return {at, name, digest, V, answer, sql}; }};
return {go(place) {
  mapping = place === 'canvas';
  at = mapping ? 'stats' : place;
  if (place === 'sheet') sql = null; if (place === 'pulse') { numbers = !World.ok; pulse.enter(); } else if (place === 'records') work(() => ledger()); else if (place === 'models' && !model && Object.values(START.models)[0]) work(() => show_model(Object.values(START.models)[0][0].digest)); else draw(); }};
}
})();
