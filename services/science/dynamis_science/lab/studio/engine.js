// The product's own equations on 300 stored draws per athlete, so a plan answers while it is being dragged.
// Saving a plan runs the full engine; `parity()` compares the two.
const Engine = (() => {
if (!DATA) return null;
const R = DATA.roster, DAY = 864e5, NOW = new Date(DATA.now + 'T12:00'), W0 = (NOW.getDay() + 6) % 7, HM = 28, METRICS = Object.keys(DATA.models), N = DATA.models[METRICS[0]][0].draws.a.length, PAST = DATA.counts.days;
const mean = a => { let s = 0; for (const x of a) s += x; return s / a.length; };
const qs = (a, q) => { const s = Float64Array.from(a).sort(); return q.map(p => { const k = p * (s.length - 1), l = Math.floor(k); return s[l] + (s[Math.min(l + 1, s.length - 1)] - s[l]) * (k - l); }); };
const sum = x => { const q = qs(x, [.025, .975]); return {low: q[0], mean: mean(x), high: q[1], up: mean(x.map(v => +(v > 0)))}; };
const at = d => new Date(+NOW + d * DAY), iso = d => at(d).toISOString().slice(0, 10), weekday = d => (W0 + d + 700) % 7;
const models = m => DATA.models[m], index = Object.fromEntries(R.map((r, i) => [r.athlete, i]));

// plans: a plan is relative to each athlete's own last four weeks, so one description fits everyone
const base = {share: 1, td: 0, tc: 0, games: 0, min: 90, own: true, rest: 0, only: 'all', mult: {}}, plan = (name, o = {}) => ({...base, mult: {}, ...o, name});
const gameDays = (p, H) => { const o = []; for (let d = 0; d < H; d++) if (weekday(d) === 2 || weekday(d) === 5) o.push(d); return p.games ? o.slice(-p.games) : []; };
const lasts = r => r.expected_minutes ?? 90;
function dose(i, p, H, metric, applies) {
  const m = models(metric)[i], on = applies ? applies(R[i], p.only) : true, q = on ? p : base, g = on ? gameDays(p, H) : [];
  const out = Array.from({length: H}, (_, d) => m.week[weekday(d)] * q.share * (d >= H - q.td ? 1 - q.tc : 1));
  for (const d of g) for (let k = 1; k <= q.rest; k++) if (d + k < H) out[d + k] = 0;
  for (const d of g) out[d] = (q.own ? lasts(R[i]) : q.min) * 8;
  return on ? out.map((x, d) => x * (p.mult[d] ?? 1)) : out;
}
const random = (s => () => { s |= 0; s = s + 0x6D2B79F5 | 0; let t = Math.imul(s ^ s >>> 15, 1 | s); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; })(7);
const normal = () => Math.sqrt(-2 * Math.log(1 - random())) * Math.cos(6.283185 * random()), Z = {}, noise = k => Z[k] ??= Float32Array.from({length: N * HM}, normal);
/** Expected performance for every day and draw. Without drift it is the plan's effect alone. */
function path(metric, i, x, drift = true) {
  const m = models(metric)[i], D = m.draws, H = x.length, out = Array.from({length: H + 1}, () => new Float64Array(N)), z = noise(metric + i), trained = m.basis !== 'tests';
  for (let j = 0; j < N; j++) {
    let F = D.F[j], G = D.G[j], w = 0; const e1 = Math.exp(-1 / D.tau1[j]), e2 = Math.exp(-1 / D.tau2[j]), s = D.sigma[j] * Math.sqrt(D.lam[j]), a = trained ? D.a[j] : 0, g = trained ? D.g[j] : 0;
    out[0][j] = D.level[j] + a * F + g * G;
    for (let d = 0; d < H; d++) { const u = x[d] / m.habitual - 1; F = e1 * F + (1 - e1) * u; G = e2 * G + (1 - e2) * u; if (drift) w += s * z[d * N + j] + D.slope[j]; out[d + 1][j] = D.level[j] + w + a * F + g * G; }
  }
  return out;
}
/** Why a plan goes beyond what this athlete has done, or null. */
function beyond(metric, i, x) {
  const m = models(metric)[i], past = DATA.load[R[i].athlete], n = v => Math.round(v * 7).toLocaleString('en');
  for (const w of [7, 28]) {
    const all = [...past.slice(-w + 1), ...x]; let top = -1, low = 1e9;
    for (let e = w; e <= all.length; e++) { let s = 0; for (let k = e - w; k < e; k++) s += all[k]; top = Math.max(top, s / w); low = Math.min(low, s / w); }
    const [a, b] = m.range[w];
    if (top > b * 1.15) return `${w}-day load would reach ${n(top)} a week; the most on record is ${n(b)}`;
    if (low < a * .85) return `${w}-day load would fall to ${n(low)} a week; the least on record is ${n(a)}`;
  }
  return null;
}
const trained = metric => DATA.squads[metric].status === 'SUPPORTED' || models(metric).some(m => m.basis !== 'tests');
/** Compare plans for some athletes. Draws stay aligned across athletes because they share what is unknown about the squad. */
function compare({metric, ids, plans, H, explore, applies}) {
  const out = [], use = [], loads = plans.map(p => R.map((_, i) => ids.includes(i) ? dose(i, p, H, metric, applies) : null)), K = models(metric);
  for (const i of ids) {
    if (K[i].basis === 'tests') { out.push([i, 'no training signal for this outcome']); continue; }
    const k = plans.findIndex((_, k) => beyond(metric, i, loads[k][i]));
    if (k >= 0 && !explore) out.push([i, `${plans[k].name}: ${beyond(metric, i, loads[k][i])}`]); else use.push(i);
  }
  const one = ids.length === 1, scale = i => one ? 1 : 100 / K[i].usual, paths = plans.map((_, k) => use.map(i => path(metric, i, loads[k][i])));
  const average = (k, d) => { const o = new Float64Array(N); use.forEach((i, n) => { const x = paths[k][n][d], r = paths[0][n][d], s = scale(i) / use.length; for (let j = 0; j < N; j++) o[j] += (x[j] - r[j]) * s; }); return o; };
  const each = (k, n) => paths[k][n][H].map((v, j) => (v - paths[0][n][H][j]) * scale(use[n]));
  const load = k => Array.from({length: H}, (_, d) => mean((use.length ? use : ids).map(i => loads[k][i][d])));
  const scatter = use.length ? mean(use.map(i => mean(K[i].draws.sigma) * scale(i))) : 0;
  return {ids: use, out, one, unit: one ? DATA.squads[metric].unit : '%', average, each, load, scatter, H, plans};
}
/** Results on one day for every athlete under one plan, as percent above or below their own usual, or raw. */
function field({metric, ids, plan: p, H, scale = 'own', applies}) {
  return ids.map(i => { const m = models(metric)[i], v = path(metric, i, dose(i, p, H, metric, applies))[H]; return scale === 'own' ? v.map(y => 100 * (y / m.usual - 1)) : scale === 'mass' ? v.map(y => y / R[i].body_mass ** .67) : v; });
}
function rank(v, top) {
  const n = v.length, first = new Float64Array(n), place = v.map(() => new Float64Array(N));
  for (let j = 0; j < N; j++) v.map((x, i) => [x[j], i]).sort((a, b) => b[0] - a[0]).forEach(([, i], r) => { place[i][j] = r + 1; if (r < top) first[i] += 1 / N; });
  return v.map((_, i) => ({top: Math.min(1, first[i]), low: qs(place[i], [.025])[0], high: qs(place[i], [.975])[0], place: mean(place[i])}));
}
/** Chance of 0, 1, 2 … athletes more than 5 % under their own usual at the same time. */
function below(o) { const v = field({...o, scale: 'own'}), n = new Float64Array(o.ids.length + 1), each = v.map(x => mean(x.map(y => +(y < -5)))); for (let j = 0; j < N; j++) n[v.filter(x => x[j] < -5).length] += 1 / N; return {n, each, expected: n.reduce((a, p, k) => a + p * k, 0)}; }
/** The plan's effect alone, averaged over athletes, as percent of usual. */
const quiet = (metric, ids, p, H, applies) => mean(ids.map(i => 100 * mean(path(metric, i, dose(i, p, H, metric, applies), false)[H]) / models(metric)[i].usual));
/** Largest gap between this page and the engine on one fixed plan. */
function parity() {
  return Math.max(...METRICS.flatMap(metric => (DATA.squads[metric].parity || []).flatMap((want, i) => [plan('a'), plan('b', {share: .9, td: 5, tc: .3, rest: 1})].map((p, k) => {
    const x = dose(i, p, 14, metric), g = [6, 10]; if (k) { const w = models(metric)[i].week; x.forEach((_, d) => { x[d] = w[weekday(d)] * .9 * (d >= 9 ? .7 : 1); }); g.forEach(d => { if (d + 1 < 14) x[d + 1] = 0; }); g.forEach(d => { x[d] = lasts(R[i]) * 8; }); }
    return Math.abs(mean(path(metric, i, x, false)[14]) / want[k] - 1); }))), 0);
}
return {R, METRICS, N, PAST, mean, qs, sum, at, iso, weekday, models, index, plan, gameDays, dose, path, beyond, trained, compare, field, rank, below, quiet, parity};
})();
if (typeof module !== 'undefined') module.exports = Engine;
