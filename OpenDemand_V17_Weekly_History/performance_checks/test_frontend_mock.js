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
const calls=[], weekListCalls=[], storage=new Map();
let meStatus=200,meRole='ADMIN',delegated=false,missingSnapshot=false;
const sessionStorage={getItem:k=>storage.get(k)??null,setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)};
async function fetch(path,opts={}){
 const method=opts.method||'GET';const body=opts.body&&typeof opts.body==='string'?JSON.parse(opts.body):null;
 (path==='/api/coverage/weekly-snapshots'?weekListCalls:calls).push({path,method,body});let data;
 if(path==='/api/auth/login')data={access_token:'fake',user:{role:meRole,user_id:1,username:meRole==='ADMIN'?'admin':'loan',can_view_dashboard:delegated,can_edit_master_data:delegated}};
 else if(path==='/api/auth/me'){
  assert.equal(opts.headers.Authorization,'Bearer fake');
  if(meStatus!==200)return {ok:false,status:meStatus,json:async()=>({detail:'test error'})};
  data={role:meRole,user_id:1,username:meRole==='ADMIN'?'admin':'loan',can_view_dashboard:delegated,can_edit_master_data:delegated};
 }
 else if(path==='/api/coverage/weekly-snapshots'){
  data={snapshots:[{WeekStartDate:'2025-12-01',ScheduledAtLocal:'2025-12-05T17:00:00'},{WeekStartDate:'2025-11-03',ScheduledAtLocal:'2025-11-07T17:00:00'}]};
 }
 else if(method==='GET'&&path.startsWith('/api/coverage/weekly-snapshot?')){
  const q=new URLSearchParams(path.split('?')[1]),commodity=cs.find(([code])=>code===q.get('commodity_code')),week=q.get('week_start');
  if(missingSnapshot)return {ok:false,status:404,json:async()=>({detail:'Snapshot not found'})};
  const start=week==='2025-12-01'?'2025-12-01':'2025-11-01',end=week==='2025-12-01'?'2026-12-01':'2026-11-01';
  data={week_start:week,snapshot:{WeekStartDate:week,WindowStart:start,WindowEnd:end,CapturedAtVietnam:week==='2025-12-01'?'2025-12-05T17:00:00':'2025-11-07T17:00:00'},records:[{GroupRegionID:1,CommodityID:commodity[2],CommodityCode:commodity[0],CommodityName:commodity[1],CustomerGroup:'Customer 1',RegionName:'North',DeliveryMonth:start,TotalDemand:5000,CoveredMT:week==='2025-12-01'?2500:2000},{GroupRegionID:1,CommodityID:commodity[2],CommodityCode:commodity[0],CommodityName:commodity[1],CustomerGroup:'Customer 1',RegionName:'North',DeliveryMonth:week==='2025-12-01'?'2026-01-01':'2025-12-01',TotalDemand:5000,CoveredMT:0}],assignments:[{GroupRegionID:1,CommodityID:commodity[2],Traders:['trader@test']}]};
 }
 else if(method==='GET'&&path.startsWith('/api/coverage')){
  const q=new URLSearchParams(path.split('?')[1]||''),c=q.get('commodity_code'),global=q.get('scope')==='dashboard';
  if(global&&meRole==='TRADER'&&!delegated)return {ok:false,status:403,json:async()=>({detail:'Dashboard permission denied'})};
  data={current_month:ms[0],records:records.filter(r=>(!c||r.CommodityCode===c)&&(global||meRole==='ADMIN'||r.GroupRegionID===1)),assignments:[{GroupRegionID:1,CommodityID:1,Traders:['trader@test']}]};
 }
 else if(path==='/api/coverage/batch'){
  data={records:body.items.map(p=>{let r=records.find(r=>r.GroupRegionID===p.group_region_id&&r.CommodityID===p.commodity_id&&r.DeliveryMonth===p.delivery_month);assert.equal(p.row_version,r.RowVersion);r.CoveredMT=p.covered_mt;r.RowVersion='0000000000000001';return {...r}})}
 }else if(path.startsWith('/api/master-data?page='))data={records:master,total_records:1,total_pages:1};
 else if(path==='/api/master-data/customers/1')data={status:'SUCCESS'};
 else throw Error('Unexpected path '+path);
 return {ok:true,status:200,json:async()=>structuredClone(data)};
}
function makeContext(){elements.clear();const ctx=vm.createContext({sessionStorage,document:{getElementById:get,createElement:()=>new El('a')},window:{addEventListener(){}},Option:class{constructor(text,value){this.text=text;this.value=value}},console:{info(){},error:console.error},fetch,URLSearchParams,AbortSignal,performance,Intl,Date,Map,Set,clearTimeout,setTimeout,setInterval:()=>0,confirm:()=>true,alert:msg=>{throw Error(msg)},prompt:()=>ms[0]});
vm.runInContext(src,ctx);return ctx}
let ctx=makeContext();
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
 await run("$('reportTab').onclick()");assert.equal(run('reportReady'),true);assert.equal(run('reportData.length'),240);assert.equal(run('data.length'),120);
 assert.equal(storage.get('openDemand.accessToken'),'fake');
 // Restore last report view, subtab, filters and drilldown.
 run("page='details';expanded.add('region:North:Corn');$('rc').value='Corn';renderReport();storeView()");
 let n=calls.length;
 ctx=makeContext();
 assert.equal(get('login').hidden,true);
 assert.equal(get('sessionLoading').hidden,true);
 assert.equal(get('dashboard').hidden,false);
 assert.equal(get('dashboard').inert,true);
 assert.equal(run('page'),'details');
 await new Promise(r=>setTimeout(r,0));
 assert.equal(get('dashboard').inert,false);
 assert.equal(get('login').hidden,true);
 assert.equal(run('account.role'),'ADMIN');
 assert.equal(run('page'),'details');
 assert.equal(run("expanded.has('region:North:Corn')"),true);
 assert.equal(get('rc').value,'Corn');
 assert.deepEqual(calls.slice(n).map(x=>x.path),['/api/auth/me','/api/coverage?scope=dashboard']);
 // Master page and filter survive reload without redundant coverage request.
 await run('openMaster()');run("$('mdGroup').value='Customer 1';mdRender();storeView()");
 n=calls.length;ctx=makeContext();assert.equal(get('masterPage').hidden,false);
 assert.equal(get('masterPage').inert,true);await new Promise(r=>setTimeout(r,0));
 assert.equal(get('masterPage').inert,false);assert.equal(get('mdGroup').value,'Customer 1');
 assert.deepEqual(calls.slice(n).map(x=>x.path),['/api/auth/me','/api/master-data?page=1&page_size=500']);
 // Entry commodity, region and page survive reload.
 get('commodity').value='Soybean Meal';await run('openEntry()');
 run("$('region').value='North';customers(false);entryPage=1;render();storeView()");
 n=calls.length;ctx=makeContext();assert.equal(get('workspace').hidden,false);
 assert.equal(get('workspace').inert,true);assert.equal(get('commodity').value,'Soybean Meal');
 await new Promise(r=>setTimeout(r,0));
 assert.equal(get('workspace').inert,false);assert.equal(get('region').value,'North');
 assert.equal(run('entryPage'),1);
 assert.deepEqual(calls.slice(n).map(x=>x.path),['/api/auth/me','/api/coverage?commodity_code=SBM']);
 // If admin privileges change, cached view cannot grant admin permissions.
 await run('openReport()');run('storeView()');
 meRole='TRADER';ctx=makeContext();await new Promise(r=>setTimeout(r,0));
 assert.equal(run('account.role'),'TRADER');assert.equal(get('dashboard').hidden,true);
 assert.equal(get('adminNav').hidden,true);assert.equal(get('workspace').hidden,false);
 meRole='ADMIN';
 // Transient AWS/server errors do not erase a valid session.
 meStatus=503;ctx=makeContext();await new Promise(r=>setTimeout(r,0));
 assert.equal(run('account'),null);
 assert.equal(storage.get('openDemand.accessToken'),'fake');
 assert.equal(get('restoreSession').hidden,false);
 assert.equal(get('sessionSignIn').hidden,false);
 assert.equal(get('login').hidden,true);
 assert.equal(get('sessionLoading').hidden,false);
 assert.equal(get('workspace').inert,true);
 meStatus=200;await run('restoreSavedSession()');await new Promise(r=>setTimeout(r,0));
 assert.equal(run('account.role'),'ADMIN');
 // Expiration or revoked access returns to login.
 meStatus=401;ctx=makeContext();await new Promise(r=>setTimeout(r,0));
 assert.equal(run('account'),null);
 assert.equal(storage.has('openDemand.accessToken'),false);
 assert.equal(get('login').hidden,false);
 assert.equal(get('sessionLoading').hidden,true);
 meStatus=200;await run("$('loginForm').onsubmit({preventDefault(){}})");await new Promise(r=>setTimeout(r,0));
 run("$('logout').onclick()");assert.equal(run('account'),null);
 assert.equal(storage.has('openDemand.accessToken'),false);
 n=calls.length;ctx=makeContext();await new Promise(r=>setTimeout(r,0));
 assert.equal(run('account'),null);assert.equal(calls.length,n);
 assert.equal(get('login').hidden,false);
 assert.equal(get('sessionLoading').hidden,true);
 // Reauthentication is optional after a network failure.
 storage.set('openDemand.accessToken','fake');meStatus=503;ctx=makeContext();
 await new Promise(r=>setTimeout(r,0));
 run("$('sessionSignIn').onclick()");
 assert.equal(get('login').hidden,false);
 assert.equal(get('sessionLoading').hidden,true);
 assert.equal(storage.has('openDemand.accessToken'),false);
 // Delegated Trader: all four dashboard commodities, entry remains assigned-only.
 meStatus=200;meRole='TRADER';delegated=true;ctx=makeContext();
 await run("$('loginForm').onsubmit({preventDefault(){}})");await new Promise(r=>setTimeout(r,0));
 assert.equal(run('account.role'),'TRADER');
 assert.equal(get('adminNav').hidden,false);assert.equal(get('reportTab').hidden,false);
 assert.equal(get('masterTab').hidden,false);assert.equal(run('visible.length'),1);
 await run('openReport()');assert.equal(run('reportData.length'),240);
 assert.equal(run('data.length'),1);assert.equal(run('reportRows.length'),240*13);
 await run('openEntry()');assert.equal(run('visible.length'),1);
 assert.equal(run('data.every(x=>x.g===1)'),true);
 get('commodity').value='CGM';await run('openEntry()');
 assert.equal(calls.at(-1).path,'/api/coverage?commodity_code=CGM');
 assert.equal(run('visible.length'),1);
 await run('openMaster()');assert.equal(run('mdOriginal.length'),1);
 run("mdEditing=true;mdDraft={'1|1':'Loan edit'}");await run("$('mdSave').onclick()");
 assert.equal(calls.at(-1).path,'/api/master-data/customers/1');
 // F5: a delegated user's report and master tab restore, but revoked flags fall back to entry.
 await run('openReport()');run('storeView()');ctx=makeContext();await new Promise(r=>setTimeout(r,0));
 assert.equal(get('dashboard').hidden,false);assert.equal(run('reportData.length'),240);
 await run('openMaster()');run('storeView()');ctx=makeContext();await new Promise(r=>setTimeout(r,0));
 assert.equal(get('masterPage').hidden,false);
 delegated=false;ctx=makeContext();await new Promise(r=>setTimeout(r,0));
 assert.equal(get('masterPage').hidden,true);assert.equal(get('dashboard').hidden,true);
 assert.equal(get('adminNav').hidden,true);assert.equal(run('visible.length'),1);
 let before=calls.length;await run('openMaster()');await run('openReport()');assert.equal(calls.length,before);
 // Dropdown: only metadata on load; history loads exactly selected week/commodity.
 assert.equal(calls.filter(x=>x.path.includes('weekly-snapshot')).length,0);
 assert.ok(weekListCalls.length>=1);
 assert.equal(get('weekSelect').options.length,3);
 const liveMonth=run('months[0][0]'), liveValues=run('JSON.stringify(data)');
 run("draft[key(visible[0],months[0][0])]=33;draftVersions[key(visible[0],months[0][0])]=null");
 get('weekSelect').value='2025-11-03';run("$('weekSelect').onchange()");await new Promise(r=>setTimeout(r,0));
 assert.equal(run('selectedWeek'),'2025-11-03');
 assert.ok(calls.at(-1).path.includes('week_start=2025-11-03'));
 assert.equal(run('historyMonths[0][0]'),'2025-11');
 assert.equal(run('months[0][0]'),liveMonth);
 assert.equal(run('entryValue(visible[0],historyMonths[0][0])'),2000);
 assert.equal(run('entryValue(visible[0],historyMonths[1][0])'),0);
 assert.equal(run('entryValue(visible[0],historyMonths[2][0])'),null);
 assert.equal(run('JSON.stringify(data)'),liveValues);
 assert.equal((get('table').innerHTML.match(/<input /g)||[]).length,0);
 assert.ok(get('table').innerHTML.includes('2,000'));
 assert.ok(get('table').innerHTML.includes('5,000'));
 assert.equal(get('save').disabled,true);assert.equal(get('reset').disabled,true);
 let saveCount=calls.filter(x=>x.method==='PUT').length;
 await run("$('save').onclick()");run("$('reset').onclick()");
 assert.equal(calls.filter(x=>x.method==='PUT').length,saveCount);
 assert.equal(run('Object.keys(draft).length'),1);
 get('weekSelect').value='2025-12-01';run("$('weekSelect').onchange()");await new Promise(r=>setTimeout(r,0));
 assert.equal(run('entryValue(visible[0],historyMonths[0][0])'),2500);
 assert.equal(run('historyMonths[0][0]'),'2025-12');
 get('weekSelect').value='';run("$('weekSelect').onchange()");await new Promise(r=>setTimeout(r,0));
 assert.equal(run('selectedWeek'),'');
 assert.equal(run('Object.keys(draft).length'),1);
 assert.equal(run('value(visible[0],months[0][0])'),33);
 assert.equal((get('table').innerHTML.match(/data-month=/g)||[]).length,13);
 assert.equal(get('save').disabled,false);
 // Reopening a historical week, then F5 restores the week without loading live records.
 get('weekSelect').value='2025-12-01';run("$('weekSelect').onchange()");await new Promise(r=>setTimeout(r,0));
 n=calls.length;ctx=makeContext();await new Promise(r=>setTimeout(r,0));
 assert.equal(run('selectedWeek'),'2025-12-01');
 assert.ok(calls.slice(n).some(x=>x.path.includes('week_start=2025-12-01')));
 assert.ok(!calls.slice(n).some(x=>x.path==='/api/coverage?commodity_code=CORN'));
 assert.equal(get('save').disabled,true);
 missingSnapshot=true;
 get('commodity').value='Corn';await run('openEntry()');await new Promise(r=>setTimeout(r,0));
 assert.equal(run('visible.length'),0);
 assert.equal(get('table').innerHTML,'');
 assert.ok(get('weekStatus').textContent.includes('Snapshot unavailable'));
 get('weekSelect').value='';run("$('weekSelect').onchange()");await new Promise(r=>setTimeout(r,0));
 assert.equal(run('selectedWeek'),'');assert.equal(run('visible.length'),1);
 run("$('logout').onclick()");
 assert.equal(run('historyData.length'),0);
 assert.equal(run('snapshotWeeks.length'),0);
 console.log('PASS: JS mock DOM/API: login, first commodity only, 50-row pagination, 130-cell save in 2 requests, next rowversion, lazy navigation, combined master edits, report separation, delegated Trader, permission revocation, logout, week dropdown, frozen month window, read-only history, draft isolation, F5 restore.');
})().catch(e=>{console.error(e);process.exitCode=1});
