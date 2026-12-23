const race=s.race, windows=Object.keys(race.windows)
const formatTicks=n=>n==null?'Pending':n.toLocaleString()+' ticks'
function drawRace(label){
 const view=race.windows[label], companies=view.rows
 const ours=companies.find(x=>x.key===view.us), target=companies.find(x=>x.key===view.target)
 const threat=companies.find(x=>x.key===view.threat)
 $('periods').innerHTML=windows.map(w=>'<button aria-pressed="'+(w===label)+'">'+esc(w)+'</button>').join('')
 Array.from($('periods').children).forEach((b,i)=>b.onclick=()=>drawRace(windows[i]))
 const eta=target?.closing==null?'Pending':target.gap===0?'Tied':target.eta?formatTicks(target.eta):'No catch'
 $('raceStats').innerHTML=metric('Our NEV / tick',money(ours.rate),formatTicks(view.span)+' observed')+
 (target?metric('Closing / tick',money(target.closing),'Relative to '+esc(target.name))+
 metric('Time to tie',eta,'At unchanged rates')+
 metric('Pace to tie / tick',money(target.required),money(target.extra)+' more per tick needed'):
 metric('Position','#'+ours.rank,'No higher rank in feed'))
 $('threat').textContent=(threat?threat.name+' could catch us in '+formatTicks(threat.eta)+'. ':'')+
 'Epoch has '+formatTicks(race.remaining)+' left. Linear projections assume unchanged NEV growth.'
 const standard=(s.production.cases||[]).filter(x=>x.salvage&&!x.rotate&&x.grade===0.02)
 if(standard.length&&target?.extra!=null){
  const rates=standard.map(x=>x.delta.bom/s.production.ticks)
  const remainder=Math.max(0,target.extra-Math.min(...rates))
  $('contribution').textContent=label+' comparison · '+money(target.extra)+' additional NEV per tick needed to tie by epoch end. '+
    'At the lower standard 2% rate for the modeled period, '+money(remainder)+' per tick would still need to come from elsewhere. Landing delay and transport costs excluded.'
 }else $('contribution').textContent=''
 const hurdle=s.hurdles?.[label]
 const duration=hurdle?.scenarios[0]?.ticks?.toLocaleString()
 const netLabel=x=>x==null?'Insufficient time':money(Math.abs(x))+(x>0?' behind':x<0?' ahead':' tied')
 $('hurdles').innerHTML=hurdle?'<div class="two">'+line('Pace to pass '+esc(hurdle.target),money(hurdle.target_rate)+' / tick')+
  line('Projected at epoch end',netLabel(hurdle.residual),hurdle.residual>0?'warn':'up')+'</div>'+
  (duration?'<details class="line"><summary><b>Lunar scenarios</b><span></span><span></span><small>'+duration+' ticks</small><i>+</i></summary>'+
  '<small>Only if '+duration+' post-landing ticks remain. Assumes 2% grade, 500,000 t shared reserves, 75% salvage, material appraisal and the configured 26.2 t payload. Leaves at least 200 ticks for setup. Excludes mission cost. Each model replaces the other lunar estimate.</small>'+
  hurdle.scenarios.map(r=>line('One build opportunity per '+r.cadence+(r.cadence===1?' tick':' ticks'),netLabel(r.after))).join('')+'</details>':'<small>No matching lunar trial fits the remaining time and manifest.</small>'):''
 if(s.watch?.bids?.next_tick) $('hurdles').innerHTML+=line('Open tenders · '+s.watch.bids.offers.length,'Next release · '+s.watch.bids.next_tick)
 const repair=s.watch?.repair_audit
 if(repair) $('hurdles').innerHTML+='<small>Repair parts over equal '+repair.span+'-tick periods · '+mass(repair.before.parts_t)+' before → '+mass(repair.after.parts_t)+' after dodge supply began · '+(repair.before.missing+repair.after.missing)+' unpriced repairs · observed only</small>'
 if(s.audit?.matched) $('hurdles').innerHTML+='<small>Resupply · '+s.audit.matched+' matched closed flights started in '+s.audit.span+' ticks through '+s.audit.end+' · '+money(s.audit.recorded)+' in receipts vs '+money(s.audit.estimated)+' estimated · '+s.audit.excluded+' excluded</small>'
 const sampled=label==='Epoch'?race.windows[windows[1]]:view
 const pair=sampled&&target?[ours,target].map(r=>sampled.rows.find(e=>e.key===r.key)):[]
 $('drivers').innerHTML=pair.length&&pair.every(r=>r?.changes.nev!=null)?
   '<small class="tag">Observed changes over '+formatTicks(sampled.span)+'</small><div class="two space">'+pair.map(r=>{
     const c=r.changes
     return '<div><b>'+esc(r.name)+'</b>'+line('Infrastructure revenue / tick',money(c.infra==null?null:c.infra/sampled.span))+
       line('Off-Earth asset change / tick',money(c.physical==null?null:c.physical/sampled.span))+
       line('Net value change / tick',money(r.rate),r.rate<0?'warn':'up')+'</div>'
   }).join('')+'</div>':'<small>Collecting matched observations for a comparison of revenue and asset changes.</small>'
 const peak=Math.max(1,...companies.map(x=>Math.abs(x.rate||0)))
 function detail(r){
  const delta=(field,fmt)=>r.changes[field]==null?'': ' · Δ '+fmt(r.changes[field])
  const number=x=>x==null?'Pending':x.toLocaleString()
  return '<details class="line"><summary><span class="'+(r===ours?'up':'')+'">#'+r.rank+' '+esc(r.name)+'</span><span>'+money(r.nev)+'</span><b class="'+(r.rate<0?'warn':'up')+'">'+money(r.rate)+
   '<span class="pace" style="width:'+100*Math.abs(r.rate||0)/peak+'%"></span></b><span>'+(r===ours?'—':money(r.gap))+'</span><i>+</i></summary>'+
   '<div class="two space">'+line('Off-Earth assets',money(r.physical)+delta('physical',money))+
   line('Infrastructure revenue',money(r.infra)+delta('infra',money))+
   line('Belt extraction',mass(r.belt)+delta('belt',mass))+
   line('Contracts completed',number(r.contracts)+delta('contracts',number))+'</div>'+
   '<small>NEV gap '+money(r.gap)+' · Rank change '+(r.move??'pending')+' · '+esc(r.key)+'</small></details>'
 }
 const list=companies.filter(r=>r.rank<=5||r===ours||r===target||r===threat)
 $('leaders').innerHTML=list.map(detail).join('')
 $('allRanks').hidden=list.length===companies.length
 $('allRanks').textContent='Show all '+companies.length+' companies'
 $('allRanks').onclick=()=>{$('leaders').innerHTML=companies.map(detail).join('');$('allRanks').hidden=true}
}
drawRace('Epoch')
const review=f.review, proof=review.receipts
$('proof').innerHTML='<b class="warn">'+esc(review.message)+'</b>'+
 line('Latest refuel',proof.last_load?esc(proof.last_load)+' · '+proof.load_tick:'No receipt')+
 line('Accepted / rejected',(proof.accepted??'—')+' / '+(proof.rejected??'—'))+
 line('Mixture errors',proof.mix_errors??'—')+
 (proof.departure?line('Departure',esc(proof.departure)+' · '+proof.departure_tick):'')
