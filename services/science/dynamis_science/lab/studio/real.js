// The admitted real studies on the Studio stage. Every number comes from real.py; this file only draws.
function RealStudies({post, show, esc, draw, work, active}) {
  const {ABOVE, BELOW, INK, GREY, RULE, Lines, tag, micro} = Kit;
  const api = (action, fields = {}) => post({do: 'real', action, ...fields});
  let list, study, data, one, view = 'together', person = '';
  const signed = v => (v > 0 ? '+' : '') + show(v), span = o => o.low === null ? 'not available' : show(o.low) + ' to ' + show(o.high);
  const heading = i => data.time ? 'Occasion ' + data.groups[i].label : data.groups[i].label;
  const options = (rows, on) => rows.map(([v, t]) => `<option value="${esc(v)}"${v === on ? ' selected' : ''}>${esc(t)}</option>`).join('');
  async function choose(key, which) { const next = list.find(s => s.key === key), got = await api('measure', {study: key, measure: which || next.measures[0].key}); if (study !== next) { person = ''; if (view === 'trial') view = 'together'; } study = next; data = got; }
  async function load() { list = (await api('studies')).studies; if (list.length) await choose(list[0].key); }
  function enter() { draw(); if (!study) work(load, true); }
  document.addEventListener('click', e => { const d = e.target.closest?.('button')?.dataset; if (!active() || !d) return;
    if (d.real) work(() => choose(d.real), true);
    else if (d.realPerson) { person = d.realPerson; view = 'together'; draw(); }
    else if (d.realView) { view = d.realView; if (view === 'trial' && !one) work(async () => { try { one = await api('trial'); } catch (x) { view = 'together'; throw x; } }, true); else draw(); document.querySelector(`[data-real-view="${view}"]`)?.focus({preventScroll: true}); }
  });
  document.addEventListener('change', e => { const t = e.target, f = t.dataset.realField; if (!active() || !f) return;
    if (f === 'measure') work(() => choose(study.key, t.value), true);
    else if (f === 'who') { person = t.value; draw(); }
    else { const c = one.trials, now = {person: one.person, activity: one.activity, [f]: t.value}, near = f === 'trial' ? {id: t.value} : c.find(x => x.person === now.person && x.activity === now.activity) || c.find(x => x[f] === t.value); work(async () => { one = await api('trial', {trial: near.id}); }, true); }
  });
  function panel() {
    const views = [['together', 'Together'], ['everyone', 'Everyone'], ...study.trials ? [['trial', 'One trial']] : []];
    const pick = (field, title, rows, on) => `<label><span>${title}</span><select data-real-field="${field}">${options(rows, on)}</select></label>`, unique = k => [...new Set(one.trials.map(t => t[k]))].sort().map(v => [v, v]);
    return `<h2>Study</h2><div class="plans">${list.map(s => `<button data-real="${s.key}" aria-pressed="${s === study}">${esc(s.title)}</button>`).join('')}</div>
      <div class="rule"><h2>View</h2><div class="plans">${views.map(([k, t]) => `<button data-real-view="${k}" aria-pressed="${k === view}">${t}</button>`).join('')}</div></div><div class="rule pulse-inputs">${view === 'trial' && one ?
        pick('person', 'Person', unique('person'), one.person) + pick('activity', 'Activity', unique('activity'), one.activity) + pick('trial', 'Trial', one.trials.filter(t => t.person === one.person && t.activity === one.activity).map(t => [t.id, 'Trial ' + t.number]), one.trial) :
        pick('measure', 'Measure', study.measures.map(m => [m.key, m.name]), data.measure) + (view === 'together' ? pick('who', 'Follow one person', [['', 'Nobody'], ...data.people.map(p => [p.name, p.name])], person) : '')}</div>`;
  }
  const source = () => `<details><summary>Source and limits</summary><p>${esc(study.attribution)}</p><ul>${study.limits.map(l => `<li>${esc(l)}</li>`).join('')}</ul></details><p class="fine">Measured data, read only.</p>`;
  function answer() {
    const e = data.effect, clear = e && e.low !== null && (e.low > 0 || e.high < 0), top = data.groups.at(-1);
    if (!e) return `<h1 class="h1b">${esc(top.label)} is highest</h1><div class="num pulse-number">${show(top.mean)}<small>${esc(data.unit.split(' ')[0])}</small></div><p>${data.unit.startsWith('×') ? 'Times body weight. ' : ''}Mean of ${top.n} persons, 95% interval ${span(top)}. Repeated trials are averaged within each person first.</p>`;
    return `<h1 class="h1b">${clear ? `${(data.unit === 's' ? ['Slower', 'Faster'] : ['Higher', 'Lower'])[e.mean > 0 ? 0 : 1]} ${esc(e.what)}` : 'No clear difference'}</h1><div class="num pulse-number">${signed(e.mean)}<small>${esc(data.unit)}</small></div><p>${data.difference ? 'After minus before priming' : 'Last minus first occasion'}. Mean of ${e.n} persons, 95% interval ${span(e)}.</p><p>There was no comparison group, so this does not show what caused it.</p>`;
  }
  function screen() {
    if (!study) return {say: list ? '<h1 class="big">No real studies here yet</h1><p>Studio looks in your private DynamisScience data folder and found no admitted study there.</p>' : '<h1 class="big">Real studies</h1><p>Opening the measured data…</p>', panel: ''};
    if (view === 'trial' && one) return trial();
    const say = `<p>${esc(study.label)}</p>${answer()}${data.notes.map(n => `<p>${esc(n)}</p>`).join('')}${source()}`, title = `${esc(data.name)} · ${esc(data.unit)}`;
    const table = {tables: [{title: 'Groups', head: [data.time ? 'Occasion' : 'Activity', 'Persons', 'Mean', 'Low 95%', 'High 95%'], rows: data.groups.map(g => [g.label, g.n, g.mean, g.low, g.high])}, {title: 'Persons', head: ['Person', ...data.groups.map((_, i) => heading(i))], rows: data.people.map(p => [p.name, ...p.values])}], checks: []};
    if (view === 'everyone') return {stage: true, say, panel: panel(), table, key: {t: title, n: data.time ? 'One card per person, first to last occasion. The large number is the last one.' : 'One card per person. The large number is the highest activity.'}, cards: data.people.map(p => {
      const seen = p.values.map((v, i) => [v, i]).filter(q => q[0] !== null), missing = p.values.map((v, i) => v === null ? heading(i) : '').filter(Boolean), foot = missing.length ? 'Missing: ' + missing.map(esc).join(', ') : 'Complete';
      if (!seen.length) return Kit.card({name: esc(p.name), foot: 'No usable values'});
      const [v, i] = data.time ? seen.at(-1) : seen.reduce((a, b) => b[0] > a[0] ? b : a), label = `${data.name} of ${p.name}`;
      return Kit.card({act: `data-real-person="${esc(p.name)}"`, name: esc(p.name), note: esc(heading(i)), value: data.difference ? signed(v) : show(v), unit: esc(data.unit), foot, plot: data.time ? micro.line({v: seen.map(q => q[0]), label, tint: INK[1], ...data.difference && {zero: 0}}) : micro.bars({v: p.values, label, tint: () => INK[1]})}); }).join('')};
    return {stage: true, say, panel: panel(), table, render: () => together(title)};
  }
  function stage({L, tags, hits, key, cam, balls = [], slices = []}) { const layer = document.getElementById('tags'); layer.innerHTML = tags.map(([html]) => '<div>' + html + '</div>').join(''); World.label(tags.map(([, p], i) => ({el: layer.children[i], at: () => p}))); World.scene({points: null, rods: [], balls, slices, threads: L.out, cam}); Kit.tell(key, hits); }
  function together(title) {
    const L = new Lines(), tags = [], hits = [], balls = [], g = data.groups, all = [...data.people.flatMap(p => p.values), ...g.flatMap(q => [q.low, q.high]), ...data.difference ? [0] : []].filter(v => v !== null), lo0 = Math.min(...all), hi0 = Math.max(...all), pad = (hi0 - lo0 || 1) * .07, lo = lo0 - pad, hi = hi0 + pad;
    const y = v => (v - lo) / (hi - lo) * 5.2, x = i => g.length < 2 ? 0 : -3.9 + 7.8 * i / (g.length - 1);
    Kit.sideAxis(L, tags, {lo, hi, y, x0: -4.8, x1: 4.8, z: 0, n: 5, text: show, title, base: data.difference ? 0 : undefined});
    data.people.forEach((p, k) => { const on = p.name === person, off = data.time ? 0 : (k / Math.max(1, data.people.length - 1) - .5) * .7 - .55, z = on ? .3 : -.1, tint = on ? BELOW : GREY; let run = [];
      p.values.forEach((v, i) => { if (v === null) { if (data.time && run.length > 1) L.add(run, tint, on ? .95 : .3, true); run = []; return; } const at = [x(i) + off, y(v), z]; run.push(at); balls.push([...at, on ? -.11 : -.06, ...tint, 1]); hits.push({at, html: `${esc(p.name)} · ${esc(heading(i))}<br><b>${show(v)}</b> ${esc(data.unit)}${p.trials[i] > 1 ? ` · mean of ${p.trials[i]} trials` : ''}`}); });
      if (data.time && run.length > 1) L.add(run, tint, on ? .95 : .3, true); });
    const mid = g.map((q, i) => q.mean === null ? null : [x(i) + (data.time ? 0 : .35), y(q.mean), .5]);
    g.forEach((q, i) => { tags.push([tag(esc(heading(i))), [x(i), -.36, 0]]); if (!mid[i]) return; balls.push([...mid[i], -.15, ...ABOVE, 1]); if (q.low !== null) L.add([[mid[i][0], y(q.low), .5], [mid[i][0], y(q.high), .5]], ABOVE, .95, true); hits.push({at: mid[i], html: `${esc(heading(i))}<br><b>${show(q.mean)}</b> ${esc(data.unit)} (95% ${span(q)}) · ${q.n} persons`}); });
    if (data.time && mid.every(Boolean)) L.add(mid, ABOVE, .95, true);
    stage({L, tags, hits, balls, cam: Kit.view([0, 3, 15], [0, 2.3, 0], {span: 12, high: 9, read: true}), key: {t: title, n: data.time ? 'Each thin line is one person. Point at a mark for its value.' : 'Each small mark is one person. Point at a mark for its value.', i: [[INK[1], 'Mean and 95% interval'], [Kit.MUTE, 'One person'], ...person ? [[INK[2], esc(person)]] : []]}});
  }
  function trial() {
    const n = one.plates.length, say = `<h1 class="h1b">${esc(one.person)}, ${esc(one.activity.toLowerCase())}, trial ${one.number}</h1><div class="num pulse-number">${show(one.relative)}<small>×</small></div><p>Times body weight. Highest vertical force, <b>${show(one.peak)} N</b> on all recorded plates together.</p>${one.partial ? '<p>Not all three plates were recorded, so the real peak can be higher.</p>' : ''}
      ${one.watch.map(w => `<div class="rule"><h2>Watch at the ${esc(w.place)}</h2>${micro.line({v: w.values, label: `Acceleration at the ${w.place}`, tint: INK[2]})}<p>Peak ${show(w.peak)} g in ${show(w.seconds)} s</p></div>`).join('')}${one.watch.length ? '<p>The watch and the plates ran on different clocks, so the two are not lined up.</p>' : ''}${source()}`;
    return {stage: true, say, panel: panel(), table: {tables: [{title: 'Plates', head: ['Plate', 'Peak (N)'], rows: one.plates.map(p => [p.plate, p.peak])}, {title: 'Watch', head: ['Place', 'Peak (g)', 'Seconds'], rows: one.watch.map(w => [w.place, w.peak, w.seconds])}], checks: []}, render() {
      const L = new Lines(), tags = [], hits = [], top = Math.max(...one.plates.map(p => p.peak), 1) * 1.06, y = v => Math.max(0, v) / top * 4.6, W = 9.6, x = i => -W / 2 + W * i / (World.M - 1), z = i => (n - 1) / 2 * 1.5 - i * 1.5, front = z(0) + .6, back = z(n - 1) - .6, tints = [ABOVE, BELOW, Kit.SOLID[3]];
      Kit.sideAxis(L, tags, {lo: 0, hi: top, y, x0: -W / 2, x1: W / 2, z: back, n: 5, text: show, title: 'Vertical force · N', base: 0});
      for (const t of Kit.nice(one.start, one.end, 6)) tags.push([tag(show(t)), [-W / 2 + W * (t - one.start) / (one.end - one.start), -.3, front]]); tags.push([tag('Seconds'), [0, -.8, front]]);
      const slices = one.plates.map((p, i) => { p.values.forEach((v, k) => { if (v !== null && v > 20) hits.push({at: [x(k), y(v), z(i)], html: `Plate ${esc(p.plate)} · ${show(one.start + (one.end - one.start) * (k + .5) / p.values.length)} s<br><b>${show(v)}</b> N`}); }); return {h: Float32Array.from(p.values, v => y(v ?? 0)), z: z(i), width: W, thick: .5, tint: tints[i % 3]}; });
      stage({L, tags, hits, slices, cam: Kit.view([3, 6, 15], [0, 1.9, 0], {span: 12.6, high: 8.4, read: true}), key: {t: 'Vertical force on each plate', n: `The loaded part of a ${show(one.seconds)} s recording. Each step shows its highest force.`, i: one.plates.map((p, i) => [INK[i % 3 + 1], 'Plate ' + esc(p.plate)])}});
    }};
  }
  return {enter, load, screen, title: () => study ? study.title + ' · measured data' : 'Real studies'};
}
