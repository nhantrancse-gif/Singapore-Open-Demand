import os,sys,types,unittest
from datetime import date
from decimal import Decimal
from unittest.mock import patch
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
os.environ['JWT_SECRET_KEY']='test-secret-only-'+'x'*32
# Local mock: no ODBC/pwdlib installed in this test environment.
p=types.ModuleType('pyodbc');p.pooling=True
p.Error=type('Error',(Exception,),{});p.DataError=type('DataError',(p.Error,),{});p.IntegrityError=type('IntegrityError',(p.Error,),{})
p.connect=lambda *a,**k: (_ for _ in ()).throw(AssertionError('Live DB connection forbidden'))
sys.modules['pyodbc']=p
pwd=types.ModuleType('pwdlib')
class FakePasswordHash:
 @classmethod
 def recommended(cls):return cls()
 def hash(self,x):return 'mock-hash'
 def verify(self,x,y):return True
pwd.PasswordHash=FakePasswordHash;sys.modules['pwdlib']=pwd
from backend.main import app
from backend.schemas import CoverageUpdate,CoverageBatchUpdate
from backend.dependencies import get_current_user
from backend.services import coverage_service as svc
from backend.routers.master_data import get_month_window
from backend.services.audit_service import write_audit_logs
from fastapi.testclient import TestClient
from fastapi import HTTPException
from types import SimpleNamespace
from backend.services import demand_service as ds, customer_service as cs
M=date.fromisoformat(get_month_window()[0]['month_date'])
USER={'user_id':1,'role':'ADMIN','trader_id':None}
def item(g=1,rv=None):
 return CoverageUpdate(group_region_id=g,commodity_id=1,delivery_month=M,covered_mt=Decimal('25.000'),row_version=rv)
class Cursor:
 def __init__(self,sets):
  self.sets=sets;self.idx=0;self.calls=[]
 @property
 def description(self): return [(s,) for s in self.sets[self.idx][0]]
 def execute(self,sql,*params):
  assert sql.count('?')==len(params),(sql.count('?'),len(params))
  self.calls.append((sql,params));return self
 def fetchall(self):return self.sets[self.idx][1]
 def fetchone(self):return next(iter(self.fetchall()),None)
 def nextset(self):
  if self.idx+1>=len(self.sets):return False
  self.idx+=1;return True
class Conn:
 def __init__(self,c):self.c=c;self.committed=self.rolled=self.closed=False
 def cursor(self):return self.c
 def commit(self):self.committed=True
 def rollback(self):self.rolled=True
 def close(self):self.closed=True
def success_rows(items):
 return Cursor([(('GroupRegionID','CommodityID','DeliveryMonth','TotalDemand','CoveredMT','OpenDemand','OpenDemandPct','RowVersion','Action'),[(x.group_region_id,1,x.delivery_month,100,x.covered_mt,75,75,'0000000000000001','inserted') for x in items])])