$('options').innerHTML=review.choices?'<small class="space">'+review.first+' – '+review.last+' · '+mass(review.payload)+' payload · '+review.count+' tank-compatible options</small>'+
 review.choices.map(x=>line('Tick '+x.tick+' · '+x.hours+' h',mass(x.required)+' at departure')+
 '<small>Current requirement '+mass(x.target.lox)+' LOX / '+mass(x.target.lh2)+' LH₂'+
 (x.fit>review.first-3?' · tank fit from '+x.fit:'')+
 (x.short?' · Estimated deficit '+mass(Object.values(x.short).reduce((v,q)=>v+q,0)):'')+'</small>').join('')+
 '<small class="space warn">'+esc(review.warning|| (review.measured?'Inventory matched. Verify load sequence and mixture.':'No matching inventory. Fuel coverage unknown.'))+'</small>':'<small class="space">No search while the expedition is unverified or past departure.</small>'

const production=s.production
$('stage').textContent=production.actual.status
$('measured').innerHTML=metric('Matched units',production.units,'Lunar build receipts')+
 metric('Complete sets',production.sets,'Miner, refinery and factory')+
 metric('Incremental NEV',money(production.actual.net),'Matched appraisal interval')+
 metric('NEV / tick',money(production.actual.per_tick),'After control adjustment')
