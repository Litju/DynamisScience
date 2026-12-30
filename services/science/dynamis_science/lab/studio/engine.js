// Plans, people and dates as the page needs them. It calculates no science: every number is asked from the engine on this computer,
// in the same words that saving uses, so what is on screen is what is stored.
const Engine = (() => {
if (!DATA) return null;
const R = DATA.roster, DAY = 864e5, NOW = new Date(DATA.now + 'T12:00'), W0 = (NOW.getDay() + 6) % 7, METRICS = Object.keys(DATA.models);
const mean = a => { let s = 0; for (const x of a) s += x; return s / a.length; };
const qs = (a, q) => { const s = Float64Array.from(a).sort(); return q.map(p => { const k = p * (s.length - 1), l = Math.floor(k); return s[l] + (s[Math.min(l + 1, s.length - 1)] - s[l]) * (k - l); }); };
const at = d => new Date(+NOW + d * DAY), iso = d => at(d).toISOString().slice(0, 10), weekday = d => (W0 + d + 700) % 7;
const models = m => DATA.models[m], index = Object.fromEntries(R.map((r, i) => [r.athlete, i]));
const interval = q => ({low: q.low95, mean: q.mean, high: q.high95}), nothing = {low: 0, mean: 0, high: 0};

// plans: a plan is relative to each athlete's own last four weeks, so one description fits everyone
const base = {share: 1, td: 0, tc: 0, games: 0, min: 90, own: true, rest: 0, only: 'all', mult: {}}, plan = (name, o = {}) => ({...base, mult: {}, ...o, name});
const gameDays = (p, H) => { const o = []; for (let d = 0; d < H; d++) if (weekday(d) === 2 || weekday(d) === 5) o.push(d); return p.games ? o.slice(-p.games) : []; };
/** A plan on screen in the engine's own words. */
function scenario(p, H, fits, k = 0, all = [p]) {
  const spec = {volume: p.share, taper_days: p.td, taper_cut: p.td ? p.tc : 0, rest_after: p.games ? p.rest : 0, match_rpe: 8, minutes: p.own ? ('expected_minutes' in R[0] ? 'expected_minutes' : 90) : p.min, matches: gameDays(p, H).map(iso), days: Object.fromEntries(Object.entries(p.mult).filter(([d]) => d < H).map(([d, x]) => [iso(+d), x]))};
  const name = all.findIndex(q => q.name === p.name) === k ? p.name : `${p.name} (${k + 1})`;
  return p.only === 'all' ? {name, plan: spec} : {name, rules: [{who: {athletes: R.filter(r => fits(r, p.only)).map(r => r.athlete)}, plan: spec}]};
}
const shared = ({metric, ids, H, explore}) => ({twins: ids.map(i => models(metric)[i].digest), pools: DATA.squads[metric].status === 'SUPPORTED' ? [DATA.squads[metric].digest] : [], on: iso(H), accept_exploratory: !!explore});
const ASK = {
  squad: o => { const plans = o.plans.length > 1 ? o.plans : [o.plans[0], {...o.plans[0], name: 'Same again'}], scenarios = plans.map((p, k) => scenario(p, o.H, o.applies, k, plans)); return {...shared(o), scenarios, reference: scenarios[0].name}; },
  rank: o => ({...shared(o), plan: scenario(o.plan, o.H, o.applies), top: o.top, scale: o.scale}),
  forecast: o => ({...shared(o), plan: scenario(o.plan, o.H, o.applies)}),
  session_value: o => ({...shared(o), plan: scenario(o.plan, o.H, o.applies)}),
  squad_sweep: o => ({...shared(o), plan: scenario({...o.plan, td: 0, tc: 0}, o.H, o.applies), x: {name: 'taper_days', values: o.days}, y: {name: 'taper_cut', values: o.cuts}}),
};

// asking: an answer that is not here yet stops the drawing, which starts again when it arrives. Only the newest question waits.
const known = new Map(); let running = false, next = null;
function get(kind, o) {
  const request = ASK[kind](o), key = kind + JSON.stringify(request);
  if (!known.has(key)) throw {wait: {kind, request, key}};
  const result = known.get(key);
  if (!result.refused) o.onResult?.({capability: kind, preview: result.preview, request: structuredClone(request)});
  return result;
}
async function load(wait, then) {
  next = {wait, then}; if (running) return; running = true;
  while (next) {
    const {wait: w, then: done} = next; next = null;
    if (!known.has(w.key)) { let a; try { a = await (await fetch('look', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({kind: w.kind, request: w.request})})).json(); } catch { a = {refused: 'The engine did not answer. Close this window and open the studio again.', passing: true}; } if (known.size > 80) known.delete(known.keys().next().value); known.set(w.key, a); if (a.passing) setTimeout(() => known.delete(w.key), 50); }
    if (!next) done();
  }
  running = false;
}
const leftOut = a => (a.left_out || []).map(x => [index[x.athlete], x.reason, x.acceptable]);

const trained = metric => DATA.squads[metric].status === 'SUPPORTED' || models(metric).some(m => m.basis !== 'tests');
/** Compare plans for some athletes. `at` and `stat` are the engine's numbers; `average` and `each` are draws to look at. */
function sameScenario(a,b,contrast) {
  if (!a || !b || contrast.mean !== 0 || contrast.low !== 0 || contrast.high !== 0) return false;
  const inputs = ({name, ...spec}) => JSON.stringify(spec);
  return inputs(a) === inputs(b);
}
function compare(o) {
  const a = get('squad', o), one = o.ids.length === 1, unit = one ? DATA.squads[o.metric].unit : '%', H = o.H;
  if (typeof a.refused === 'string') return {ids: [], out: [], refused: a.refused, acceptable: a.acceptable, one, unit, H, limits: []};
  const rows = a.result.athletes, T = a.result.timeline, ids = rows.map(r => index[r.athlete]), k1 = one ? models(o.metric)[ids[0]].usual / 100 : 1, each = (k, n, u) => a.draws.each[k][n].map(v => v * u), up = q => ({up: q.chance_higher ?? 0});
  const specs = ASK.squad(o).scenarios;
  return {ids, out: leftOut(a), limits: a.limits, one, unit, H, scatter: a.scatter,
    same: (k, contrast) => sameScenario(specs[0],specs[k],contrast),
    at: k => one ? {...interval(rows[0].scenarios[k].difference), ...up(rows[0].scenarios[k])} : {...interval(a.result.groups[0].scenarios[k].percent), ...up(a.result.groups[0].scenarios[k])},
    line: k => T[k].difference.mean.map(v => v * k1), bounds: (k, d) => [T[k].difference.low95[d] * k1, T[k].difference.high95[d] * k1],
    average: (k, d) => a.draws.average[k][d].map(v => v * k1), load: k => T[Math.min(k, T.length - 1)].load,
    stat: (k, n) => ({...interval(rows[n].scenarios[k][one ? 'difference' : 'percent']), ...up(rows[n].scenarios[k])}), each: (k, n) => each(k, n, one ? 1 : 100 / models(o.metric)[ids[n]].usual),
    share: (k, n) => ({...interval(rows[n].scenarios[k].percent), ...up(rows[n].scenarios[k])}), shares: (k, n) => each(k, n, 100 / models(o.metric)[ids[n]].usual)};
}
/** Where the chosen athletes are expected to be on every day of a plan, percent from own usual. */
function forecast(o) { const a = get('forecast', o); return typeof a.refused === 'string' ? {refused: a.refused, acceptable: a.acceptable} : {days: a.result.days.map(interval), draws: a.draws, ids: a.result.athletes.map(r => index[r.athlete]), out: leftOut(a), limits: a.limits}; }
/** Athletes against each other on one day. */
function rank(o) { const a = get('rank', o); return typeof a.refused === 'string' ? {refused: a.refused, acceptable: a.acceptable} : {unit: a.outcomes[0].unit + (a.request.scale === 'mass' ? ' / kg^' + a.request.exponent : ''), ids: a.outcomes[0].athletes.map(r => index[r.athlete]), draws: a.draws, out: leftOut(a), rows: a.outcomes[0].athletes.map(r => ({...interval(r), top: r.chance_top, from: r.rank_low95, to: r.rank_high95, place: r.expected_rank}))}; }
const sessions = o => { const a = get('session_value', o); return typeof a.refused === 'string' ? a : a.result.days; };
const taper = o => { const a = get('squad_sweep', o); return typeof a.refused === 'string' ? a : a.result; };
return {R, METRICS, mean, qs, at, iso, models, index, plan, gameDays, ASK, load, trained, compare, forecast, rank, sessions, taper, nothing};
})();
if (typeof module !== 'undefined') module.exports = Engine;