class Tests(unittest.TestCase):
 def test_batch(self):
  xs=[item(i) for i in range(1,101)];cursor=success_rows(xs);conn=Conn(cursor)
  with patch.object(svc,'get_connection',return_value=conn):
   r=svc.save_coverage_batch(xs,USER)
  self.assertEqual(len(r),100);self.assertTrue(conn.committed and conn.closed)
  self.assertEqual(len(cursor.calls),1);self.assertEqual(len(cursor.calls[0][1]),503)
 def test_conflict_rollback(self):
  conn=Conn(Cursor([(('ErrorCode','ErrorMessage'),[(409,'Conflict')])]))
  with patch.object(svc,'get_connection',return_value=conn):
   with self.assertRaises(HTTPException) as e:svc.save_coverage_batch([item()],USER)
  self.assertEqual(e.exception.status_code,409);self.assertTrue(conn.rolled and conn.closed and not conn.committed)
 def test_duplicate(self):
  with patch.object(svc,'get_connection') as c:
   with self.assertRaises(HTTPException) as e:svc.save_coverage_batch([item(),item()],USER)
   self.assertEqual(e.exception.status_code,422);c.assert_not_called()
 def test_routing(self):
  app.dependency_overrides[get_current_user]=lambda: USER
  try:
   conn=Conn(success_rows([item()]))
   with TestClient(app) as client,patch.object(svc,'get_connection',return_value=conn):
    j=client.put('/api/coverage/batch',json={'items':[item().model_dump(mode='json')]})
    self.assertEqual(j.status_code,200,j.text);self.assertEqual(j.json()['total_records'],1)
    self.assertIn('server-timing',j.headers)
    x=client.put('/api/coverage/batch',json={'items':[]});self.assertEqual(x.status_code,422)
   app.dependency_overrides[get_current_user]=lambda:{**USER,'role':'VIEWER'}
   with TestClient(app) as client:
    j=client.put('/api/coverage/batch',json={'items':[item().model_dump(mode='json')]})
    self.assertEqual(j.status_code,403)
  finally:app.dependency_overrides.clear()
 def test_audit(self):
  cursor=Cursor([])
  n=write_audit_logs(cursor,'b','DimCustomer',1,'UPDATE',[{'column_name':'A','old_value':None,'new_value':'x'},{'column_name':'B','old_value':1,'new_value':2}],1)
  self.assertEqual(n,2);self.assertEqual(len(cursor.calls),1)
class ScriptCursor:
 def __init__(self,steps):
  self.steps=iter(steps);self.calls=[];self.sets=[];self.idx=0;self.rowcount=1
 def execute(self,sql,*params):
  assert sql.count('?')==len(params),(sql.count('?'),len(params))
  name,sets=next(self.steps)
  assert name in sql,(name,sql[:100])
  self.calls.append((sql,params));self.sets=sets;self.idx=0;return self
 def fetchall(self):return self.sets[self.idx]
 def fetchone(self):return next(iter(self.fetchall()),None)
 def nextset(self):
  if self.idx+1>=len(self.sets):return False
  self.idx+=1;return True
def row(**kwargs):return SimpleNamespace(**kwargs)
class MutationTests(unittest.TestCase):
 def test_demand_preserves_future_policy(self):
  later=ds.add_months(M,2)
  steps=[
   ('SET XACT_ABORT',[]),
   ('FROM dbo.DimCustomer',[[row(CustomerCode='VN-T',IsActive=True)],[row(CommodityCode='CORN')],[row(PolicyID=1,EffectiveFrom=M,MonthlyDemandMT=Decimal('10'))],[(later,)]]),
   ('FROM dbo.DimMonth',[[(2,)]]),
   ('UPDATE dbo.MasterDemandPolicy',[]),
   ('DECLARE @updated',[[row(UpdatedRows=2,InsertedRows=0,SynchronizedMonths=2)]]),
   ('INSERT INTO dbo.MasterDataAuditLog',[])]
  cursor=ScriptCursor(steps);conn=Conn(cursor)
  with patch.object(ds,'get_connection',return_value=conn):
   result=ds.update_demand(1,1,M,Decimal('50'),1)
  self.assertTrue(conn.committed);self.assertEqual(result['next_policy_date'],later)
  self.assertEqual(result['updated_months'],2)
  self.assertEqual(result['applied_until'],ds.add_months(M,1))
  self.assertIn(later,cursor.calls[4][1]);self.assertEqual(len(cursor.calls),6)
 def test_create_customer(self):
  codes=['CORN','SBM','FW','CGM']
  steps=[
   ('SET XACT_ABORT',[]),
   ('FROM dbo.DimRegion',[[row(RegionName='North')],[row(CommodityCode=c,CommodityID=i) for i,c in enumerate(codes,1)],[(13,)],[row(GroupRegionID=1,CustomerGroup='Group',IsActive=True)]]),
   ('SELECT TOP 1', [[]]),
   ('INSERT INTO dbo.DimCustomer', [[(123,)]]),
   ('INSERT dbo.MasterDemandPolicy',[]),
   ('INSERT INTO dbo.MasterDemand',[[row(PolicyID=i,CommodityID=i,MonthlyDemandMT=Decimal('10')) for i in range(1,5)],[row(TotalRecords=52,TotalCommodities=4)]]),
   ('INSERT INTO dbo.MasterDataAuditLog',[]),
   ('INSERT INTO dbo.MasterDataAuditLog',[])]
  cursor=ScriptCursor(steps);conn=Conn(cursor)
  with patch.object(cs,'get_connection',return_value=conn):
   result=cs.create_customer(dict(customer_group='Group',region_id=1,legal_entity='Factory',effective_from=M,demand={c:Decimal('10') for c in ('corn','sbm','feed_wheat','cgm')}),1)
  self.assertTrue(conn.committed);self.assertEqual(result['customer_id'],123);self.assertEqual(result['demand_records'],52);self.assertEqual(result['audit_records'],5)
  self.assertEqual(len(cursor.calls),8)