if(production.cases){
 const missing=production.missing,copy=production.copy
 $('experiment').innerHTML='<p class="warn">Starter shortfall before salvage · '+mass(missing.structural_parts)+' of parts and '+mass(missing.avionics)+' of avionics.</p>'+
 '<p class="sub space">Each additional set uses '+mass(copy.structural_parts)+' of parts and '+mass(copy.avionics)+' of avionics. Compare '+production.ticks+' modeled ticks after landing against an identical mine without expansion. Transport costs are excluded.</p>'+
 '<div class="row"><h2>Modeled replication</h2><nav id="policies"><button>Standard</button><button>Rotate miner</button></nav></div><div id="cases"></div>'
 function policy(rotate){
  const cases=production.cases.filter(x=>x.rotate===rotate&&x.salvage)
  const buttons=[...$('policies').children]
  buttons.forEach((b,i)=>{b.setAttribute('aria-pressed',!!i===rotate);b.onclick=()=>policy(!!i)})
  const noSalvage=production.cases.find(x=>!x.salvage)
  $('cases').innerHTML='<small class="space">No salvage · '+noSalvage.copies+' sets in the standard 2% case. With salvage, ranges cover day and night starts.</small>'+
   [...new Set(cases.map(x=>x.grade))].map(grade=>{
    const both=cases.filter(x=>x.grade===grade)
    const range=values=>{const lo=Math.min(...values),hi=Math.max(...values);return lo===hi?money(lo):money(lo)+' to '+money(hi)}
    const count=both.map(x=>x.copies).sort((a,b)=>a-b)
    return '<details class="line"><summary><span>'+ +(grade*100).toFixed(2)+'% rare</span><span>'+[...new Set(count)].join('–')+' sets</span><b class="up">'+range(both.map(x=>x.delta.bom/production.ticks))+'</b><small>NEV / tick</small><i>+</i></summary>'+
     both.map(x=>'<p>'+(x.phase?'Night':'Day')+' start · first set '+(x.first?'at tick +'+x.first:'not reached')+' · '+x.copies+' sets</p><small>Incremental NEV over the run · zero credit '+money(x.delta.zero)+' · materials '+money(x.delta.bom)+' · import '+money(x.delta.import)+'</small>').join('')+'</details>'
   }).join('')+'<small class="space">Rates assume material appraisal, full stage salvage and sustained deposits. No flight costs included.</small>'
 }
 policy(false)
}

const watch=s.watch, pulse=watch.pulse, vessel=pulse?.ship
$('pulseTime').textContent=pulse?'Stream tick '+pulse.tick+' · '+pulse.span+' ticks sampled':'Stream unavailable'
$('shipPulse').innerHTML=metric('Lunar ship health',vessel?.health==null?'Unknown':Math.round(1000*vessel.health)/10+'%',vessel?.bus_temp_k==null?'Temperature pending':vessel.bus_temp_k+' K')+
 metric('Fuel aboard',mass(vessel?.fuel_t),'Combined propellant')+
 metric('Compute / tick',money(pulse?.compute),'Reported gross revenue')+
 metric('Power / tick',money(pulse?.power),'Reported gross revenue')
