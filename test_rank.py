import unittest
from rank import *
class TestRanking(unittest.TestCase):
    def test_packet_loss(self):
        self.assertEqual(sample({'sent':2,'result':[{'rtt':10},{'x':'*'}]}),([10.0],1,2))
        self.assertIsNone(sample({'sent':1,'result':[{'error':'local error'}]}))
    def test_rank_and_coverage(self):
        meta={i:{'asn':1 if i<3 else 2 if i<6 else 3,'prefix':f'192.0.{i}.0/24'} for i in range(7)}
        cells={(i,m,0):[([10 if i<3 else 30],0,1)]*180 for i in meta for m in TARGETS}
        rs=evaluate(meta,cells,0,DAY)
        self.assertEqual([r['rank'] for r in rs],[1,2,None]);self.assertEqual(rs[0]['asn'],1)
        del cells[(0,1001,0)]
        rs=evaluate(meta,cells,0,DAY);self.assertTrue(all(r['rank'] is None for r in rs))
    def test_full_loss_not_winner(self):
        meta={i:{'asn':1 if i<3 else 2,'prefix':str(i)} for i in range(6)}
        cells={(i,m,0):[([],1,1) if i<3 else ([20],0,1)]*180 for i in meta for m in TARGETS}
        self.assertTrue(all(r['rank'] is None for r in evaluate(meta,cells,0,DAY)))
    def test_ties(self):
        meta={i:{'asn':1 if i<3 else 2,'prefix':str(i)} for i in range(6)}
        cells={(i,m,0):[([20],0,1)]*180 for i in meta for m in TARGETS}
        self.assertEqual([r['rank'] for r in evaluate(meta,cells,0,DAY)],[1,1])

class TestIPv6(unittest.TestCase):
    def test_ipv6_panel(self):
        self.assertEqual(set(target_panel(6)), {2001,2004,2005,2008})
        meta={i:{'asn':1 if i<3 else 2,'prefix':f'2001:db8:{i}::/48'} for i in range(6)}
        cells={(i,m,0):[([10 if i<3 else 30],0,1)]*180 for i in meta for m in target_panel(6)}
        self.assertEqual([r['rank'] for r in evaluate(meta,cells,0,DAY,af=6)],[1,2])
        self.assertTrue(all(r['rank'] is None for r in evaluate(meta,cells,0,DAY,af=4)))
if __name__=='__main__':unittest.main()
