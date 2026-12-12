import unittest
from grounded_chat import rank_content, extractive_answer

def chunk(text, **metadata):
    return {'text': text, 'metadata': metadata}

class GroundedChatTests(unittest.TestCase):
    def test_inventory_is_not_knowledge(self):
        rows=[chunk('Manual disilicato.txt 123 bytes',record_type='Inventario documental'),chunk('El disilicato de litio contiene cristales en una matriz vítrea.',source_name='Materiales')]
        got=rank_content('disilicato',rows,['disilicato'])
        self.assertEqual(len(got),1)
        answer=extractive_answer('disilicato',got,['disilicato'])
        self.assertIn('matriz vítrea',answer)
        self.assertIn('[1] Materiales',answer)
        self.assertNotIn('Manual',answer)
    def test_unrelated_neighbours_are_rejected(self):
        self.assertEqual(rank_content('zirconia',[chunk('Contrato de alquiler de oficinas.')],['zirconia']),[])
    def test_no_canned_recipe(self):
        answer=extractive_answer('dame una receta A2',[],['receta'])
        self.assertIn('No encuentro',answer)
        self.assertNotIn('Cervical',answer)
    def test_accents(self):
        rows=[chunk('La cerámica presenta propiedades ópticas dependientes del espesor.')]
        self.assertEqual(len(rank_content('ceramica',rows,['ceramica'])),1)
    def test_dedup_and_no_question_as_answer(self):
        row=chunk('¿Qué es el disilicato? El disilicato contiene una matriz vítrea y una fase cristalina.',source_name='Texto')
        answer=extractive_answer('disilicato',[row,row],['disilicato'])
        self.assertEqual(answer.count('fase cristalina'),1)
        self.assertNotIn('¿Qué es',answer)

if __name__ == '__main__': unittest.main()
