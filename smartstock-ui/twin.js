const esc=v=>String(v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[c])
const n=x=>x==null?'—':x.toLocaleString('fr-FR',{maximumFractionDigits:2})
const pct=x=>x==null?'Sans demande':n(x)+' %'
const signed=x=>x>0?'+'+n(x):n(x)
const opts=(a,v)=>a.map(([k,t])=>`<option value="${k}" ${k==v?'selected':''}>${esc(t)}</option>`).join('')
const strategies={FIRST_FIT:'First Fit',MAX_AVAILABLE:'Max Available',SMARTSTOCK:'SmartStock'}
const presets=['Activité normale','Pic de demande','Indisponibilité','Crise combinée']
const diagnostic={PEAK:'Le volume demandé peut dépasser les réserves accessibles.',OUTAGE:'La fermeture limite les sites capables de servir une ligne complète.',SHORTAGE:'Le stock disponible peut être insuffisant pour certaines lignes.',FRAGMENTATION:'Des unités réparties entre plusieurs sites peuvent rester inutilisables pour une ligne.',STABLE:'Aucun refus significatif identifié dans ce scénario.'}
const reasons={BALANCE:'Arbitrer entre stock restant et équilibre du réseau.',AVAILABILITY:'Tester un ordre de sélection différent pour les sites éligibles.',BUFFER:'Créer une réserve supplémentaire pour les produits exposés.',DIVERT:'Répartir les arrivages entre les sites accessibles.'}
const field=(name,title,value,min,max)=>`<label>${title}<input name="${name}" type="number" min="${min}" max="${max}" value="${value}" required></label>`
const button=(id,label,style='secondary')=>`<button type="button" class="${style}" data-tw="${id}">${label}</button>`
const end=r=>r.days.at(-1)
const warehouse='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"><path d="M2 21V8L12 3l10 5v13H2ZM6 21V11h12v10M6 15h12M6 18h12"/></svg>'
export function openTwin(host,brand){
  if(!host.root.querySelector('#twcss')){
    const link=document.createElement('link')
    link.id='twcss';link.rel='stylesheet';link.href=new URL('./twin.css',import.meta.url).href
    host.root.append(link)
  }
  host.view.innerHTML=`<div class="shell"><aside>${brand}<div><div class="eyebrow">Logistics Intelligence</div><button class="nav switch" data-action="stock">◇ SmartStock</button><div class="nav">◉ Digital Twin</div></div><div class="footer">Simulation isolée</div></aside>
    <main class="twin"><header><div><div class="eyebrow">Logistics Intelligence</div><h1>Digital Twin</h1></div><div class="row"><select aria-label="Source" id="source"><option value="inventory">Inventory · lecture seule</option><option value="synthetic">Jeu synthétique</option></select>${button('capture','Actualiser')}</div></header>
    <div id="origin"></div><div id="status" role="status"></div><div id="setup"></div><div id="output"></div></main></div>`
  const main=host.view.querySelector('main'), $=sel=>main.querySelector(sel)
  const status=text=>$('#status').textContent=text
  let s,comparison,q,run,advice,day=1,selected,timer,extra=[],busy=false
  const siteName=id=>esc(s.sites.find(w=>w.id===id).name)
  const stop=()=>{clearInterval(timer);timer=null}
  const demand=()=>comparison.strategies.find(r=>r.strategy===q.strategy)
  const setup=()=>{
    $('#origin').textContent=(s.synthetic?'Données synthétiques':'Données Inventory')+' · capture du '+new Date(s.captured).toLocaleString('fr-FR')+' · aucune écriture métier'
    const sites=s.sites.map(w=>[w.id,w.name]),products=Object.entries(s.products).map(([k,v])=>[k,s.source==="inventory"?host.products.find(p=>p.product_id===+k)?.name||v:v])
    s.products=Object.fromEntries(products)
    $('#setup').innerHTML=`<form class="panel stack" id="config">
      <div class="tw-fields"><label>Scénario<select name="preset">${opts(presets.map((x,i)=>[i,x]),3)}</select></label>
      <label>Stratégie<select name="strategy">${opts(Object.entries(strategies),'SMARTSTOCK')}</select></label>
      ${field('horizon','Jours',10,1,30)}${field('change','Variation (%)',100,-100,400)}
      <button class="primary">Lancer la simulation</button></div>
      <details><summary>Produits, pannes et livraisons</summary>
      <fieldset><legend>Produits simulés</legend>${products.map(([id,name])=>`<label><input type="checkbox" name="products" value="${id}" checked>${esc(name)}</label>`).join('')}</fieldset>
      <fieldset><legend>Sites temporairement indisponibles</legend>${sites.map(([id,name],i)=>`<label><input type="checkbox" name="closed" value="${id}" ${i===Math.min(1,sites.length-1)?'checked':''}>${esc(name)}</label>`).join('')}</fieldset>
      <div class="tw-advanced">${field('start','Début (jour)',3,1,30)}${field('duration','Durée (jours)',3,0,30)}${field('daily','Demandes / jour',15,0,200)}${field('seed','Graine',42,0,2147483647)}
      <label>Site livré<select name="site">${opts(sites)}</select></label><label>Produit livré<select name="product">${opts(products)}</select></label>${field('units','Unités / livraison',0,0,1000)}${field('delivery','Premier jour',1,1,30)}${field('interval','Intervalle (0 = unique)',0,0,30)}</div>
      <small>La hausse s’applique aux demandes par jour. Une panne masque le stock sans le détruire. Toute livraison excédentaire ou bloquée est refusée.</small></details>
      <div class="row spread"><span id="scenarioHint"></span>${button('reset','Réinitialiser')}</div></form>`
    extra=[]
    hint()
  }
  const hint=()=>{
    const f=$('#config').elements
    const names=[...main.querySelectorAll('[name=closed]:checked')].map(x=>siteName(+x.value))
    $('#scenarioHint').innerHTML=names.length&&+f.duration.value?names.join(', ')+' · indisponibilité de J'+f.start.valueAsNumber+' à J'+Math.min(+f.horizon.value,+f.start.value+Number(f.duration.value)-1):'Tous les centres accessibles'
    if(extra.length)$('#scenarioHint').innerHTML+=' · '+deliveryText(extra)
  }
  const deliveryText=drops=>drops.map(d=>`J${d.day} · ${siteName(d.site)} +${d.units} ${esc(s.products[d.product])}`).join(' / ')
  function read(){
    const form=new FormData($('#config')),v=k=>+form.get(k)
    const args={snapshot:s.snapshot,strategy:form.get('strategy'),products:form.getAll('products').map(Number),closed:form.getAll('closed').map(Number),drops:[],budget:100}
    for(const k of ['horizon','change','start','duration','seed','daily'])args[k]=v(k)
    if(!args.products.length)throw Error('Choisissez au moins un produit.')
    if(v('units')&&v('delivery')>args.horizon)throw Error('Livraison hors horizon.')
    if(v('units'))for(let d=v('delivery');d<=args.horizon;d+=v('interval')||31)args.drops.push({action:'DELIVER',site:v('site'),product:v('product'),day:d,units:v('units')})
    args.drops.push(...extra)
    return args
  }
  async function task(text,fn){
    if(busy)return
    busy=true;stop();status(text);main.setAttribute('aria-busy','true')
    main.querySelectorAll('input,button,select').forEach(el=>el.disabled=true)
    try{await fn();status('')}
    catch(e){status(({422:'Paramètres incompatibles. Vérifiez les produits, dates et la limite de 6 000 demandes.',404:'Capture expirée. Actualisez la source.',429:'Deux calculs sont déjà en cours.'})[e.status]||'Service indisponible. Réessayez ou actualisez la capture.')}
    finally{busy=false;main.removeAttribute('aria-busy');main.querySelectorAll('input,button,select').forEach(el=>el.disabled=false)}
  }
  async function capture(){
    $('#output').replaceChildren();$('#setup').replaceChildren();$('#origin').textContent=''
    await task('Lecture du stock…',async()=>{
      s=await host.request('twin/snapshot?source='+$('#source').value)
      setup()
    })
    if($('#config'))simulate()
  }
  function simulate(){
    let args
    try{args=read()}catch(e){status(e.message);return}
    task('Simulation Java des trois stratégies…',async()=>{
      comparison=await host.request('twin/compare',args)
      q=args;advice=null;selected=s.sites[0].id
      show(demand(),'Scénario testé',Math.min(q.horizon,q.closed.length&&q.duration?q.start:1))
    })
  }
  function show(result,title,start){
    stop();run=result;day=start
    $('#output').innerHTML=`<div class="stack"><div id="kpi"></div>
      <article class="panel stack"><div class="row spread"><div><div class="eyebrow">${title} · ${strategies[run.strategy]}</div><h2>Flux du réseau</h2></div>
      <div class="row">${button('first','Début')}${button('play','Lecture','primary')}${button('pause','Pause')}</div></div>
      <div class="row"><b id="day"></b><input type="range" aria-label="Jour simulé" min="0" max="${q.horizon}" value="${day}" id="time"><small>J${q.horizon}</small></div>
      <div id="map"></div><div class="keys">${['Opérationnel','Stock critique','Rupture','Indisponible'].map((l,i)=>`<span class="state${i}">● ${l}</span>`).join('')}</div>
      <div id="share"></div><div id="site"></div></article><div id="charts" class="grid two"></div><div id="events"></div>
      <article class="panel stack"><h2>Comparaison à J${q.horizon}</h2><p>Référence sans panne ni variation de demande. Les trois stratégies partagent les mêmes événements perturbés.</p><div id="comparison"></div></article>
      <article class="panel stack advisor"><div class="row spread"><h2>✧ AI Advisor</h2><small>Propositions vérifiées en simulation</small></div>
      <form class="row" id="advice">${field('budget','Budget supplémentaire en unités',q.budget,0,1000)}<button class="primary">Analyser et proposer des solutions</button></form>
      <div id="solutions" aria-live="polite"></div></article></div>`
    draw();compare();solutions()
  }
  function initial(){
    return {day:0,requests:0,filled:0,refused:0,rate:null,ruptures:0,crossings:0,wanted:0,served:0,missing:0,received:0,lost:0,today:{requests:0,filled:0,served:0},
      nodes:s.sites.map(w=>{
        const cells=q.products.map(product=>{
          const x=s.stock.find(c=>c.product===product&&c.site===w.id)||{product,physical:0,reserved:0,free:0}
          return {...x,critical:x.free<=x.physical*s.threshold,served:0,received:0}
        })
        return {id:w.id,flow:0,used:w.used,utilization:100*w.used/w.capacity,free:cells.reduce((v,c)=>v+c.free,0),cells}
      })}
  }
  function draw(){
    const d=day?run.days[day-1]:initial(),nodes=d.nodes
    $('#day').textContent=day?'Jour '+day:'Initial'
    $('#time').value=day
    const active=nodes.filter(w=>!w.offline).length
    $('#kpi').innerHTML='<div class="grid four">'+[['Satisfaction',pct(d.rate)],['Demandes refusées',n(d.refused)],['Passages à zéro',d.ruptures],['Centres actifs',active+' / '+nodes.length]].map(([label,v])=>`<div class="panel"><small>${label}</small><b class="value">${v}</b></div>`).join('')+'</div>'
    const height=nodes.length*70
    $('#map').innerHTML=`<div class="flowmap"><div class="hub"><div class="eyebrow">Demandes du jour</div><strong>${n(d.today.requests)}</strong><div>${d.today.filled} servies</div><small>${d.today.served} unités allouées</small></div>
    <svg class="links" style="height:${height}px" viewBox="0 0 200 ${height}" preserveAspectRatio="none" aria-hidden="true">${nodes.map((w,i)=>`<path class="${w.flow?'live':''}" d="M0 ${height/2} C90 ${height/2},100 ${i*70+35},200 ${i*70+35}"/>`).join('')}</svg>
    <div>${nodes.map(w=>{
      const state=w.offline?3:w.cells.some(c=>!c.free)?2:w.cells.some(c=>c.critical)?1:0
      return `<button class="node state${state}" data-tw="site${w.id}" aria-pressed="${selected===w.id}">${warehouse}<span>${siteName(w.id)}<small>${['Opérationnel','Stock critique','Rupture produit','Indisponible'][state]} · ${w.free} ${w.offline?'bloquées':'disponibles'}</small></span><b>${w.flow} u.</b></button>`
    }).join('')}</div></div>`
    $('#share').innerHTML='<small>Répartition des unités servies ce jour</small><div class="shares">'+nodes.map(w=>`<span title="${siteName(w.id)} · ${w.flow}" style="width:${100*w.flow/(d.today.served||1)}%">${w.flow>0.1*d.today.served?Math.round(100*w.flow/d.today.served)+' %':''}</span>`).join('')+'</div><small>La couleur signale le produit le plus exposé. Les quantités libres sont cumulées sur la sélection.</small>'
    const w=nodes.find(x=>x.id===selected)
    $('#site').innerHTML=`<div class="row spread"><h3>${siteName(w.id)}</h3><small>Occupation totale · ${w.used} / ${s.sites.find(x=>x.id===w.id).capacity} (${pct(w.utilization)})</small></div>
    ${table(['Produit','Physique','Réservé','Libre','Servi ce jour','Reçu'],w.cells.map(c=>[esc(s.products[c.product]),c.physical,c.reserved,c.free,c.served,c.received]))}`
    const chart=(title,values,color)=>`<article class="panel"><h3>${title}</h3><div class="spark">${values.map((v,i)=>`<button data-tw="day${i+1}" title="J${i+1} · ${v}" aria-label="Jour ${i+1}, ${v}" style="height:${Math.max(2,100*v/Math.max(1,...values))}%;background:${color};opacity:${i+1===day?1:.45}"></button>`).join('')}</div><small>J1 · ${values[0]} — J${values.length} · ${values.at(-1)} · maximum ${Math.max(...values)}</small></article>`
    $('#charts').innerHTML=chart('Stock accessible · unités',run.days.map(x=>x.accessible),'#08775f')+chart('Demandes refusées par jour',run.days.map(x=>x.today.requests-x.today.filled),'#bd5429')
    $('#events').innerHTML=`<article class="panel stack"><h2>Bilan à J${day}</h2><p>${d.filled} / ${d.requests} demandes satisfaites · ${d.served} / ${d.wanted} unités servies · ${d.missing} manquantes</p>
    <small>Physique ${d.physical??nodes.flatMap(x=>x.cells).reduce((a,c)=>a+c.physical,0)} · seuils franchis ${d.crossings} · première rupture ${d.first?'J'+d.first:'—'} · dispersion CV ${n(d.cv)} · livraisons reçues ${d.received} · non reçues ${d.lost}</small>
    <details><summary>Journal des événements jusqu’à J${day}</summary>${table(['Jour','Sites fermés','Livré','Servi (u.)','Refus','Ruptures','Seuils'],run.days.slice(0,day).map(x=>[x.day,x.nodes.filter(a=>a.offline).map(a=>siteName(a.id)).join(', ')||'—',x.today.received,x.today.served,x.today.requests-x.today.filled,x.today.ruptures,x.today.crossings]))}</details></article>`
  }

  function table(cols,rows){
    return `<div class="scroll" tabindex="0"><table><thead><tr>${cols.map(x=>'<th>'+x+'</th>').join('')}</tr></thead><tbody>${rows.map(row=>'<tr>'+row.map(x=>'<td>'+x+'</td>').join('')+'</tr>').join('')}</tbody></table></div>`
  }
  function compare(){
    const base=end(demand())
    const best=Math.max(...comparison.strategies.map(x=>end(x).filled))
    const list=[['Référence',comparison.normal],...comparison.strategies.map(x=>[strategies[x.strategy],x]),...(advice?.ranked||[]).map((p,i)=>['Correction '+(i+1),p.result])]
    $('#comparison').innerHTML='<p>'+(base.requests?'Meilleur taux de service à demande identique · '+comparison.strategies.filter(r=>end(r).filled===best).map(r=>strategies[r.strategy]).join(' / '):'Aucune demande à comparer')+'</p>'+table(['Scénario','Satisfaction','Écart / test (pts)','Refus','Ruptures','Reçu (u.)','Relecture'],list.map(([name,r],i)=>{
      const x=end(r)
      return [name+(r===demand()?' · testé':''),`<b>${pct(x.rate)}</b><div class="meter"><i style="width:${x.rate||0}%"></i></div>`,x.rate==null||base.rate==null?'—':signed(x.rate-base.rate),x.refused,x.ruptures,x.received,button('replay'+i,'Revoir')]
    }))
  }
  function solutions(){
    if(!advice)return
    $('#solutions').innerHTML=`<span class="tag">${advice.mode==='LLM'?'Analyse LLM':'Analyse par règles'}</span><p>${diagnostic[advice.diagnostic]}</p>
    <small>Hypothèse à vérifier. Classement Java par satisfaction puis ruptures, sous budget de ${q.budget} unités. Écarts face au scénario testé.</small>
    <div class="grid three">${advice.ranked.map((p,i)=>{
      const r=end(p.result)
      const verdict=p.gain>0?'Meilleur service':p.gain<0?'Service dégradé':p.ruptures_delta<0?'Moins de ruptures':p.ruptures_delta>0?'Davantage de ruptures':'Aucune amélioration'
      return `<section class="panel stack"><h3>${i+1} · ${strategies[p.strategy]}</h3><b>${verdict}</b><p>${reasons[p.justification]}</p>
        <small>${deliveryText(p.actions)||'Livraisons inchangées'}</small><strong>${pct(r.rate)} · ${signed(p.gain)} demande(s) servie(s)</strong>
        <small>Ruptures ${signed(p.ruptures_delta)} · ajout prévu +${p.extra} u. · reçu net ${signed(p.actual_delta)} u.</small>${button('proposal'+i,'Voir ce scénario')}</section>`
    }).join('')}</div>`
  }
  main.onchange=e=>{
    if(e.target.id==='source')return capture()
    if(!e.target.closest('#config'))return
    const f=$('#config').elements
    if(e.target.name==='preset'){
      const i=+e.target.value
      f.change.value=i%2?100:0
      f.duration.value=i>=2?3:0
      f.start.value=Math.min(3,+f.horizon.value)
      main.querySelectorAll('[name=closed]').forEach((el,k)=>el.checked=i>=2&&k===Math.min(1,s.sites.length-1))
      extra=[]
    }
    hint();stop();$('#output').replaceChildren();status('Paramètres modifiés. Relancez la simulation.')
  }
  main.oninput=e=>{
    if(e.target.id==='time'){stop();day=+e.target.value;draw()}
  }
  main.onsubmit=e=>{
    e.preventDefault();e.stopPropagation()
    if(e.target.id==='config')return simulate()
    q.budget=+e.target.elements.budget.value
    advice=null;compare();solutions();$('#solutions').replaceChildren()
    task('Analyse et vérification des propositions…',async()=>{
      advice=await host.request('twin/advisor',q)
      solutions();compare()
    })
  }
  main.onclick=e=>{
    const a=e.target.closest('[data-tw]')?.dataset.tw
    if(!a||busy)return
    if(a==='capture')return capture()
    if(a==='reset'){setup();return simulate()}
    if(a==='play'){
      stop()
      if(day===q.horizon){day=0;draw()}
      timer=setInterval(()=>{
        if(!main.isConnected||day===q.horizon)return stop()
        day++;draw()
      },850)
      return
    }
    if(a.startsWith('proposal')){
      const p=advice.ranked[+a.slice(8)]
      extra=p.actions
      $('#config').elements.strategy.value=p.strategy
      hint()
      show(p.result,'Correction '+(+a.slice(8)+1),q.horizon)
      main.scrollIntoView()
      return
    }
    if(a.startsWith('replay')){
      const i=+a.slice(6)
      const result=[comparison.normal,...comparison.strategies,...(advice?.ranked||[]).map(p=>p.result)][i]
      show(result,i===0?'Référence':i<4?'Scénario perturbé':'Correction '+(i-3),q.horizon)
      $('#kpi').scrollIntoView()
      return
    }
    if(a.startsWith('site'))selected=+a.slice(4)
    if(a.startsWith('day'))day=+a.slice(3)
    if(a==='first')day=0
    stop();draw()
  }
  capture()
}