$('priorities').textContent=watch.reasons.join(' · ')||'No current alerts'
$('upkeep').innerHTML=watch.maintenance.map(h=>'<div><b>'+esc(h.node.replace('_',' ').toUpperCase())+'</b>'+
 line('Below repair threshold',h.due)+line('Parts after repair reserve',mass(h.gap),h.gap<0?'warn':'up')+
 line('Estimated coverage',formatTicks(h.runway))+
 '<small>'+(h.pulse?h.pulse.impaired+' of '+h.pulse.seen+' revenue stations reporting faults or low power. '+esc(h.pulse.examples.join(', ')):'Station pulse pending')+'</small></div>').join('')
$('cargoTest').hidden=!watch.loads.length
$('cargoRows').innerHTML='<small>Each row shows the minimum burn in 150 ticks, before waiting losses. The gap assumes no depot transfer. Day and night tests use a 2% rare grade over 410 ticks.</small>'+
 watch.loads.map(r=>line(esc(r.name)+' · '+mass(r.payload),r.minimum==null?'No window':mass(r.minimum)+' required')+
 '<small>Ship deficit '+mass(r.ship_gap)+' · '+r.count+' tank-compatible options · '+mass(r.cargo.structural_parts)+' parts / '+mass(r.cargo.avionics)+' avionics / '+mass(r.cargo.silicon||0)+' silicon</small>'+
 (r.staging?'<small>Oxygen from empty depot · '+mass(r.staging.oxygen)+' · '+r.staging.stores+' lifts with 1 t tolerance · '+mass(r.staging.headroom)+' nominal margin</small><small>Final supply · '+mass(r.staging.hydrogen)+' hydrogen · '+r.staging.supply_lifts+' lifts by mass from empty · '+mass(r.staging.dry_credit)+' existing dry stock needed for one lift</small>':'')+
 '<small>Sets at full, 90% and 75% salvage (day / night) · '+['1','0.9','0.75'].map(k=>r.copies[k].join(' / ')).join(' · ')+'</small>').join('')+
 '<p>Other co-located rockets observed · '+(vessel?pulse.other_rockets:'unknown')+'. Fuel composition, usable depot inventory and actual salvage remain unconfirmed.</p>'

if(s.research){
 const r=s.research
 $('upkeep').insertAdjacentHTML('afterend','<details id="research" class="line"><summary><b>Resupply study</b><span>$0 approved</span><span>Offline</span><small>Estimates</small><i>+</i></summary>'+
 (r.options.map(h=>'<h2 class="space">'+esc(h.node.replace('_',' ').toUpperCase())+'</h2>'+
 line('Required / maximum parts per tick',mass(h.best.fabrication_per_tick)+' / '+mass(h.capacity))+
 line('Potential savings per tick',money(h.savings_per_tick))+
 line('Savings under stress',money(h.stress_per_tick),h.stress_per_tick<0?'warn':'up')+
 line('Best savings with no modeled stress loss',money(h.conservative_savings))+
 '<small>Modeled cargo · '+mass(h.best.cargo.metals)+' metal · '+mass(h.best.cargo.silicon)+' silicon · '+mass(h.best.cargo.structural_parts)+' parts</small>').join('')||'<p>Waiting for aligned inventory and cost observations.</p>')+
 '<p>'+esc(r.reason)+'</p><small>Flat spot prices and average lift costs. Stress assumes 75% salvage and half fabrication output. No orders issued.</small></details>')
}

if(f.phase==='Active plan'){
 const notice=document.createElement('p')
 notice.className='warn space'
 notice.textContent=f.name+' is active in local configuration. This monitor has no spending authority. Check the independent controller before assuming a hold.'
 $('priorities').after(notice)
}

