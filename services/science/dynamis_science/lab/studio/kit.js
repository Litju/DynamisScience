// The chart kit every screen shares: colours, axes, camera, the line that says what a chart is, and what appears when you point at it. Reasons: docs/lab/design.md
const Kit = (() => {
const root = document.documentElement, css = n => getComputedStyle(root).getPropertyValue(n).trim(), light = c => c <= .04045 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4, linear = n => [1, 3, 5].map(i => light(parseInt(css(n).slice(i, i + 2), 16) / 255));
/** Colours live in style.css only. INK is for the page, SOLID the same colours in linear light for the stage. */
const NAMES = ['--ink', '--c1', '--c2', '--c3', '--c4'], INK = NAMES.map(n => `var(${n})`), SOLID = NAMES.map(() => [0, 0, 0]), GREY = [0, 0, 0], RULE = [0, 0, 0], ABOVE = SOLID[1], BELOW = SOLID[2];
const paint = () => { NAMES.forEach((n, i) => Object.assign(SOLID[i], linear(n))); Object.assign(GREY, linear('--mute')); Object.assign(RULE, linear('--rule')); }; paint();
const lamp = on => { root.classList.toggle('dark', on); paint(); World.tone?.(on ? 'dark' : 'light'); const b = document.getElementById('lamp'); b.setAttribute('aria-pressed', on); b.textContent = on ? 'Lights up' : 'Lights down'; try { localStorage.lamp = on ? 1 : ''; } catch { } };
const night = () => { try { return localStorage.lamp !== ''; } catch { return true; } };

const nice = (lo, hi, n = 6) => { const raw = (hi - lo) / n || 1, p = 10 ** Math.floor(Math.log10(raw)), s = [1, 2, 5, 10].map(k => k * p).find(k => k >= raw * .999), o = []; for (let v = Math.ceil(lo / s - 1e-9) * s; v <= hi + 1e-9 * s; v += s) o.push(+v.toPrecision(9)); return o; };
class Lines { constructor() { this.p = []; this.c = []; } add(pts, rgb, a = .5, solid = false) { const n = pts.length - 1; for (let i = 0; i < n; i++) for (const j of [i, i + 1]) { this.p.push(...pts[j], solid ? 0 : j / n); this.c.push(...rgb, a); } return this; } get out() { return {pos: new Float32Array(this.p), tint: new Float32Array(this.c)}; } }
const tag = (t, cls = '') => `<span class="tag-axis ${cls}">${t}</span>`;
/** A scale up the side: fine rules across, a number at each, and what is measured above them. */
function sideAxis(L, tags, {lo, hi, y, x0, x1, z, text, title, n = 4, base}) { for (const v of nice(lo, hi, n)) { L.add([[x0, y(v), z], [x1, y(v), z]], RULE, v === base ? .85 : .2, true); tags.push([tag(text(v), 'side'), [x0 - .15, y(v), z]]); } if (title) tags.push([tag(`<b>${title}</b>`, 'over'), [x0 - .1, y(hi) + .3, z]]); }

const narrow = () => innerWidth < 820, sides = home => { const w = innerWidth; return [narrow() ? .04 : home ? .37 : (Math.min(384, w * .29) + 44) / w, narrow() ? .96 : 1 - (w <= 1180 ? 268 : 306) / w]; };

const M = World.M || 128, mean = v => v.reduce((a, b) => a + b, 0) / v.length;
/** Smoothed density of simulated results on [lo, hi]; every slice of a chart shares one scale, so equal areas mean equal chance. */
function density(v, lo, hi) { const o = new Float32Array(M), s = Math.sqrt(mean(v.map(x => x * x)) - mean(v) ** 2) || (hi - lo) / 90, w = Math.max(1.06 * s * v.length ** -.2 * 1.25, (hi - lo) / 90), step = (hi - lo) / (M - 1); for (const x of v) { const c = (x - lo) / step, r = Math.ceil(3 * w / step); for (let i = Math.max(0, Math.floor(c - r)); i <= Math.min(M - 1, c + r); i++) o[i] += Math.exp(-.5 * ((i - c) * step / w) ** 2); } const k = 1 / (v.length * w * 2.5066); return o.map(y => y * k); }
const fitTo = (rows, tall) => { const top = Math.max(...rows.map(r => Math.max(...r))) || 1; return rows.map(r => r.map(y => Math.max(0, y / top * tall - .012))); };
/** A value axis on the floor in front of the slices, with fine rules running back under them. */
function floorAxis(L, tags, {lo, hi, wide, front, back, text, title, zero}) { const X = v => (v - lo) / (hi - lo) * wide - wide / 2; for (const v of nice(lo, hi, narrow() ? 4 : 7)) { L.add([[X(v), .012, front], [X(v), .012, back]], RULE, v === zero ? .85 : .16, true); tags.push([`<span class="tag-axis">${v === zero ? `<b>${text(v)}</b>` : text(v)}</span>`, [X(v), -.05, front + .62]]); } if (title) tags.push([`<span class="tag-axis"><b>${title}</b></span>`, [0, -.05, front + 1.75]]); return X; }
// one menu for every screen. Statistics and experiments need the engine, the rest need a squad.
const PLACES = [['home','Questions'],['sheet','Data Studio'],['stats','Statistics'],['models','Models & Digital Twins'],
  ['trials','Experiments'],['plan','Scenario Lab'],['sim','Simulation Lab'],['canvas','Research Canvas'],['records','Evidence'],['link','Connect']];
const ENGINE = ['localPlan','localSim','sheet','stats','models','trials','canvas','records'];
let was = 0; const bar = document.getElementById('rail');
function marker() { const b = bar.querySelector('[aria-current=true]'), i = bar.firstChild; if (!b) return; const to = `translateX(${b.offsetLeft}px)`; i.style.width = b.offsetWidth + 'px'; i.style.transform = was === 0 ? to : `translateX(${was}px)`; if (was !== b.offsetLeft) requestAnimationFrame(() => { i.style.transform = to; }); was = b.offsetLeft; b.scrollIntoView({inline: 'center', block: 'nearest'}); }
const rail = (at, squad, engine) => { const places = engine ? PLACES.map(([k,t])=>[squad?k:({plan:'localPlan',sim:'localSim'})[k]||k,t]) : [['home','Questions'],['twin','Digital twins'],['plan','Scenario Lab'],['sim','Simulation Lab'],['link','Connect']];
  at = ({localPlan:squad?'plan':at,localSim:squad?'sim':at,match:'plan',season:'sim',twin:engine ? 'models' : 'twin'})[at] || at;
  const visible = places.filter(([k]) => k === 'home' || (ENGINE.includes(k) ? engine : squad));
  const items = [...bar.querySelectorAll('button')];
  // A late model or ledger response must not detach the next focused destination.
  if (items.length === visible.length && items.every((button,i) =>
      button.dataset.go === visible[i][0] && button.textContent === visible[i][1])) {
    for (const button of items) button.setAttribute('aria-current', String(button.dataset.go === at));
  } else {
    bar.innerHTML = '<i></i>' + visible.map(([k,t]) => '<button data-go="'+k+'" aria-current="'+(k === at)+'">'+t+'</button>').join('');
  }
  marker();
};
bar.addEventListener('keydown', event => { if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return; const items = [...bar.querySelectorAll('button')], step = event.key === 'ArrowRight' ? 1 : -1; event.preventDefault(); items[event.key === 'Home' ? 0 : event.key === 'End' ? items.length - 1 : (items.indexOf(document.activeElement) + step + items.length) % items.length]?.focus(); });
/** Stand far enough back for `span` world units to fit between the words and the controls. `read`: a long lens from straight ahead, so rules stay parallel and values can be read off. */
const view = (eye, at, {span = 12, high = 7, read = false, home = false, upper = false, ...more} = {}) => { if (narrow()) { span *= 1.22; upper = false; } const fov = read ? .13 : .42, half = Math.tan(fov / 2), [a, b] = sides(home), way = eye.map((v, i) => v - at[i]), len = Math.hypot(...way), D = Math.max(span / ((b - a) * 2 * half * innerWidth / innerHeight), high / ((narrow() ? .5 : upper ? Math.min(.36, .55 - 175 / innerHeight) : .68) * 2 * half)); return {eye: at.map((v, i) => v + way[i] / len * D), at, fov, shift: [a + b - 1, narrow() ? .44 : upper ? .4 : -.05], focus: D, blur: read ? .1 : .4, ...more}; };

// what the chart shows, always in the same place; and the value under the pointer
document.body.insertAdjacentHTML('beforeend', '<div id="key"></div><div id="hint" hidden></div>'); const key = document.getElementById('key'), hint = document.getElementById('hint'); let hits = [];
/** k = {t: what is drawn, n: how to read it, i: [[colour, meaning, 'line' or nothing]]}, points = [{at: point or [from, to], html}]. */
function tell(k, points = []) { hits = points; hint.hidden = true; key.hidden = !k; key.innerHTML = k ? `<h2>${k.t}</h2>${k.n ? `<p>${k.n}</p>` : ''}${k.i?.length ? `<ul>${k.i.map(([c, t, how = '']) => `<li class="${how}" style="--k:${c}">${t}</li>`).join('')}</ul>` : ''}` : ''; }
const away = (p, a, b) => { const x = b[0] - a[0], y = b[1] - a[1], u = Math.max(0, Math.min(1, ((p[0] - a[0]) * x + (p[1] - a[1]) * y) / (x * x + y * y || 1))); return Math.hypot(p[0] - a[0] - u * x, p[1] - a[1] - u * y); };
function point(e) { let best = null, gap = 30; if (World.ok && e.target.id === 'gl') for (const h of hits) { const [a, b] = Array.isArray(h.at[0]) ? h.at : [h.at, h.at], g = away([e.clientX, e.clientY], World.project(a), World.project(b)); if (g < gap) { gap = g; best = h; } } hint.hidden = !best; if (best) { if (hint.innerHTML !== best.html) hint.innerHTML = best.html; hint.style.transform = `translate(${Math.min(innerWidth - 250, e.clientX + 16)}px,${Math.max(8, e.clientY - hint.offsetHeight - 12)}px)`; } }
addEventListener('pointermove', point); addEventListener('pointerdown', point);
// micro plots: one shape without a scale. The number beside it says how much; the shape only says how it went. A band is always "normal for this one".
const W = 220, H = 44, plain = t => String(t).replace(/<[^>]*>/g, '').replace(/["&<>]/g, c => '&#' + c.charCodeAt(0) + ';'), svg = (body, label, h = H) => `<svg class="micro" viewBox="0 0 ${W} ${h}" role="img" aria-label="${plain(label)}">${body}</svg>`;
const up = (lo, hi, h = H) => v => h - 4 - (v - lo) / (hi - lo || 1) * (h - 8), path = p => p.map(([x, y], i) => (i ? 'L' : 'M') + x.toFixed(1) + ' ' + y.toFixed(1)).join('');
const micro = {
  /** A course over time. band = [low, high] that is normal; low/high = the uncertainty at every point. The y range is the line's own, with the band inside it. */
  line({v, band, low, high, zero, tint = INK[0], label}) { const all = [...v, ...band || [], ...low || [], ...high || [], ...zero === undefined ? [] : [zero]], y = up(Math.min(...all), Math.max(...all)), x = i => v.length < 2 ? W - 6 : 4 + i * (W - 10) / (v.length - 1), p = v.map((q, i) => [x(i), y(q)]);
    return svg((band ? `<rect class="band" x="0" width="${W}" y="${y(band[1]).toFixed(1)}" height="${(y(band[0]) - y(band[1])).toFixed(1)}" rx="3"/>` : '') + (low ? `<path class="fan" style="--k:${tint}" d="${path([...high.map((q, i) => [x(i), y(q)]), ...low.map((q, i) => [x(i), y(q)]).reverse()])}Z"/>` : '') + (zero === undefined ? '' : `<path class="mid" d="M0 ${y(zero).toFixed(1)}H${W}"/>`) + `<path class="run" pathLength="1" style="--k:${tint}" d="${path(p)}"/><circle style="--k:${tint}" cx="${p.at(-1)[0].toFixed(1)}" cy="${p.at(-1)[1].toFixed(1)}" r="3.4"/>`, label); },
  /** Amounts, always from zero. mark = the usual amount. A missing amount leaves a gap. */
  bars({v, tint = () => 'var(--mute)', mark, label, h = H, top = Math.max(...v.map(q => q || 0), mark || 0)}) { top ||= 1; const step = W / v.length, w = Math.min(40, step * .72); return svg(v.map((q, i) => q === null ? '' : `<rect class="bar" style="--k:${tint(q, i)};--i:${i}" x="${((i + .5) * step - w / 2).toFixed(1)}" width="${w.toFixed(1)}" y="${(h - Math.max(1, q / top * (h - 2))).toFixed(1)}" height="${Math.max(1, q / top * (h - 2)).toFixed(1)}" rx="${Math.min(2, w / 3).toFixed(1)}"/>`).join('') + (mark ? `<path class="mid" d="M0 ${(h - mark / top * (h - 2)).toFixed(1)}H${W}"/>` : ''), label, h); },
  /** One dot per person on a common line from left to right; dots that would touch are stacked. zero = no difference. */
  dots({v, tint = () => 'var(--mute)', zero, label}) { const all = zero === undefined ? v : [...v, zero], lo = Math.min(...all), hi = Math.max(...all), x = q => 6 + (q - lo) / (hi - lo || 1) * (W - 12), set = []; for (const [q, i] of v.map((q, i) => [q, i]).sort((a, b) => a[0] - b[0])) { const X = x(q); let k = 0; while (set.some(s => s.k === k && Math.abs(s.X - X) < 8.4)) k++; set.push({X, k, i, q}); } const deep = Math.max(1, ...set.map(s => s.k)), gap = Math.min(8.4, (H - 10) / deep);
    return svg((zero === undefined ? '' : `<path class="mid" d="M${x(zero).toFixed(1)} 0V${H}"/>`) + set.map(s => `<circle class="dot" style="--k:${tint(s.q, s.i)};--i:${s.i}" cx="${s.X.toFixed(1)}" cy="${(H - 5 - s.k * gap).toFixed(1)}" r="3.8"/>`).join(''), label); },
  /** A middle and its interval for each of several groups, all on one scale. zero = no difference. */
  spans({v, low, high, zero, tint = () => INK[1], label}) { const at = zero === undefined ? [] : [zero], y = up(Math.min(...low.map((q, i) => q ?? v[i]), ...at), Math.max(...high.map((q, i) => q ?? v[i]), ...at)), step = W / v.length; return svg((at.length ? `<path class="mid" d="M0 ${y(zero).toFixed(1)}H${W}"/>` : '') + v.map((q, i) => { const X = ((i + .5) * step).toFixed(1); return (low[i] === null ? '' : `<path class="reach" style="--k:${tint(q, i)}" d="M${X} ${y(low[i]).toFixed(1)}V${y(high[i]).toFixed(1)}"/>`) + `<circle class="dot" style="--k:${tint(q, i)};--i:${i}" cx="${X}" cy="${y(q).toFixed(1)}" r="${Math.min(3.8, step * .36).toFixed(1)}"/>`; }).join(''), label); }};
/** A card answers one question: what, how much, how it went, and one line on what to make of it. With `act` it opens the full chart. */
const card = ({act, name, note = '', value, unit = '', side = '', plot = '', foot = '', on}) => `<${act ? 'button' : 'div'} class="card${on ? ' on' : ''}" ${act || ''}><span class="top"><b>${name}</b><small>${note}</small></span>${value === undefined ? '' : `<span class="val"><b>${value}<small>${unit}</small></b><em>${side}</em></span>`}${plot}<span class="foot">${foot}</span></${act ? 'button' : 'div'}>`;
return {density, fitTo, floorAxis, rail, marker, micro, card, INK, SOLID, GREY, RULE, ABOVE, BELOW, MUTE: 'var(--mute)', paint, lamp, night, nice, Lines, tag, sideAxis, narrow, sides, view, tell};
})();
