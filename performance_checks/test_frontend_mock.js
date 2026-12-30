const vm=require('vm'),fs=require('fs'),assert=require('assert');
const html=fs.readFileSync('frontend/ADM_Coverage_Portal_V17.html','utf8');
const src=[...html.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)].map(m=>m[1]).join('\n');
const elements=new Map();
class El {
 constructor(id){this.id=id;this.value='';this.options=[];this.hidden=['workspace','dashboard','masterPage','adminNav','account'].includes(id);this.disabled=false;this.innerHTML='';this.textContent='';this.className='';this.classList={toggle(){}}}
 replaceChildren(...opts){this.options=opts;this.value=opts[0]?.value??''}
 querySelector(){return get('loginButton')}
 querySelectorAll(){return []}
 addEventListener(){}
 scrollIntoView(){}
}
function get(id){if(!elements.has(id))elements.set(id,new El(id));return elements.get(id)}
const now=new Date();const ms=Array.from({length:13},(_,i)=>{let d=new Date(now.getFullYear(),now.getMonth()+i,1);return d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-01'});
const cs=[['CORN','Corn',1],['SBM','Soybean Meal',2],['FW','Feed Wheat',3],['CGM','CGM',4]];
const records=cs.flatMap(([code,commodity,c])=>Array.from({length:60},(_,i)=>ms.map(m=>({GroupRegionID:i+1,CustomerGroup:'Customer '+(i+1),RegionID:1,RegionName:'North',CommodityID:c,CommodityCode:code,CommodityName:commodity,DeliveryMonth:m,TotalDemand:100,CoveredMT:0,OpenDemand:100,OpenDemandPct:100,RowVersion:null}))).flat());
const master=[{CustomerID:1,CustomerGroup:'Customer 1',LegalEntity:'Factory 1',RegionName:'North',FacilityName:'A',CapacityProduction:100,ActualProduction:90,Demand:{CORN:100,SBM:10,FW:10,CGM:10},DemandPolicy:Object.fromEntries(cs.map(([c,n,i])=>[c,{commodity_id:i}])),Traders:[{email:'trader@test'}]}];
const calls=[];
async function fetch(path,opts={}){
 const method=opts.method||'GET';const body=opts.body&&typeof opts.body==='string'?JSON.parse(opts.body):null;
 calls.push({path,method,body});let data;
 if(path==='/api/auth/login')data={access_token:'fake',user:{role:'ADMIN',user_id:1,username:'admin'}};
 else if(method==='GET'&&path.startsWith('/api/coverage')){const c=path.split('commodity_code=')[1];data={current_month:ms[0],records:records.filter(r=>!c||r.CommodityCode===c),assignments:[{GroupRegionID:1,CommodityID:1,Traders:['trader@test']}]}}
 else if(path==='/api/coverage/batch'){
  data={records:body.items.map(p=>{let r=records.find(r=>r.GroupRegionID===p.group_region_id&&r.CommodityID===p.commodity_id&&r.DeliveryMonth===p.delivery_month);assert.equal(p.row_version,r.RowVersion);r.CoveredMT=p.covered_mt;r.RowVersion='0000000000000001';return {...r}})}
 }else if(path.startsWith('/api/master-data?page='))data={records:master,total_records:1,total_pages:1};
 else if(path==='/api/master-data/customers/1')data={status:'SUCCESS'};
 else throw Error('Unexpected path '+path);
 return {ok:true,status:200,json:async()=>structuredClone(data)};
}
const ctx=vm.createContext({document:{getElementById:get,createElement:()=>new El('a')},window:{addEventListener(){}},Option:class{constructor(text,value){this.text=text;this.value=value}},console:{info(){},error:console.error},fetch,URLSearchParams,AbortSignal,performance,Intl,Date,Map,Set,clearTimeout,setTimeout,setInterval:()=>0,confirm:()=>true,alert:msg=>{throw Error(msg)},prompt:()=>ms[0]});
vm.runInContext(src,ctx);
const run=s=>vm.runInContext(s,ctx);
(async()=>{
 await run("$('loginForm').onsubmit({preventDefault(){}})");await new Promise(r=>setTimeout(r,0));
 assert.equal(run('account.role'),'ADMIN');
 assert.equal(run('visible.length'),60);
 assert.equal((get('table').innerHTML.match(/data-month=/g)||[]).length,650);
 assert.deepEqual(calls.map(x=>x.path),['/api/auth/login','/api/coverage?commodity_code=CORN']);
 run("for(let x of visible.slice(0,10))for(let [m] of months){let k=key(x,m);draft[k]=20;draftVersions[k]=x.versions[m]}");
 await run("$('save').onclick()");
 assert.deepEqual(calls.filter(x=>x.path==='/api/coverage/batch').map(x=>x.body.items.length),[100,30]);
 assert.equal(run('Object.keys(draft).length'),0);
 assert.equal(calls.filter(x=>x.method==='GET').length,1);
 run("let x=visible[0],m=months[0][0],k=key(x,m);draft[k]=33;draftVersions[k]=x.versions[m]");
 await run("$('save').onclick()");assert.equal(calls.at(-1).body.items[0].row_version,'0000000000000001');
 run("$('entryNext').onclick()");assert.equal((get('table').innerHTML.match(/data-month=/g)||[]).length,130);
 get('commodity').value='Soybean Meal';await run("openEntry()");assert.equal(run('visible.length'),60);
 assert.equal(calls.at(-1).path,'/api/coverage?commodity_code=SBM');
 await run("$('masterTab').onclick()");assert.equal(run('mdOriginal.length'),1);
 run("mdEditing=true;mdDraft={'1|1':'Factory X','1|4':'Facility X'}");
 await run("$('mdSave').onclick()");
 assert.deepEqual(calls.at(-1).body,{legal_entity:'Factory X',facility_name:'Facility X'});
 assert.equal(calls.filter(x=>x.path.startsWith('/api/master-data/customers/')).length,1);
 await run("$('reportTab').onclick()");assert.equal(run('reportReady'),true);assert.equal(run('data.length'),240);
 run("$('logout').onclick()");assert.equal(run('account'),null);
 console.log('PASS: JS mock DOM/API: login, first commodity only, 50-row pagination, 130-cell save in 2 requests, next rowversion, lazy navigation, combined master edits, report, logout.');
})().catch(e=>{console.error(e);process.exitCode=1});
