const esc = v => String(v ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[c])
const num=(n,k=0)=>Number(n).toLocaleString('fr-FR',{maximumFractionDigits:k})
const money=c=>(c/100).toLocaleString('fr-FR',{style:'currency',currency:'EUR'})
const icon = d => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${d}"/></svg>`
const paths=['M2 21V8L12 3l10 5v13H2ZM6 21V11h12v10M6 15h12','M3 7l9-5 9 5v10l-9 5-9-5ZM3 7l9 5 9-5m-9 5v10M7.5 4.5l9 5','M5 10h14v11H5zM8 10V6a4 4 0 0 1 8 0v4m-4 5v2','M12 3l10 17H2ZM12 9v4m0 3v.2']
const check=icon('M4 12l5 5L20 6')
const brand='<div class="brand"><i class="mark"></i>AquaSave</div>'
const strategies=['FIRST_FIT','MAX_AVAILABLE','SMARTSTOCK']
const labels=['First Fit','Max Available','SmartStock']
const criteria={availability:'Disponibilité',capacity_headroom:'Capacité libre',unreserved_ratio:'Part non réservée',remaining_after_reservation:'Stock restant',inter_warehouse_balance:'Équilibre réseau',stockout_resilience:'Résilience'}
const meaning=['Disponible comparé au meilleur site éligible','Part de capacité physique libre, tous produits','Fraction du produit encore disponible','Reste simulé comparé au meilleur reste','Proximité de la part moyenne entre sites actifs','Marge disponible au-dessus du seuil critique']
// Distribute rounding cents by descending fractional remainder, preserving the raw score.
function points(row){
  const raw=Object.keys(criteria).map(k=>row.score_breakdown[k]*10000)
  const cents=raw.map(Math.floor)
  const delta=Math.round(row.score*10000)-cents.reduce((a,b)=>a+b,0)
  raw.map((v,i)=>[i,v-cents[i]]).sort((a,b)=>b[1]-a[1]).slice(0,delta).forEach(([i])=>cents[i]++)
  return cents.map(v=>v/100)
}
const risk={LOW:'Faible',MEDIUM:'Modéré',HIGH:'Élevé',CRITICAL:'Critique'}
const bar=(value,limit=1)=>`<div class="track"><span style="width:${Math.min(100,Math.max(0,100*value/(limit||1)))}%"></span></div>`
const badge=r=>`<span class="tag ${esc(r)}">Risque ${risk[r]?.toLowerCase()||'inconnu'}</span>`
const table=(cols,rows)=>`<div class="scroll" role="region" aria-label="Tableau comparatif" tabindex="0"><table><thead><tr>${cols.map(c=>'<th>'+c+'</th>').join('')}</tr></thead><tbody>${rows.join('')}</tbody></table></div>`
const opts=(items,selected)=>items.map(([v,t])=>`<option value="${esc(v)}" ${String(v)===String(selected)?'selected':''}>${esc(t)}</option>`).join('')
const notice=(s,kind='muted')=>`<div role="status" class="notice ${kind}">${esc(s)}</div>`
const btn=(action,text,style='primary')=>`<button class="${style}" data-action="${action}">${text}</button>`
const forms=['Pilotage','Stratégies','Benchmark']
const color=['','blue','purple','amber']