if(s.research?.orbital){
 const o=s.research.orbital
 const rows=o.hubs.map(h=>{
  const plan=h.full, impact=h.full_plan_stress.after_upkeep
  const parts=h.market.recipes.find(r=>r.recipe==='fabricate_parts')
  return '<h2 class="space">'+esc(h.node.replace('_',' ').toUpperCase())+'</h2>'+
    line('Additional solar banks / yards',plan.banks+' / '+plan.yards)+
    line('Build ticks at modeled capacity',plan.elapsed)+
    line('Full credit after 40 ticks of upkeep',money(impact['100']))+
    line('Half credit · same expansion',money(impact['50']),impact['50']<0?'warn':'up')+
    line('Zero credit · same expansion',money(impact['0']),'warn')+
    line('Preferred at half credit · banks / yards',h.half.banks+' / '+h.half.yards)+
    line('Metals offered · local buy orders',mass(h.market.asks_t)+' · '+h.market.bids)+
    (parts?line('Parts batches from spare stock',parts.local_batches):'')+
    line('Recipes with positive quoted margin',h.market.recipes.filter(r=>r.best).length)
 }).join('')
 $('upkeep').insertAdjacentHTML('afterend','<details class="line" id="orbitalStudy"><summary><b>Orbital expansion</b><span>Tick '+o.tick+'</span><span>Offline</span><small>Hold</small><i>+</i></summary>'+
 (o.holds?.length?'<p class="warn">'+esc(o.holds.join(' · '))+'</p>':'')+rows+
 '<p>One-time estimated NEV changes. Actual appraisal and additional operating income are unverified. Market quotes do not guarantee fills.</p></details>')
}
if(s.research?.solar){
 const model=s.research.solar, depot=model.preferred_depot
 $('upkeep').insertAdjacentHTML('afterend','<details class="line" id="solarStudy"><summary><b>Solar &amp; fuel</b><span>Tick '+model.tick+'</span><span>Offline</span><small>Hold</small><i>+</i></summary>'+
 '<p>Modeled cash through epoch end · '+formatTicks(model.remaining)+' remaining. No orders or spending.</p>'+
 '<div id="solarMode"><button>Nominal</button> <button>Stress</button></div><div id="solarFarms"></div><div id="solarFuel"></div></details>')
 function compareSolar(stress){
  Array.from($('solarMode').children).forEach((b,i)=>{
   b.setAttribute('aria-pressed',String(i===Number(stress)))
   b.onclick=()=>compareSolar(Boolean(i))
  })
  $('solarFarms').innerHTML=(stress?'<p>Demand −20% · new output −25%</p>':'')+model.farms.map(f=>{
   const rig=f.best, net=rig?.[stress?'stress_net':'net']
   return line(esc(f.node.toUpperCase().replaceAll('_',' ')),rig?money(net):'No fit',net<0?'warn':'')+
    (rig?line(mass(rig.mass)+' · '+rig.tankers+' tankers',money(rig.capex)+' setup'):'')+
    '<p class="warn">'+esc(f.blocks.join(' · ')||'Requires review')+'</p>'
  }).join('')
 }
 compareSolar(false)
 $('solarFuel').innerHTML=(depot?'<h3>40-tick depot trial</h3>'+
  line('Ice → usable propellant',mass(depot.initial_ice)+' → '+mass(depot.usable))+
  line('Maximum delivered ice price before setup',money(depot.max_delivered_ice_price)+'/t')+
  line('Ice limit with setup over 10 batches',money(depot.ten_batch_ice_limit)+'/t')+
  line('Earth ice margin before setup',money(depot.earth_ice_margin))+
  line('Depot setup',money(depot.capital)):'<p>Depot failed screening</p>')+
  line('Contracted power revenue credited',money(model.commercial.credited_income))+
  '<h3>Solar yard potential · assumes a seed yard</h3>'+
  Object.entries(model.replication).map(([node,r])=>line(esc(node.replaceAll('_',' ')),r.blocked||((r.units-1)+' copies'))).join('')+
  line('Dyson swarm materials at spot prices',money(model.swarm[0].materials_proxy))+
  '<p>Yard copies require station space. Ice grades and cooling losses are assumptions.</p>'
}else if(s.research?.solar_error){
 $('upkeep').insertAdjacentHTML('afterend','<p class="warn">Solar study unavailable. Check feed alignment and market calibration.</p>')
}
if(s.research?.ice){
 const study=s.research.ice, sample=study.site, route=study.routes[1]
 const trials=study.existing.map(row=>{
  const plan=row.plan
  return line(esc(row.node.toUpperCase().replaceAll('_',' '))+' · banks / yards',plan.banks+' / '+plan.yards)+
   line('Half credit after 40 ticks',money(row.sensitivity['50']))+
   line('Zero credit',money(row.sensitivity['0']),'warn')
 }).join('')
 $('upkeep').insertAdjacentHTML('afterend','<details class="line" id="iceReview"><summary><b>Malapert ice</b><span>Tick '+study.tick+'</span><span>Offline</span><small>Hold</small><i>+</i></summary>'+
  line('Direct ice assay · raw reading',study.direct?study.direct.raw_ice+' at tick '+study.direct.tick:'Pending')+
  line('Survey proxy · raw reading',study.survey?study.survey.raw_ice+' at '+study.survey.distance_deg+'° distance':'Pending')+
  line('Live site units',sample.units??'Pending')+
  (sample.recovery?line('Wrecks / live factory units',(sample.recovery.wrecks??'?')+' / '+(sample.recovery.factories??'?'))+
   line('Startup sunlight screen',sample.recovery.startup_light?'Pass':'Hold')+
   (sample.recovery.local_build_blocked?'<p class="warn">Local factory build blocked. Verify factory availability, parts and sunlight.</p>':'')+
   sample.recovery.thermal.map(f=>line('Thermal fault since '+f.since,f.temp==null?'Pending':f.temp.toFixed(1)+' K','warn')).join(''):'')+
  line('Reported water ice',mass(sample.ice))+
  line('Net ice change per tick',mass(sample.net_ice_rate))+
  '<p>Inventory changes include transfers and processing. Extraction yield is unverified.</p>'+
  line('Delivery ceiling per tonne',money(study.ceiling))+
  (route.hold?'<p class="warn">'+esc(route.hold)+'</p>':
   line('Dedicated trip per tonne',money(route.per_t))+
   line('Spare payload per tonne',money(route.shared_per_t)))+
  '<p>27 t ice · assumed yield factor 0.18 · no confirmed return flight</p>'+
  '<h3>Existing assemblies only</h3>'+trials+
  '<p>Hypothetical expansion. Check station policy and appraisal before building.</p></details>')
}
if(s.research?.repair_power){
 const power=s.research.repair_power
 const kwh=x=>x==null?'Unknown':Number(x.toFixed(2))+' kWh'
 const info='<h3>Repair energy · tick '+power.tick+'</h3>'+
  line('Wrecked factory battery',kwh(power.battery))+
  line('Shortfall against previous repair request',kwh(power.deficit),power.deficit>0?'warn':'')+
  line('Packed kits at site',power.kits??'Unknown')+
  line('Public utility listings · all types',power.listings??'Unknown')+
  '<p>Receipt 135850 required 15 kWh. Grid availability and repair eligibility at zero health remain unverified.</p>'
 const icePanel=$('iceReview')
 if(icePanel) icePanel.querySelector('summary').insertAdjacentHTML('afterend',info)
 else $('upkeep').insertAdjacentHTML('afterend',info)
}
if(s.research?.chase){
 const c=s.research.chase
 const modes={independent:'Independent',shared:'Shared capacity',stress:'Shared stress'}
 $('upkeep').insertAdjacentHTML('afterend','<details class="line" id="secondPlace"><summary><b>Second place</b><span>Tick '+c.tick+'</span><span>'+money(c.gap)+'</span><small>Gap</small><i>+</i></summary>'+
  '<p>Compare asteroid scenarios against '+esc(c.target)+' at observed growth rates. Each row is a separate simulation.</p>'+
  '<div id="chasePeriod"><button>Recent</button> <button>Longer window</button></div><div id="chaseOut"></div></details>')
 function drawChase(label){
  const w=c.rates[label]
  Array.from($('chasePeriod').children).forEach((button,i)=>{
   const key=i?'baseline':'recent'
   button.setAttribute('aria-pressed',String(key===label))
   button.onclick=()=>drawChase(key)
  })
  const expired=Object.values(c.scenarios).some(p=>p.expired)
  $('chaseOut').innerHTML=line('Sample window · '+esc(w.coverage),formatTicks(w.span))+
   line('Our growth / tick',money(w.us))+line('Rival growth / tick',money(w.rival))+
   line('Rival physical asset change / tick',money(w.physical))+
   line('Rival belt extraction / tick',mass(w.belt))+
   line('Total pace needed to pass / tick',money(w.required))+
   line('Projected gap at current rates',money(w.gap))+
   (expired?'<p class="warn">Departure windows have passed. Historical comparisons only.</p>':'')+
   (c.candidate?line('Best direct seed · '+esc(c.candidate.site.replaceAll('_',' ')),'Tick '+c.candidate.depart)+
    line('Direct seed cost · net NEV change',money(c.candidate.cost)+' · '+money(c.candidate.delta.materials))+
    line('Zero appraisal on copies',money(c.candidate.delta.zero)):'')+
   '<h3>Projected finish by build capacity</h3>'+
   Object.entries(c.scenarios).map(([name,p])=>{
    const gap=w.after[name].shortfall
    const title=modes[name]||esc(name.replace('independent_x','Independent ×'))
    return line(title+' · '+p.count+' sites',money(Math.abs(gap))+(gap>0?' behind':gap<0?' ahead':' tied'),gap>0?'warn':'')+
     line('Modeled cost · net NEV change',money(p.cost)+' · '+money(p.delta))
   }).join('')+
   '<p>Material appraisal assumed. Higher build rates and asteroid reserves are unverified. No spending authorized.</p>'
 }
 drawChase('recent')
}
if(s.research?.swarm){
 const a=s.research.swarm, b=a.batch, obs=a.asteroid
 const margin=(v)=>money(Math.abs(v))+(v>0?' behind':v<0?' ahead':' tied')
 $('upkeep').insertAdjacentHTML('afterend','<details class="line" id="swarmReview"><summary><b>Swarm review</b><span>Tick '+a.tick+'</span><span>'+a.workers.length+'/3 checks</span><small>Hold</small><i>+</i></summary>'+
  (a.issues.length?'<p class="warn">'+esc(a.issues.join(' · '))+'</p>':'')+
  line('Ledger through tick',a.ledger_tick??'Unknown')+
  line('Power needed from sender for repair',a.beam?+a.beam.source_kwh.toFixed(2)+' kWh':'Unknown')+
  line('Confirmed asteroid build receipts',obs?.accepted_receipts??'Unknown')+
  line('Isolated asteroid appraisals',obs?.measured_appraisals??'Unknown')+
  (b?'<h3>Smaller final batches · '+b.count+' sites</h3>'+
   line('First modeled departure',b.first)+line('Modeled commitment',money(b.cost))+
   line('Net gain at material value',money(b.materials))+
   line('Change from original batch sizes',money(b.uplift))+
   line('Zero appraisal on copies',money(b.zero),'warn')+
   line('Finish at recent pace',margin(b.shortfall.recent))+
   line('Finish at longer pace',margin(b.shortfall.baseline))+
   '<p>Assumes eight builds per site per tick. Replaces the independent ×8 scenario. No verified grid supplier or deployment approval.</p>':
   '<p>Waiting for a matching trajectory and standings sample.</p>')+'</details>')
}else if(s.research?.swarm_error){
 $('upkeep').insertAdjacentHTML('afterend','<p class="warn">Swarm review unavailable. Check input freshness and the watcher log.</p>')
}