from backend import dependencies as deps
from backend.routers import auth, coverage, master_management as mm

LOAN={'user_id':2,'role':'TRADER','trader_id':42,'can_view_dashboard':True,'can_edit_master_data':True}
TRADER={**LOAN,'can_view_dashboard':False,'can_edit_master_data':False}

def coverage_cursor():
 return Cursor([
   (('GroupRegionID','CommodityID','RowVersion'),[(1,1,'0000000000000001')]),
   (('GroupRegionID','CommodityID','TraderName','Email'),[row(GroupRegionID=1,CommodityID=1,TraderName='Loan',Email='loan@example.test')])
 ])

class DelegatedPermissionTests(unittest.TestCase):
 def tearDown(self):
  app.dependency_overrides.clear()
 def act_as(self,u):
  app.dependency_overrides[get_current_user]=lambda:u
 def test_entry_always_assigned(self):
  self.act_as(LOAN)
  c=coverage_cursor()
  with TestClient(app) as client, patch.object(coverage,'get_connection',return_value=Conn(c)):
   r=client.get('/api/coverage?commodity_code=CORN')
  self.assertEqual(r.status_code,200,r.text)
  sql, params=c.calls[0]
  self.assertIn('AND a.TraderID = ?',sql)
  self.assertIn('AND a.TraderID=?',sql)
  self.assertEqual(params.count(42),2)
  self.assertIn('RowVersion',r.json()['records'][0])
 def test_global_dashboard_is_read_only(self):
  self.act_as(LOAN)
  c=coverage_cursor()
  with TestClient(app) as client, patch.object(coverage,'get_connection',return_value=Conn(c)):
   r=client.get('/api/coverage?scope=dashboard')
  self.assertEqual(r.status_code,200,r.text)
  sql,params=c.calls[0]
  self.assertNotIn('AND a.TraderID = ?',sql)
  self.assertNotIn('AND a.TraderID=?',sql)
  self.assertNotIn(42,params)
  self.assertNotIn('RowVersion',r.json()['records'][0])
 def test_ordinary_trader_dashboard_denied(self):
  self.act_as(TRADER)
  with TestClient(app) as client, patch.object(coverage,'get_connection') as db:
   r=client.get('/api/coverage?scope=dashboard')
   self.assertEqual(r.status_code,403)
   db.assert_not_called()
   self.assertEqual(client.get('/api/coverage?scope=typo').status_code,422)
 def test_admin_dashboard_default_permissions(self):
  self.act_as(USER)
  with TestClient(app) as client, patch.object(coverage,'get_connection',return_value=Conn(coverage_cursor())):
   self.assertEqual(client.get('/api/coverage?scope=dashboard').status_code,200)
 def test_loan_write_still_uses_trader_in_batch(self):
  self.act_as(LOAN)
  c=Cursor([(('ErrorCode','ErrorMessage'),[(403,'Customer or commodity access denied')])])
  conn=Conn(c)
  with TestClient(app) as client,patch.object(svc,'get_connection',return_value=conn):
   r=client.put('/api/coverage/batch',json={'items':[item(999).model_dump(mode='json')]})
  self.assertEqual(r.status_code,403,r.text)
  sql,params=c.calls[0]
  self.assertEqual(params[:3],(2,'TRADER',42))
  self.assertIn("IF @Role='TRADER'",sql)
  self.assertIn('a.TraderID=@TraderID',sql)
  self.assertTrue(conn.rolled and not conn.committed)
 def test_master_global_edit_for_loan(self):
  self.act_as(LOAN)
  with TestClient(app) as client,patch.object(mm,'get_master_data',return_value={'records':[]}) as get,patch.object(mm,'update_customer',return_value={'status':'success'}) as upd,patch.object(mm,'update_demand',return_value={'status':'success'}) as demand:
   self.assertEqual(client.get('/api/master-data').status_code,200)
   self.assertIsNone(get.call_args.kwargs['trader_id'])
   self.assertEqual(client.put('/api/master-data/customers/999',json={'legal_entity':'Other customer'}).status_code,200)
   self.assertEqual(upd.call_args.kwargs['customer_id'],999)
   self.assertEqual(upd.call_args.kwargs['updated_by'],2)
   self.assertEqual(client.put('/api/master-data/demand',json={'customer_id':999,'commodity_id':1,'effective_from':M.isoformat(),'monthly_demand_mt':100}).status_code,200)
   self.assertEqual(demand.call_args.kwargs['updated_by'],2)
 def test_master_protected_from_ordinary_trader(self):
  self.act_as(TRADER)
  with TestClient(app) as client,patch.object(mm,'get_master_data') as get,patch.object(mm,'update_customer') as upd,patch.object(mm,'update_demand') as demand:
   self.assertEqual(client.get('/api/master-data').status_code,403)
   self.assertEqual(client.put('/api/master-data/customers/999',json={'legal_entity':'Other customer'}).status_code,403)
   self.assertEqual(client.put('/api/master-data/demand',json={'customer_id':999,'commodity_id':1,'effective_from':M.isoformat(),'monthly_demand_mt':100}).status_code,403)
   get.assert_not_called();upd.assert_not_called();demand.assert_not_called()
 def test_no_admin_grant_for_loan(self):
  self.act_as(LOAN)
  with TestClient(app) as client,patch.object(mm,'create_customer') as create:
   self.assertEqual(client.get('/api/auth/admin-test').status_code,403)
   body={'customer_group':'G','region_id':1,'legal_entity':'C','effective_from':M.isoformat(),'demand':{'corn':1,'sbm':1,'feed_wheat':1,'cgm':1}}
   # Existing admin-only creation route must deny a delegated Trader.
   self.assertEqual(client.post('/api/master-data/customers',json=body).status_code,403)
   create.assert_not_called()
 def test_login_and_me_flags_are_read_from_database(self):
  u=row(UserID=2,Username='loan',PasswordHash='mock',FullName='Loan',Email='loan@example.test',Role='TRADER',TraderID=42,IsActive=True,TraderIsActive=True,CanViewDashboard=True,CanEditMasterData=True)
  with TestClient(app) as client,patch.object(auth,'get_connection',return_value=Conn(Cursor([((),[u])]))),patch.object(auth,'verify_password',return_value=True),patch.object(auth,'create_access_token',return_value='token'):
   r=client.post('/api/auth/login',data={'username':'loan','password':'test'})
   self.assertEqual(r.status_code,200,r.text)
   self.assertTrue(r.json()['user']['can_view_dashboard'])
   self.assertTrue(r.json()['user']['can_edit_master_data'])
  with TestClient(app) as client,patch.object(deps,'get_connection',return_value=Conn(Cursor([((),[u])]))),patch.object(deps,'decode_access_token',return_value={'sub':'2'}):
   r=client.get('/api/auth/me',headers={'Authorization':'Bearer token'})
   self.assertEqual(r.status_code,200,r.text)
   self.assertTrue(r.json()['can_view_dashboard'])
   self.assertTrue(r.json()['can_edit_master_data'])
   self.assertEqual(r.json()['role'],'TRADER')

