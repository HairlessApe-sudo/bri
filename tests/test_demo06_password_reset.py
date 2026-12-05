"""Offline exact-account operator reset tests; never load live credential helpers."""
import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('demo06_reset',ROOT/'scripts/demo06/password_reset.py')
assert spec is not None and spec.loader is not None
m=importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
PASSWORD='Fixture-Only-New-Password-42!'

def user():
    return dict(id=m.USER,email=m.EMAIL,email_confirmed_at='2026-12-01T09:06:50Z',confirmed_at='2026-12-01T09:06:50Z',
                factors=[dict(id='10000000-0000-4000-8000-000000000001',factor_type='totp',status='verified',created_at='2026-12-01T09:08:50Z')],
                is_anonymous=False,banned_until=None,updated_at='before')

def database():
    return dict(project=m.PROJECT,database='postgres',owner='postgres',tls=True,executor_retired=True,
                permits=0,appointments=0,native_links=0,sessions=0,refresh_tokens=0)

class API:
    def __init__(self):self.current=user();self.calls=[];self.fail=False;self.drift=False
    def __call__(self,method,body=None):
        self.calls.append((method,copy.deepcopy(body)))
        if method=='PUT':
            if self.fail:raise TimeoutError(PASSWORD)
            if self.drift:self.current['factors'][0]['id']='20000000-0000-4000-8000-000000000002'
            self.current['updated_at']='after'
        return copy.deepcopy(self.current)

class UI:
    def __init__(self):self.values=[PASSWORD,PASSWORD];self.output=[];self.consent='RESET PASSWORD '+m.USER
    def hidden(self,prompt):return self.values.pop(0)
    def say(self,value):self.output.append(value)
    def confirm(self,prompt):return self.consent

class ResetTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.state=Path(self.tmp.name);self.api=API();self.ui=UI()
    def run_reset(self,read=database):return m.reset(self.api,self.ui,self.state,read)
    def test_exact_password_only_put_independent_readback_receipt_no_secrets(self):
        receipt=self.run_reset()
        self.assertEqual(self.api.calls,[('GET',None),('GET',None),('PUT',{'password':PASSWORD}),('GET',None)])
        self.assertTrue(receipt['provider_update_acknowledged'])
        self.assertTrue(receipt['sessions_and_refreshability_cleared'])
        self.assertFalse(receipt['password_login_verified'])
        for p in self.state.iterdir():
            self.assertNotIn(PASSWORD,p.read_text());self.assertNotIn('sb_secret_',p.read_text())
            self.assertEqual(p.stat().st_mode&0o777,0o600)
        self.assertNotIn(PASSWORD,' '.join(self.ui.output))
    def test_wrong_identity_confirmation_factor_or_ban_blocks_before_put(self):
        for field,value in [('id','20000000-0000-4000-8000-000000000002'),('email','other@example.test'),('email_confirmed_at',None),('factors',[]),('banned_until','future')]:
            with self.subTest(field=field):
                self.api.current=user();self.api.current[field]=value
                with self.assertRaises(m.Stop):self.run_reset()
                self.assertFalse(any(a=='PUT' for a,_ in self.api.calls));self.assertFalse((self.state/'attempt.json').exists())
    def test_mismatch_weak_input_and_wrong_consent_do_not_mutate(self):
        for values,consent in [([PASSWORD,'different'],self.ui.consent),(['short','short'],self.ui.consent),([PASSWORD,PASSWORD],'yes')]:
            with self.subTest(consent=consent,matching=values[0]==values[1]):
                self.ui.values=values.copy();self.ui.consent=consent
                with self.assertRaises(m.Stop):self.run_reset()
                self.assertFalse(any(a=='PUT' for a,_ in self.api.calls));self.assertFalse((self.state/'attempt.json').exists())
    def test_no_password_normalization(self):
        value=' '+PASSWORD+' ';self.ui.values=[value,value];self.run_reset()
        self.assertEqual(next(b for a,b in self.api.calls if a=='PUT'),{'password':value})
    def test_ambiguous_write_retains_journal_and_blocks_retry(self):
        self.api.fail=True
        with self.assertRaises(TimeoutError):self.run_reset()
        self.assertTrue((self.state/'attempt.json').exists());self.assertFalse((self.state/'receipt.json').exists())
        self.api.fail=False;self.ui.values=[PASSWORD,PASSWORD]
        with self.assertRaises(m.Stop):self.run_reset()
        self.assertEqual(sum(a=='PUT' for a,_ in self.api.calls),1)
    def test_success_is_not_replayed(self):
        self.run_reset()
        with self.assertRaises(m.Stop):self.run_reset()
        self.assertEqual(sum(a=='PUT' for a,_ in self.api.calls),1)
    def test_factor_drift_after_update_stops_without_receipt(self):
        self.api.drift=True
        with self.assertRaises(m.Stop):self.run_reset()
        self.assertTrue((self.state/'attempt.json').exists());self.assertFalse((self.state/'receipt.json').exists())
    def test_preflight_scope_or_executor_authority_blocks_mutation(self):
        for field,value in [('project','wrong'),('database','wrong'),('owner','bri_app'),('tls',False),('executor_retired',False),('permits',1),('appointments',1),('native_links',1)]:
            with self.subTest(field=field):
                state=database();state[field]=value
                with self.assertRaises(m.Stop):self.run_reset(lambda:state)
                self.assertFalse(any(a=='PUT' for a,_ in self.api.calls))
    def test_session_readback_must_be_clear_after_reset(self):
        n=0
        def read():
            nonlocal n
            n+=1;state=database()
            if n==3:state['sessions']=1
            return state
        with self.assertRaises(m.Stop):self.run_reset(read)
        self.assertFalse((self.state/'receipt.json').exists());self.assertEqual(sum(a=='PUT' for a,_ in self.api.calls),1)
    def test_readback_is_independent_not_only_ack(self):
        calls=0
        def api(method,body=None):
            nonlocal calls
            calls+=1;result=self.api(method,body)
            if calls==4:result['email']='changed@example.test'
            return result
        with self.assertRaises(m.Stop):m.reset(api,self.ui,self.state,database)
        self.assertFalse((self.state/'receipt.json').exists())
    def test_transport_only_exposes_exact_get_or_password_only_put(self):
        class Frozen:
            def req(self,*args,**kwargs):return 200,user(),{}
        api=m.AdminTransport(Frozen())
        self.assertEqual(api('GET')['id'],m.USER)
        with self.assertRaises(m.Stop):api('DELETE')
        with self.assertRaises(m.Stop):api('PUT',{'password':PASSWORD,'email_confirm':True})
    def test_cli_help_does_not_report_private_failure(self):
        import subprocess,sys
        result=subprocess.run([sys.executable,'-IB',str(ROOT/'scripts/demo06/password_reset.py'),'--help'],capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0)
        self.assertNotIn('STOP',result.stderr)
    def test_terminal_guard_refuses_agent_pipes_before_helper_loading(self):
        with patch.object(m.sys.stdin,'isatty',return_value=False),patch.object(m,'load_helpers',side_effect=AssertionError('must not load')):
            with self.assertRaises(m.Stop):m.main(['reset'])

if __name__=='__main__':unittest.main()
