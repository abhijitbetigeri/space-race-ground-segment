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