class WeeklySnapshotTests(unittest.TestCase):
 def tearDown(self):
  app.dependency_overrides.clear()
 def test_dropdown_only_headers(self):
  app.dependency_overrides[get_current_user]=lambda:LOAN
  c=Cursor([(('WeekStartDate','WindowStart'),[(date(2026,12,21),date(2026,12,1)),(date(2026,11,30),date(2026,11,1))])])
  conn=Conn(c)
  with TestClient(app) as client,patch.object(coverage,'get_connection',return_value=conn):
   response=client.get('/api/coverage/weekly-snapshots')
  self.assertEqual(response.status_code,200)
  self.assertEqual([r['WeekStartDate'] for r in response.json()['snapshots']],['2026-12-21','2026-11-30'])
  self.assertNotIn('FactCoverageSnapshot',c.calls[0][0])
  self.assertIn('ORDER BY WeekStartDate DESC',c.calls[0][0])
  self.assertTrue(conn.closed)
 def test_selected_week_full_historical_window_trader_scope(self):
  week=date(2025,11,3);old_month=date(2025,11,1)
  app.dependency_overrides[get_current_user]=lambda:LOAN
  cursor=Cursor([
   (('SnapshotID','WeekStartDate','WindowStart','WindowEnd'),[(10,week,old_month,date(2026,11,1))]),
   (('GroupRegionID','CommodityID','DeliveryMonth','TotalDemand','CoveredMT'),[(1,1,old_month,Decimal('1200.000'),Decimal('0.000'))]),
   (('GroupRegionID','CommodityID','TraderName','Email'),[row(GroupRegionID=1,CommodityID=1,TraderName='Loan',Email='loan@example.test'),row(GroupRegionID=99,CommodityID=1,TraderName='Other',Email='other@example.test')])
  ])
  conn=Conn(cursor)
  with TestClient(app) as client,patch.object(coverage,'get_connection',return_value=conn):
   response=client.get('/api/coverage/weekly-snapshot?week_start=2025-11-03&commodity_code=corn')
  self.assertEqual(response.status_code,200,response.text)
  result=response.json()
  self.assertEqual(result['week_start'],week.isoformat())
  self.assertEqual(result['snapshot']['SnapshotID'],10)
  self.assertEqual(result['records'][0]['DeliveryMonth'],old_month.isoformat())
  self.assertEqual(float(result['records'][0]['CoveredMT']),0)
  self.assertEqual(float(result['records'][0]['TotalDemand']),1200)
  self.assertNotIn('RowVersion',result['records'][0])
  self.assertEqual(len(result['assignments']),1)
  sql,params=cursor.calls[0]
  self.assertEqual(params,(week,week,'CORN',42,'CORN',42))
  self.assertIn('a.TraderID=?',sql)
  self.assertIn('a.IsActive=1',sql)
  self.assertNotIn('DeliveryMonth BETWEEN',sql)
  self.assertTrue(conn.closed and not conn.committed)
 def test_no_snapshot_no_fallback(self):
  app.dependency_overrides[get_current_user]=lambda:USER
  cursor=Cursor([(('SnapshotID',),[])])
  with TestClient(app) as client,patch.object(coverage,'get_connection',return_value=Conn(cursor)):
   response=client.get('/api/coverage/weekly-snapshot?week_start=2026-12-21&commodity_code=SBM')
  self.assertEqual(response.status_code,404)
  self.assertNotIn('a.TraderID=?',cursor.calls[0][0])
 def test_invalid_week_and_viewer_denied(self):
  app.dependency_overrides[get_current_user]=lambda:USER
  with TestClient(app) as client,patch.object(coverage,'get_connection') as db:
   self.assertEqual(client.get('/api/coverage/weekly-snapshot?week_start=2026-12-22&commodity_code=CORN').status_code,422)
   self.assertEqual(client.get('/api/coverage/weekly-snapshot?commodity_code=CORN').status_code,422)
   app.dependency_overrides[get_current_user]=lambda:{**USER,'role':'VIEWER'}
   self.assertEqual(client.get('/api/coverage/weekly-snapshots').status_code,403)
   self.assertEqual(client.get('/api/coverage/weekly-snapshot?week_start=2026-12-21&commodity_code=CORN').status_code,403)
   db.assert_not_called()

if __name__=='__main__':unittest.main(verbosity=2)