class SmartStock extends HTMLElement {
  constructor(){
    super()
    this.root=this.attachShadow({mode:'open'})
    this.tab=0
    this.quantity=12
    this.strategy=2
    this.shopStep=0
    this.size=100000
    this.metric='success_pct'
    this.epoch=0
  }
  connectedCallback(){
    this.root.innerHTML='<link rel="stylesheet" href="'+new URL('./style.css',import.meta.url).href+'"><div id="view"></div>'
    this.view=this.root.getElementById('view')
    this.view.onclick=e=>{
      const target=e.target.closest('button[data-action]')
      if(target) this.action(target.dataset.action)
    }
    this.view.onsubmit=e=>{
      e.preventDefault()
      const fields=Object.fromEntries(new FormData(e.target))
      if(e.target.id==='login')this.login(fields)
      else if(this.role==='shop') this.estimate(+fields.quantity)
      else this.calculate(+fields.product,+fields.quantity,+fields.strategy)
    }
    this.view.onchange=e=>{
      const {name,value}=e.target
      if(name==='size'||name==='metric'){
        this[name]=name==='size'?+value:value
        this.render()
      }
    }
    this.view.oninput=e=>{
      if(e.target.closest('#estimate')){
        this.available=null
        this.root.getElementById('availability').replaceChildren()
      }
      if(e.target.closest('#demand')){
        this.epoch++
        const result=this.root.getElementById('result')
        if(result)result.innerHTML=notice('Relancez le calcul pour actualiser cette sélection.')
        this.results=null
      }
    }
    if(this.session) this.load(this.session.role)
    else this.signIn()
  }
  async request(path,body,key){
    if(this.transport) return this.transport(path,body,key)
    const r=await fetch('/api/'+path,{method:body?'POST':'GET',headers:{'X-AquaSave':'smartstock','Content-Type':'application/json',...(key?{'Idempotency-Key':key}:{})},body:body?JSON.stringify(body):undefined})
    if(!r.ok)throw Object.assign(new Error(),{status:r.status})
    return r.json()
  }
  signIn(message=''){
    this.view.innerHTML=`<div class="login"><form class="panel stack" method="post" id="login">${brand}<div><h2>SmartStock</h2><p>Démonstration locale · environnement isolé</p></div>
    <label>Espace<select name="role">${opts([['analyst','Analyse'],['logistics','Logistique'],['admin','Administration'],['shop','Boutique assistée']])}</select></label>
    <label>Mot de passe de démonstration<input type="password" name="password" autocomplete="current-password" required></label>
    ${message?notice(message,'error'):''}<button class="primary">Ouvrir l’espace</button></form></div>`
  }
  async login(data){
    try{const session=await this.request('login',data);await this.load(session.role)}
    catch{this.signIn('Connexion impossible. Vérifiez vos accès.')}
  }
  async load(role){
    if(!['admin','logistics','analyst','shop'].includes(role)){this.view.innerHTML=notice('Accès refusé.','error');return}
    this.role=role
    this.view.innerHTML=notice('Chargement du catalogue…')
    try{
      this.products=await this.request('products')
      if(!this.products.length){this.view.innerHTML=notice('Aucun produit actif.')+btn('reload','Actualiser');return}
      this.productId=this.products[0].product_id
      if(role==='shop'){this.render();return}
      this.overview=await this.request('overview')
      await this.calculate(this.productId,this.quantity,this.strategy)
    }catch{this.view.innerHTML=notice('Données indisponibles. Vérifiez la connexion et les droits.','error')+btn('reload','Réessayer')}
  }
  async calculate(product,quantity,strategy){
    const id=++this.epoch
    Object.assign(this,{productId:product,quantity,strategy,results:null,error:null})
    this.render()
    try{
      const data=await this.request('recommend',{product_id:product,quantity})
      if(id!==this.epoch)return
      this.params=data
      this.results=strategies.map(s=>data.decisions.find(x=>x.strategy===s))
      if(!this.results.every(Boolean))throw new Error()
    }catch{
      if(id!==this.epoch)return
      this.results=null;this.error='Comparaison indisponible. Relancez le calcul.'
    }
    this.render()
  }
  async action(a){
    if(a==='twin'){
      const {openTwin}=await import('./twin.js')
      return openTwin(this,brand)
    }
    if(a==='stock')return this.render()
    if(a==='reload')return this.load(this.role)
    if(a.startsWith('tab')){
      this.tab=+a.slice(3)
      if(this.tab===2&&!this.bench){
        this.benchError=false;this.render()
        try{this.report=await this.request('benchmark');this.bench=this.report.summary}catch{this.benchError=true}
      }
    }
    if(a.startsWith('item')){
      this.productId=+a.slice(4);this.quantity=1;this.shopStep=1;this.available=null;this.error=''
    }
    if(a==='home'){this.shopStep=0;this.error='';return this.load(this.role)}
    if(a==='cart'){this.shopStep=2;this.key=crypto.randomUUID()}
    if(a==='confirm')return this.purchase()
    this.render()
  }
  render(){
    if(this.role==='shop'){this.shop();return}
    const {warehouses,stock}=this.overview
    const sum=k=>stock.reduce((a,x)=>a+x[k],0)
    const low=new Set(stock.filter(x=>x.available_quantity<=(this.params?.threshold??.2)*x.quantity).map(x=>x.product_id)).size
    const metrics=[['Entrepôts',warehouses.length],['Unités disponibles',sum('available_quantity')],['Unités réservées',sum('reserved_quantity')],['Produits à surveiller',low]]
    this.view.innerHTML=`<div class="shell"><aside>${brand}<div><div class="eyebrow">Logistics Intelligence</div><div class="nav">${icon('M12 2l10 6-10 6L2 8ZM2 12l10 6 10-6M2 16l10 6 10-6')} SmartStock</div><button class="nav switch" data-action="twin">◇ Digital Twin</button></div>
    <div class="footer"><small>Espace interne</small><h3>${({admin:'Administration',logistics:'Logistique',analyst:'Analyse'})[this.role]}</h3></div></aside>
    <main><header><div><div class="eyebrow">Logistics Intelligence</div><h1>SmartStock</h1></div><div class="actions"><span class="tag">${check} Simulation sans écriture${this.session?"":" · données synthétiques"}</span>${btn('reload','Actualiser','secondary')}</div></header>
    <nav class="tabs">${forms.map((s,i)=>`<button data-action="tab${i}" aria-selected="${i===this.tab}">${s}</button>`).join('')}</nav>
    <div class="stack">${this.tab===2?this.benchmark():`
    <div class="grid four">${metrics.map(([s,n],i)=>`<div class="metric panel"><div class="tile ${color[i]}">${icon(paths[i])}</div><div><small>${s}</small><b>${num(n)}</b></div></div>`).join('')}</div>
    <small>Surveillance dès qu’un site dispose de ${num(100*(this.params?.threshold??.2),3)} % ou moins du stock physique d’un produit. Instantané au chargement.</small>
    ${stock.length?'':notice('Aucune ligne de stock enregistrée.','warn')}
    <form class="controls panel" id="demand">
    <label>Produit<select name="product">${opts(this.products.map(x=>[x.product_id,x.name]),this.productId)}</select></label>
    <label>Quantité<input type="number" min="1" max="2147483647" required name="quantity" value="${this.quantity}"></label>
    <label>Stratégie<select name="strategy">${opts(labels.map((s,i)=>[i,s]),this.strategy)}</select></label>
    <button class="primary">${icon('M3 12h17M14 5l7 7-7 7')} Calculer</button></form>
    <div id="result" class="stack" aria-live="polite">${this.error?notice(this.error,'error'):!this.results?notice('Calcul des trois stratégies…'):this.tab===0?this.decision():this.comparison()}</div>`}
    </div></main></div>`
  }
  decision(){
    const d=this.results[this.strategy],win=d.candidates[0],excluded=d.excluded_candidates
    const parts=win?points(win):[],threshold=this.params.threshold*100
    const why=['Premier site éligible par identifiant croissant.','Plus grand stock disponible avant réservation.','Meilleure somme des six critères pondérés.'][this.strategy]
    const rows=d.candidates.map(c=>`<tr class="${c.rank===1?'highlight':''}"><td>${c.rank} · ${esc(c.warehouse_name)}</td><td>${num(c.available_quantity)}</td><td>${num(c.available_quantity-this.quantity)}</td><td><div class="row">${bar(c.score)} ${num(Math.round(c.score*10000)/100,2)}</div></td><td>${badge(c.risk_level)}</td></tr>`)
    const rejects=excluded.map(c=>`<tr><td>— · ${esc(c.warehouse_name)}</td><td>${num(c.available_quantity)}</td><td colspan="3"><span class="tag muted">${c.exclusion_reason==='NO_AVAILABLE_STOCK'?'Stock épuisé':'Quantité insuffisante'}</span></td></tr>`)
    return `${win?`<div class="grid split"><article class="panel hero"><div><div class="eyebrow">Centre recommandé · ${labels[this.strategy]}</div><h2>${esc(win.warehouse_name)}</h2></div>
    <div class="row"><span class="tag">Score ${num(Math.round(win.score*10000)/100,2)} / 100</span>${badge(win.risk_level)}</div><p>${why} ${this.strategy===2?'Le score est une aide à la décision.':'Score SmartStock fourni à titre indicatif.'}</p>
    <div class="stats"><div><small>Avant</small><b>${num(d.available_before)}</b></div><div><small>Demande</small><b>− ${num(this.quantity)}</b></div><div><small>Après simulation</small><b>${num(d.available_after)}</b></div></div></article>
    <article class="panel"><div class="row spread"><h2>Composition du score</h2><small>Points / 100</small></div>
    <div class="bars">${Object.entries(criteria).map(([k,label],i)=>`<div class="bar"><span>${label}</span>${bar(win.criteria[k])}<b>+${num(parts[i],2)}</b></div>`).join('')}</div>
    <small class="spacer" style="display:block">Barres normalisées · contributions après pondération</small>
    <details class="spacer"><summary>Comprendre le score</summary>
    ${Object.entries(criteria).map(([k,label],i)=>`<div class="explain"><b>${label}</b><p>${meaning[i]}</p>Valeur ${num(win.criteria[k]*100,3)} % · poids ${num(this.params.weights[k]*100,4)} % · +${num(parts[i],2)} pts</div>`).join('')}</details></article></div>`:notice('Stock insuffisant. Aucun site ne peut servir seul cette quantité.','warn')}
    <small>Risque heuristique selon la part restante du stock physique. Critique jusqu’à ${num(threshold,3)} %, élevé jusqu’à ${num(Math.min(100,threshold*2),3)} %${threshold<25?', modéré jusqu’à 50 %':''}, puis faible. Aucune prévision de demande.</small>
    <article class="panel"><div class="row spread"><h2>Comparaison des entrepôts</h2><small>${rows.length} éligibles · ${rejects.length} exclus</small></div>
    ${table(['Classement','Disponible','Après','Score / 100','Risque estimé'],rows.concat(rejects))}
    ${win?`<details class="spacer"><summary>Comparer les six critères par site</summary>${table(['Centre',...Object.values(criteria)],d.candidates.map(c=>'<tr><td>'+esc(c.warehouse_name)+'</td>'+Object.keys(criteria).map(k=>'<td>'+bar(c.criteria[k])+num(c.criteria[k]*100,1)+' %</td>').join('')+'</tr>'))}</details>`:''}</article>`
  }
  comparison(){
    const [,max,smart]=this.results
    const differs=smart.recommended_warehouse_id!=null&&smart.recommended_warehouse_id!==max.recommended_warehouse_id
    return `${differs?notice('Choix différent de Max Available. SmartStock privilégie '+smart.candidates[0].warehouse_name+' après pondération des six critères.','highlight'):''}<div class="grid three">${this.results.map((d,i)=>`<article class="panel stack ${i===this.strategy?'selected':''}"><div class="eyebrow">${labels[i]}</div>${d.candidates.length?`<h2>${esc(d.candidates[0].warehouse_name)}</h2>${badge(d.risk_level)}<p>Disponible ${num(d.available_before)} · demandé ${num(this.quantity)}</p><h3>Reste simulé · ${num(d.available_after)}</h3>${bar(d.available_after,d.available_before)}`:'Stock insuffisant. Aucun site ne couvre les '+num(this.quantity)+' unités.'}<small>${['Premier identifiant éligible','Disponibilité maximale','Somme pondérée de six critères'][i]}</small></article>`).join('')}</div><small>Même instantané de stock pour les trois stratégies. Risque heuristique après simulation, sans écriture.</small>`
  }
  benchmark(){
    if(!this.bench?.length)return notice(this.benchError?'Erreur de chargement des mesures.':this.bench?'Aucun résultat disponible.':'Chargement des mesures…')
    const measures={success_pct:'Satisfaction (%)',rejection_pct:'Refus (%)',stockouts:'Ruptures',critical_crossings:'Franchissements critiques',cv:'Dispersion finale (CV)',p50_ns:'Latence p50 (ns)',p95_ns:'Latence p95 (ns)',p99_ns:'Latence p99 (ns)',decisions_s:'Décisions / s',oversold:'Surventes'}
    const rows=this.bench.filter(x=>x.n===this.size)
    const limit=this.metric.endsWith('pct')?100:Math.max(...rows.map(x=>x[this.metric]))
    return `<article class="panel stack"><div class="row spread"><h2>Performance des stratégies</h2><span class="tag muted">Données synthétiques · 10 graines</span></div>
    <p>${num(this.report.decisions)} décisions · ${num(this.report.executions)} exécutions · ${this.report.scenarios} scénarios · ${this.report.oversold} survente(s)</p><div class="grid two"><label>Demandes<select name="size">${opts([1000,10000,100000].map(n=>[n,num(n)]),this.size)}</select></label>
    <label>Mesure<select name="metric">${opts(Object.entries(measures),this.metric)}</select></label></div>
    ${table(['Scénario',...labels],[...new Set(rows.map(r=>r.label))].map(l=>'<tr><td>'+esc(l)+'</td>'+strategies.map(s=>{
      const v=rows.find(x=>x.label===l&&x.strategy===s)[this.metric]
      return '<td>'+bar(v,limit)+num(v,4)+'</td>'
    }).join('')+'</tr>'))}
    <p>Moyennes par graine. Les latences concernent le moteur Java. Une rupture est un passage à zéro sur un site.</p></article>
    <article class="panel stack"><h2>Lecture des résultats</h2><p>À 100 000 demandes en déséquilibre, SmartStock franchit moins de seuils critiques que Max Available, mais laisse des stocks plus dispersés. Aucune supériorité générale démontrée. Il ne garantit ni le meilleur taux de service ni la plus faible dispersion. Comparez les franchissements de seuil et les refus sur le même scénario.</p></article>`
  }
  async estimate(quantity){
    const seq=++this.epoch
    this.quantity=quantity;this.pending=true;this.error='';this.available=null;this.render()
    try{
      const data=await this.request('availability',{product_id:this.productId,quantity})
      if(seq!==this.epoch)return
      this.available=data.available
    }catch{this.error='Service temporairement indisponible. Réessayez.'}
    this.pending=false;this.render()
  }
  async purchase(){
    if(this.pending)return
    this.pending=true;this.error='';this.render()
    try{
      this.uncertain=false;this.receipt=await this.request('checkout',{product_id:this.productId,quantity:this.quantity,unit_price_cents:this.products.find(p=>p.product_id===this.productId).price_cents},this.key)
      this.shopStep=3
    }catch(e){
      this.error=e.status===409?'Stock ou prix modifié. Revenez au catalogue.':'Résultat non confirmé. Réessayez cette commande avec le même bouton.'
      this.uncertain=e.status!==409
    }
    this.pending=false;this.render()
  }
  shop(){
    const p=this.products.find(x=>x.product_id===this.productId)
    const art='<div class="art">'+icon('M12 2C10 6 5 10 5 14a7 7 0 0 0 14 0c0-4-5-8-7-12ZM8 14q0 3 3 4')+'</div>'
    const info = text=>`<section class="intel"><h2>${icon(paths[1])} SmartStock Intelligence</h2><p>${text}</p></section>`
    const confirmed=this.receipt?.confirmed===true
    const optimized=confirmed&&this.receipt.optimized===true
    let content=''
    if(this.shopStep===0)content=`<div><h1>Équipements pour la maison</h1><p>Choisissez un produit pour vérifier sa disponibilité.</p></div><div class="grid two">${this.products.map(item=>`<button class="product panel" data-action="item${item.product_id}">${art}<h2>${esc(item.name)}</h2><p>${esc(item.description)}</p><div class="row spread"><b class="summary">${money(item.price_cents)}</b>Voir le produit →</div></button>`).join('')}</div>`
    if(this.shopStep===1) content=`<div class="panel grid two">${art}<div class="stack"><h1>${esc(p.name)}</h1><p>${esc(p.description)}</p><b class="summary">${money(p.price_cents)}</b>
    ${info("SmartStock compare les centres selon la disponibilité et l’équilibre des stocks. Le centre est choisi automatiquement à la commande.")}
    <form class="controls" id="estimate"><label>Quantité<input name="quantity" type="number" min="1" max="9999" value="${this.quantity}" required ${this.pending?'disabled':''}></label>
    <button class="primary" ${this.pending?'disabled':''}>Vérifier la disponibilité</button></form>
    <div id="availability" class="stack" aria-live="polite">${this.pending?notice('Vérification en cours…'):this.available===null?'':this.available?notice('Disponible pour '+num(this.quantity)+' unité(s). Estimation sans réservation.','highlight')+btn('cart','Ajouter au panier'):notice('Quantité indisponible. Essayez une quantité plus faible.','warn')}</div></div></div>`
    if(this.shopStep===2)content=`<div class="panel stack"><h1>Votre panier</h1><div class="row spread"><h2>${esc(p.name)} × ${this.quantity}</h2><b class="summary">${money(p.price_cents*this.quantity)}</b></div>
    ${info(this.pending?'Vérification et allocation en cours…':this.uncertain?'Confirmation en attente. Réessayez sans créer une autre commande.':this.error?'Disponibilité à vérifier de nouveau.':'Quantité estimée disponible. SmartStock sélectionnera automatiquement le centre pour cet article après vérification du stock. Aucune réservation à ce stade.')}
    <small>Commande de démonstration · paiement simulé sans débit</small><button data-action="confirm" class="primary" ${this.pending?'disabled':''}>${this.pending?'Traitement…':this.uncertain?'Réessayer la même commande':'Confirmer la commande'}</button></div>`
    if(this.shopStep===3)content=`<article class="panel stack center"><div class="tile">${this.receipt.confirmed?check:icon(paths[3])}</div><h1>${this.receipt.confirmed?'Commande prise en charge':'Paiement refusé'}</h1>
    <h2>${esc(p.name)} × ${this.quantity} · ${money(p.price_cents*this.quantity)}</h2>
    ${optimized?`<section class="intel"><h2>${icon(paths[1])} SmartStock Intelligence</h2>
      <ol class="journey">${['Commande','Analyse SmartStock','Allocation','Confirmation'].map(x=>'<li>'+check+x+'</li>').join('')}</ol>
      <p>Disponibilité vérifiée pour votre article. Le centre d’expédition a été sélectionné automatiquement pour servir toute la quantité depuis un seul site.</p>
      <strong>Réservation confirmée</strong></section><span class="tag">Expédition optimisée par SmartStock</span>`
      :confirmed?'<p>Réservation confirmée.</p>':'<p>La réservation a été libérée. Aucune commande confirmée.</p>'}</article>`
    this.view.innerHTML=`<div class="shop"><header>${brand}<span class="tag muted">Boutique · données synthétiques</span></header><main class="stack" style="padding:0">${content}${this.error?notice(this.error,'error'):''}${this.shopStep&&!this.pending&&!this.uncertain?btn('home','Retour au catalogue','secondary'):''}</main></div>`
  }
}
customElements.define('aqua-smartstock',SmartStock)
