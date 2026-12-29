// A study on the existing Studio stage. All scientific results come from the Lab.
function PulseStudy({post, show, esc, tell, draw, work, active}) {
  const {ABOVE, BELOW, INK, GREY, RULE, Lines, tag, micro} = Kit;
  const api = (action, fields = {}) => post({do: 'pulse', action, ...fields});
  const views = {forecast:'Force forecast', state:'Latent state', force:'Force samples', velocity:'Velocity samples',
                 pulse:'Simulated pulse', plans:'Scenarios', trial:'Crossover', evidence:'Evidence'};
  let run, history = [], view = 'forecast', assisted = false, pending = false, replay = '';
  async function review(agent = true) {
    const preview = await api(agent ? 'propose' : 'preview', {request:{}});
    history = (await api('history')).runs;
    run = preview; assisted = agent; replay = ''; view = 'forecast';
  }
  function enter() {
    if (run) draw();
    else { draw(); work(() => review(false), true); }
  }
  async function change(action, value) {
    if (action === 'open') {
      run = await api('open', {digest:value}); assisted = false; replay = '';
    } else if (action === 'freeze') {
      run = await api('freeze', {request:run.request, preview:run.preview, review:run.review});
      history = (await api('history')).runs;
      tell('Frozen as ' + run.digest.slice(0,12));
    } else if (action === 'replay') {
      const check = await api('replay', {digest:run.digest});
      replay = (check.matches ? 'Numbers match.' : 'Numbers differ.') + (check.same_code ? ' Same code.' : ' Code has changed.');
      tell(replay);
    } else {
      run = await api('preview', {request:{...run.request, ...value}});
      assisted = false; replay = '';
    }
    if (!run.request.velocity && view === 'velocity') view = 'state';
  }
  function update(action, value) {
    if (pending) return;
    work(async () => {
      pending = true;
      try { await change(action, value); }
      finally { pending = false; }
    }, true);
  }
  document.addEventListener('click', e => {
    if (!active() || pending) return;
    const b = e.target.closest('button');
    if (!b || b.disabled) return;
    if (b.dataset.pulseView) { view = b.dataset.pulseView; draw(); document.querySelector('[data-pulse-view="'+view+'"]')?.focus({preventScroll:true}); }
    if (b.dataset.pulseAction) update(b.dataset.pulseAction);
  });
  document.addEventListener('change', e => {
    const t = e.target, field = t.dataset.pulseField;
    if (!active() || !field) return;
    if (field === 'run') { if (t.value) update('open', t.value); return; }
    if (!t.checkValidity()) { t.reportValidity(); return; }
    if (field === 'impulse_cap' && !t.value) return update('preview', {impulse_cap:null, triple_stress:false});
    update('preview', {[field]:field === 'person' ? t.value : t.type === 'checkbox' ? t.checked : +t.value});
  });
  function controls() {
    const q = run.request;
    const range = (key, title, lo, hi) => `<label><span>${title} <small class="hint">${q[key]}</small></span>
      <input type="range" aria-label="${title}" min="${lo}" max="${hi}" value="${q[key]}" data-pulse-field="${key}"></label>`;
    return `<h2>Study</h2><div class="plans">${Object.entries(views).filter(([k]) => k !== 'velocity' || q.velocity).map(([k,v]) =>
      `<button data-pulse-view="${k}" aria-pressed="${k===view}">${v}</button>`).join('')}</div>
      <div class="rule pulse-inputs">
      <label><span>Synthetic participant</span><select data-pulse-field="person">${Object.keys(run.result.protocol.allocation).map(id =>
        `<option ${id === (q.person || 'P00') ? 'selected' : ''}>${esc(id)}</option>`).join('')}</select></label>
      <label><input type="checkbox" data-pulse-field="sensitivity" ${q.sensitivity?'checked':''}> Check correlation sensitivity</label>${range('cutoff','As of day',2,28)}
      <label><input type="checkbox" data-pulse-field="velocity" ${q.velocity?'checked':''}> Include velocity</label>
      ${range('budget','Pulse limit',1,6)}
      <label><span>Optional 95th percentile cap (N·s)</span><input type="number" step="any" min="0.001" max="100000" data-pulse-field="impulse_cap" value="${q.impulse_cap ?? ''}"></label>
      ${q.impulse_cap ? `<label><input type="checkbox" data-pulse-field="triple_stress" ${q.triple_stress?'checked':''}> Stress peak SD up to 3× (synthetic)</label>` : ''}
      <details><summary>Simulation seed</summary><input aria-label="Simulation seed" type="number" min="1" max="1000000" required value="${q.seed}" data-pulse-field="seed"></details></div>`;
  }
  function actions() {
    return `<div class="rule">${run.digest ? `<h2>Frozen · ${esc(run.digest.slice(0,12))}</h2>
        <button class="quiet" data-pulse-action="replay">Replay</button> · <button class="quiet" data-export=".zip" data-digest="${esc(run.digest)}">Export ZIP</button>
        <p>${replay || 'Changing any input creates a new preview.'}</p>` :
        `<button class="go" data-pulse-action="freeze">${assisted?'Approve and freeze':'Freeze study'}</button>`}
      ${history.length ? `<label><span>Frozen studies</span><select data-pulse-field="run" aria-label="Frozen studies"><option value="">Reopen…</option>${history.map(h=>`<option value="${esc(h.digest)}" ${h.digest===run.digest?'selected':''}>v${h.version} · ${esc(h.digest.slice(0,10))}</option>`).join('')}</select></label>`:''}</div>`;
  }
  document.addEventListener('input', e => {
    if (e.target.type === 'range' && e.target.dataset.pulseField) e.target.closest('label').querySelector('.hint').value=e.target.value;
  });
  function screen() {
    if (!run) return {say:'<h1 class="big">Synthetic twin study</h1><p>Preview the model with synthetic observations.</p><button class="go" data-at="pulse">Load study</button>',panel:''};
    const {state:s, scenarios:c, trial:t, protocol:p} = run.result, f = s.forecast.force;
    const records = s.history, samples = records.map(h=>h.sample), force = samples.filter(a=>a.modality==='force');
    const step = run.request.cutoff, profiles = Object.entries(t.fit.people);
    let title, value, unit, note, key, chart, rows, head, extra = '';
    const span = o => show(o.low)+' to '+show(o.high);
    if (view === 'forecast') {
      title = 'Peak force on day '+(step+1); value = f.mean; unit = 'N';
      note = `The 95% prediction interval is <b>${span(f)} N</b>. It includes measurement noise.`;
      key = 'Next-day peak force · N';
      rows = [['Peak force','N',f.mean,f.low,f.high],['Velocity','m/s',s.forecast.velocity.mean,s.forecast.velocity.low,s.forecast.velocity.high]];
      head = ['Prediction','Unit','Mean','Low 95%','High 95%'];
      chart = () => distribution(f, key);
      extra = `<div class="rule"><h2>Observed force · N</h2>${micro.line({v:force.map(r=>r.value),label:'Synthetic force samples',tint:INK[1]})}<p>${force.length} force samples · ${records.length-force.length} velocity samples</p></div>`;
    } else if (view === 'state') {
      title = 'Latent state on day '+step; value = s.latent.mean; unit = 'SD';
      note = '95% interval '+span(s.latent)+'. This is an estimated state, not a readiness score.';
      key = 'Filtered state · SD';
      head = ['Event day','Known day','Channel','Prior','Filtered','Low 95%','High 95%','Residual (SD)'];
      rows = records.map(h=>[h.sample.event,h.sample.known,h.sample.modality,h.prior.mean,h.filtered.mean,h.filtered.low,h.filtered.high,h.standardized_residual]);
      chart = () => series([...records.map(h=>[h.sample.event,h.filtered.mean,h.filtered.low,h.filtered.high]),[step,s.latent.mean,s.latent.low,s.latent.high]],key,'Day','95% interval',true);
    } else if (view === 'force' || view === 'velocity') {
      const a = samples.filter(r=>r.modality===view), last = a.at(-1);
      title = 'Last observed '+view; value = last.value; unit = last.unit;
      note = `Measured on synthetic day ${show(last.event)} and available on day ${show(last.known)}. Only data known by day ${step} enter the model.`;
      key = views[view]+' · '+unit;
      head = ['Event day','Known day','Observed', 'Unit','Revision'];
      rows = a.map(r=>[r.event,r.known,r.value,r.unit,r.revision]);
      chart = () => series(a.map(r=>[r.event,r.value]),key,'Day');
    } else if (view === 'pulse') {
      title = 'Impulse per pulse'; value = c.pulse.impulse_ns; unit = 'N·s';
      note = 'A simulated half-sine lasting 200 ms at the forecast mean. Its area gives the signed impulse.';
      head = ['Seconds','Force (N)']; rows = c.pulse.seconds.map((x,i)=>[x,c.pulse.newtons[i]]);
      chart = () => series(rows,'Simulated vertical force · N','Seconds','',false,true);
    } else if (view === 'plans') {
      title = 'Lower tail for '+c.max_tail_count+(c.max_tail_count===1?' pulse':' pulses');
      value = c.confirmation.lower_tail_ns; unit = 'N·s';
      note = `Mean of the lowest 10% on ${c.confirmation.draws} fresh draws. Assumed correlation ${show(c.correlation)}. No training recommendation.`;
      if (c.fixed_design_sensitivity) extra = `<p>Exact lowest-decile mean without a cap · ${c.max_tail_count} ×</p>` +
        c.fixed_design_sensitivity.map(d => `<p>ρ ${show(d.correlation)} · ${show(d.lower_tail_ns)} N·s</p>`).join('');
      if (c.robust) {
        title = 'Robust lower tail · ' + c.robust.count + (c.robust.count===1?' pulse':' pulses');
        value = c.robust.confirmation.lower_tail_ns;
        note = `Independent confirmation at correlation 1. The ${show(c.robust.cap_ns)} N·s cap applies to the modelled 95th percentile across correlations 0 to 1. Larger impulses remain possible.`;
        note += c.robust.sd_range_n ? ' ' + c.robust.interpretation : ' Fixed nominal SD only. Triple noise can violate this cap.';
        extra += c.robust.options.map(o => `<p>${o.count} × · 95th percentile ${show(o.upper95_ns)} N·s · ${o.feasible?'feasible':'over cap'}</p>`).join('');
      }
      head = ['Pulses','Mean (N·s)','Lowest 10% mean (N·s)','MCSE (N·s)','Pareto','Draws'];
      rows = c.designs.map(d=>[d.repetitions,d.mean_ns,d.lower_tail_ns,d.mcse_ns,d.pareto,d.draws]);
      if (c.robust) {
        head = ['Pulses','Worst upper 95th (N·s)','Worst lowest 10% mean (N·s)','Feasible','Selected'];
        rows = c.robust.options.map(o=>[o.count,o.upper95_ns,o.worst_lower_tail_ns,o.feasible,o.count===c.robust.count]);
      }
      if (c.robust?.sd_range_n) {
        head.push('Nominal 95th (N·s)', 'Nominal feasible', 'Maximum exceedance fraction');
        rows.forEach((row,i) => {
          const o = c.robust.options[i];
          row.push(o.nominal_upper95_ns, o.nominal_feasible, o.max_exceedance);
        });
      }
      chart = () => series(rows.map(r=>r.slice(0,3)),c.robust?'Worst case · N·s':'Simulated impulse · N·s','Pulses','Lowest 10% mean',true);
    } else if (view === 'trial') {
      title = 'B minus A'; value = t.fit.posterior_mean; unit = 'N';
      note = `Posterior SD ${show(t.fit.posterior_sd)} N. A separate randomized crossover with ${profiles.length} synthetic participants and ${p.washout_days} days of washout. Assumes no carryover or period effect.`;
      head = ['Participant','Assigned','Actual','First (N)','Second (N)','Observed Δ','Posterior Δ','Posterior SD'];
      rows = t.conduct.map(([id,plan,actual,a,b])=>[id,plan,actual,a,b,t.fit.people[id].observed,t.fit.people[id].mean,t.fit.people[id].sd]);
      chart = () => series(profiles.map(([id,r],i)=>[i+1,r.mean,r.observed]),'Paired difference · N','Participant','Observed',true);
    } else {
      title = 'Study evidence'; value = records.length; unit = 'samples';
      note = run.digest ? 'Frozen evidence. Replay checks the recorded inputs against the current engine.' : 'Unsaved preview. Freeze to preserve the inputs, protocol and results together.';
      head = ['Record','Value']; rows = [['Origin',run.origin],['Status',run.status],['Model',s.model],['Channels',s.channels.join(', ')],['Cutoff',step],['Participant',run.request.person || 'P00'],['Observation seed',run.request.seed + Number((run.request.person || 'P00').slice(1))*1000010],['Scenario seed',c.seed],['Uncapped confirmation seed',c.confirmation_seed],...(c.robust?[['Cap confirmation seed',c.robust.confirmation_seed],['Cap model',c.robust.interpretation]]:[]),['Protocol',p.version],['Method',p.method],['Policy',p.policy],['Allocation seed',p.assignment_seed],['Outcome seed',t.seed],['Code',run.environment.code],['Provider',run.environment.dynamis_stats.source_sha256],['Result',run.digest || 'Preview']];
      extra = run.limits.map(l=>'<p>'+esc(l.message)+'</p>').join('');
    }
    const say = `<h1 class="h1b">${esc(title)}</h1><div class="num pulse-number">${show(value)}<small>${unit}</small></div>
      <p>${note}</p>${actions()}${extra}<p>${assisted && !run.digest?'Assistant preview · Review the inputs before saving.':'Synthetic · Exploratory'}</p>`;
    const table = {tables:[{title,head,rows}],checks:[]};
    if (!chart) return {say,panel:controls(),cards:rows.map(([name,v])=>Kit.card({name:esc(name),foot:esc(v)})).join(''),table};
    return {stage:true,say,panel:controls(),render:chart,table};
  }
  function stage({slices=[],balls=[],rods=[],L,tags,hits,key,cam}) {
    const layer = document.getElementById('tags');
    layer.innerHTML = tags.map(([html])=>'<div>'+html+'</div>').join('');
    World.label(tags.map(([,p],i)=>({el:layer.children[i],at:()=>p})));
    World.scene({points:null, slices, balls, rods, threads:L.out, cam});
    Kit.tell(key,hits);
  }
  function distribution(f, title) {
    const L = new Lines(), tags = [], hits = [], balls = [], slices = [];
    const sigma = Math.sqrt(f.variance), x = v => (v-f.mean)/sigma*1.5;
    const height = v => 4.2*Math.exp(-.5*((v-f.mean)/sigma)**2);
    const M = World.M || 128;
    const h = Float32Array.from({length:M},(_,i)=>height(f.mean+(i/(M-1)*7-3.5)*sigma));
    slices.push({h,z:0,width:10.5,thick:1.15,tint:ABOVE});
    for (const [label,v] of [['Low',f.low],['Mean',f.mean],['High',f.high]]) {
      const pos = [x(v),height(v),.65];
      L.add([[pos[0],0,.65],pos],RULE,.88,true);
      balls.push([...pos,-.105,...BELOW,1]);
      tags.push([tag('<b>'+show(v)+'</b>','over'),[pos[0],pos[1]+.42,.65]]);
      hits.push({at:pos,html:label+' · '+show(v)+' N'});
    }
    L.add([[-5.25,0,.7],[5.25,0,.7]], RULE,.6,true);
    tags.push([tag('Peak force · N'),[0,-.70,.7]]);
    stage({L,tags,hits,balls,slices,key:{t:title,n:'Height shows predictive density. Markers show the mean and central 95% interval.'},
           cam:Kit.view([2,5.8,15],[0,2,0],{span:12.6,high:8,read:true})});
  }
  function series(data,title,axis,compare='',zero=false,solid=false) {
    const L = new Lines(), tags = [], hits = [], balls = [], rods = [], slices = [];
    const vals = data.flatMap(r=>r.slice(1));
    if (zero || solid) vals.push(0);
    const bottom = Math.min(...vals), top = Math.max(...vals), pad = (top-bottom || 1)*.08;
    const lo = solid ? 0 : bottom-pad, hi = top+pad;
    const y = v => (v-lo)/(hi-lo)*5.2, x = t => data.length===1 ? 0 : -4.5+9*(t-data[0][0])/(data.at(-1)[0]-data[0][0]);
    Kit.sideAxis(L,tags,{lo,hi,y,x0:-4.5,x1:4.5,z:0,n:5,text:show,title,base:0});
    const paired = data[0].length===3, interval = data[0].length===4;
    const skip = Math.max(1, Math.ceil((data.length-1)/5));
    data.forEach(([t,v,a,b],i)=>{
      const pos = [x(t),y(v),.1];
      if (!solid) balls.push([...pos,-(paired ? .12 : .085),...ABOVE,1]);
      if (i%skip===0) tags.push([tag(show(t)),[x(t),-.34,0]]);
      hits.push({at:pos,html:axis+' '+show(t)+' · '+show(v)+(interval?' (95% '+show(a)+' to '+show(b)+')':'')});
      if (interval) L.add([[x(t),y(a),0],[x(t),y(b),0]],ABOVE,.45);
      if (paired) {
        const alt = [x(t),y(a),.1];
        L.add([pos,alt],RULE,.9,true);
        balls.push([...alt,-.095,...BELOW,1]);
        hits.push({at:alt,html:axis+' '+show(t)+' · '+compare+' '+show(a)});
      }
    });
    tags.push([tag(axis),[0,-.9,0]]);
    if (solid) {
      const M = World.M || 128;
      const h = Float32Array.from({length:M},(_,i)=>y(data[Math.round(i*(data.length-1)/(M-1))][1]));
      slices.push({h,z:0,width:9,thick:.5,tint:ABOVE});
    } else if (!paired) {
      L.add(data.map(([t,v])=>[x(t),y(v),.05]),ABOVE,.9);
      if (interval) for (const k of [2,3]) L.add(data.map(r=>[x(r[0]),y(r[k]),0]),ABOVE,.45);
    }
    const labels = paired ? [[INK[1],view==='plans'?(run.result.scenarios.robust?'Upper 95th percentile':'Mean'):'Posterior mean'],[INK[2],compare]] : [];
    stage({L,tags,hits,balls,rods,slices,key:{t:title,n:interval?'Mean and pointwise 95% interval':'Point at a mark for its value.',i:labels},
           cam:Kit.view([0,3,15],[0,2.3,0],{span:12,high:9,read:true})});
  }
  return {enter,review,screen,person:()=>run?.request.person || 'P00'};
}
