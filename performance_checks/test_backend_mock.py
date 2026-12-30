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
if __name__=='__main__':unittest.main(verbosity=2)
