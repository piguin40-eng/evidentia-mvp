import unittest
from unittest.mock import patch
import server
import budgeted_ai

class ChatIntegration(unittest.TestCase):
 def setUp(self):
  self.chunk={'id':'1','text':'El disilicato de litio contiene cristales dispersos en una matriz vítrea.','metadata':{'record_id':'r','source_name':'Materiales'}}
  self.patches=[patch.object(server,'lexical_rag_chunks',return_value=[self.chunk]),patch.object(server,'compact_vector_rag_chunks',return_value=[]),patch.object(server,'records_by_ids',return_value=[{'id':'r'}]),patch.object(server,'ENABLE_CHROMA',False),patch.object(server,'chat_proof',return_value={'lowEvidence':False,'abstentionRequired':False}),patch.object(server,'ai_status',return_value={'active':True})]
  for p in self.patches:p.start();self.addCleanup(p.stop)
 def test_model_response_replaces_template_and_has_history(self):
  history=[{'role':'user','text':'disilicato'}]
  with patch.object(server,'openai_synthesize',return_value='Respuesta fundamentada [1]') as model:
   result=server.query_rag('¿Qué ventajas tiene el disilicato?',history=history)
   self.assertEqual(result['answer'],'Respuesta fundamentada [1]')
   self.assertEqual(model.call_args.args[2],history)
 def test_budget_error_visible(self):
  with patch.object(server,'openai_synthesize',side_effect=budgeted_ai.BudgetExceeded):
   result=server.query_rag('disilicato')
   self.assertEqual(result['errorCode'],'monthly_budget_exhausted')
 def test_provider_error_not_fake_answer(self):
  with patch.object(server,'openai_synthesize',side_effect=budgeted_ai.ProviderUnavailable):
   self.assertEqual(server.query_rag('disilicato')['errorCode'],'ai_unavailable')
 def test_no_evidence_no_model_call(self):
  with patch.object(server,'lexical_rag_chunks',return_value=[]),patch.object(server,'openai_synthesize') as model:
   result=server.query_rag('sin evidencia')
   model.assert_not_called();self.assertEqual(result['sources'],[])
if __name__=='__main__':unittest.main()
