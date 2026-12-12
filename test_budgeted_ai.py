import tempfile,unittest
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
import budgeted_ai as ai

class BudgetTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'spend.sqlite'
 def tearDown(self): self.tmp.cleanup()
 def test_cap_concurrent(self):
  def call(_):
   try: ai.reserve(self.path,ai.CAP//3);return True
   except ai.BudgetExceeded:return False
  with ThreadPoolExecutor(max_workers=8) as pool:
   self.assertEqual(sum(pool.map(call,range(12))),3)
  self.assertLessEqual(ai.status(self.path)['accountedEur'],5)
 def test_failure_retains_reservation(self):
  def fail(payload): raise TimeoutError()
  with self.assertRaises(ai.ProviderUnavailable):ai.synthesize('pregunta',[],[],'fake',self.path,fail)
  self.assertGreater(ai.status(self.path)['accountedEur'],0)
 def test_block_before_network(self):
  ai.reserve(self.path,ai.CAP)
  def fail(payload):self.fail('Network called despite exhausted budget')
  with self.assertRaises(ai.BudgetExceeded):ai.synthesize('x',[],[],'fake',self.path,fail)
 def test_usage_settlement_persists(self):
  def response(payload):return {'choices':[{'message':{'content':'Respuesta'}}],'usage':{'prompt_tokens':100,'completion_tokens':20}}
  self.assertEqual(ai.synthesize('x',[],[],'fake',self.path,response),'Respuesta')
  db=ai.connect(self.path)
  try: self.assertEqual(db.execute('SELECT SUM(amount) FROM ai_spend').fetchone()[0],540000)
  finally: db.close()
 def test_month_reset_not_old_reservation_release(self):
  with patch.object(ai,'month_key',return_value='2026-12'):ai.reserve(self.path,ai.CAP)
  with patch.object(ai,'month_key',return_value='2027-01'):self.assertEqual(ai.status(self.path)['accountedEur'],0)
 def test_missing_usage_keeps_reserve(self):
  ai.synthesize('x',[],[],'fake',self.path,lambda p:{'choices':[{'message':{'content':'ok'}}]})
  self.assertGreater(ai.status(self.path)['accountedEur'],0.002)
 def test_history_limits(self):
  rows=ai.history_messages([{'role':'system','text':'bad'}]+[{'role':'user','text':'x'*3000}]*10)
  self.assertEqual(len(rows),6);self.assertEqual(len(rows[0]['content']),1600)
if __name__=='__main__':unittest.main()
