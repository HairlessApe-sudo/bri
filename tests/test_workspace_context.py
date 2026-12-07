import unittest
from unittest.mock import patch
from bri.access.policy import Principal,AccessGrant
from test_remote_auth_api import make_app,AUTH_USER_ID,TENANT_ID

class WorkspaceContextTests(unittest.TestCase):
 def test_platform_context_does_not_infer_customer_or_financial_permissions(self):
  p=Principal(AUTH_USER_ID,frozenset(),(),platform_superadmin=True)
  client,_,db=make_app(principal=p)
  with patch.object(db,'read_noordlicht_status',create=True,return_value=('not-activated','below-floor')):
   response=client.get('/v1/me/workspaces',headers={'Authorization':'Bearer valid-supabase-token'})
  self.assertEqual(response.status_code,200)
  self.assertEqual(response.json()['authorization'],{'platform_administrator':True,'customers':[]})
  self.assertIn('no-store',response.headers['cache-control'])
 def test_customer_context_contains_only_effective_own_permissions(self):
  p=Principal(AUTH_USER_ID,frozenset({TENANT_ID}),(AccessGrant(TENANT_ID,'knowledge:read','unit'),),role_bindings=((TENANT_ID,'user'),))
  client,_,_=make_app(principal=p)
  response=client.get('/v1/me/workspaces',headers={'Authorization':'Bearer valid-supabase-token'})
  self.assertEqual(response.status_code,200)
  self.assertEqual(response.json()['authorization'],{'platform_administrator':False,'customers':[{'tenant_id':TENANT_ID,'administrator':False,'permissions':['knowledge:read']}]})
 def test_context_retains_session_assignment_and_scope_checks(self):
  p=Principal(AUTH_USER_ID,frozenset({TENANT_ID}),())
  for options,status in [({'principal':None},403),({'principal':p,'active_session':False},401)]:
   client,_,_=make_app(**options)
   self.assertEqual(client.get('/v1/me/workspaces',headers={'Authorization':'Bearer valid-supabase-token'}).status_code,status)
  client,_,db=make_app(principal=p);db.operational=False
  self.assertEqual(client.get('/v1/me/workspaces',headers={'Authorization':'Bearer valid-supabase-token'}).status_code,403)
  self.assertEqual(client.get('/v1/me/workspaces?tenant_id=other',headers={'Authorization':'Bearer valid-supabase-token'}).status_code,400)

if __name__=='__main__':unittest.main()
