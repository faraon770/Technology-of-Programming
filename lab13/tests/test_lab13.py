import unittest
from lab13 import stock_value, receive, sell, find, priority_tasks, undo_stack

class CollectionsTests(unittest.TestCase):
    def setUp(self): self.items={'A1':{'name':'iPhone','quantity':5,'price':100}}
    def test_value(self): self.assertEqual(stock_value(self.items),500)
    def test_receive(self): receive(self.items,'A1',2);self.assertEqual(self.items['A1']['quantity'],7)
    def test_sell(self): sell(self.items,'A1',3);self.assertEqual(self.items['A1']['quantity'],2)
    def test_insufficient(self):
        with self.assertRaises(ValueError): sell(self.items,'A1',6)
    def test_missing(self):
        with self.assertRaises(ValueError): receive(self.items,'missing',1)
    def test_find(self): self.assertEqual(len(find(self.items,'IPH')),1)
    def test_priority(self): self.assertEqual(priority_tasks(['a','b'],['urgent']),['urgent','a','b'])
    def test_empty_stack(self): self.assertIsNone(undo_stack([]))
if __name__=='__main__': unittest.main()
