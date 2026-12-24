if(s.research?.architecture){
 const w=s.research.architecture, d=w.diagnosis, words=x=>esc(String(x??'unknown').replaceAll('_',' '))
 const signed=n=>(n>0?'+':'')+money(n)
 const names=[...new Set((w.rows||[]).map(r=>r.case))]
 $('replication').insertAdjacentHTML('beforebegin','<section class="space" id="architecture"><div class="row"><h2>Replication decision</h2><b class="'+(w.decision==='recommend for review'?'up':'warn')+'">'+esc(w.decision||'No report')+'</b></div>'+
 (w.stale.length?'<p class="warn">Stale report, shown as hold · '+esc(w.stale.join(' · '))+'</p>':'')+
 '<p>'+esc(w.reason||w.note)+'</p>'+
 '<div class="metrics">'+metric('Working machines',w.units.active??'Unknown',(w.units.wrecked??'?')+' wrecked · tick '+(w.evidence_tick??'unknown'))+
 metric('Constraint',words(d.constraint),words(d.status))+
 metric('Switch threshold',w.baseline?.toLocaleString()??'Unknown','Units · unchanged')+
 metric('Model',words(w.verdict??'No report'),w.reported?'Report tick '+w.reported:'')+'</div>'+
 w.missions.map(m=>line(esc(m.mission)+' · landed '+(m.landed??'unknown'),m.units.active+' working · '+m.units.wrecked+' wrecked · '+m.builds+' built')).join('')+
 (w.unattributed.active+w.unattributed.unknown?line('No mission on record',w.unattributed.active+w.unattributed.unknown):'')+
 w.issues.map(i=>'<small class="warn">'+esc(i.code)+' · '+esc(i.detail)+'</small>').join('')+
 '<p>Next free measurement · '+esc(d.next_measurement)+'</p>'+
 (names.length?'<details><summary><b>Paired policies against '+w.baseline.toLocaleString()+' units</b><span></span><span></span><small>Offline</small><i>+</i></summary>'+
 names.map(n=>{const rows=w.rows.filter(r=>r.case===n);return '<h3>'+esc(n)+'</h3>'+line('Baseline ending NEV',money(rows[0].baseline_nev))+
  rows.map(r=>line(r.policy==='adaptive'?'Re-evaluate on each change':r.policy.toLocaleString()+' units',signed(r.difference),r.difference<0?'warn':r.difference>0?'up':'')).join('')}).join('')+
 '<small>Projected differences, not results. The historical benchmark assumes 3,000,000 t of ore.</small></details>':'')+'</section>')
}else if(s.research?.architecture_error){
 $('replication').insertAdjacentHTML('beforebegin','<p class="warn">Replication analysis unavailable. Monitoring continues.</p>')
}
