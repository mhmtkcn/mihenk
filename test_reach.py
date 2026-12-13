import unittest
from reach import compare, source_panel, city_key, ip, ref_id, DAY, BUCKET

class ReachTests(unittest.TestCase):
    def setUp(self):
        self.targets=[{"id":10,"asn":7195},{"id":20,"asn":174}]
        self.sources=[{"probe":i,"asn":100+i} for i in range(1,4)]
        self.obs={a["id"]:{(s["probe"],b):[([10 if a["id"]==10 else 20],0,1)]*3
                            for s in self.sources for b in range(DAY//BUCKET)}
                  for a in self.targets}
    def test_fastest(self):
        v=compare(self.targets,self.sources,self.obs,0,DAY)
        self.assertEqual(v["status"],"experimental_comparison")
        self.assertEqual([r["asn"] for r in v["rows"]],[7195,174])
        self.assertEqual(v["coverage"]["matched_sources"],3)
    def test_unmatched_source(self):
        self.obs[20]={k:v for k,v in self.obs[20].items() if k[0]!=1}
        self.assertEqual(compare(self.targets,self.sources,self.obs,0,DAY)["status"],"insufficient_matched_sources")
    def test_missing_is_not_loss(self):
        del self.obs[20][1,0]
        v=compare(self.targets,self.sources,self.obs,0,DAY)
        self.assertEqual(v["coverage"]["matched_half_hours"],143)
        self.assertEqual(v["rows"][0]["loss_pct"],0)
    def test_loss_disqualifies(self):
        for k in self.obs[10]: self.obs[10][k]=[([],1,1)]*3
        v=compare(self.targets,self.sources,self.obs,0,DAY)
        self.assertEqual(v["status"],"no_rank")
        a=next(r for r in v["rows"] if r["asn"]==7195)
        self.assertEqual(a["loss_pct"],100)
        self.assertIsNone(a["median_rtt_ms"])
    def test_exclude_competitors_and_duplicate_asns(self):
        a=[{"country":"BR","asn":7195,"id":1},{"country":"BR","asn":100,"id":2},
           {"country":"BR","asn":100,"id":3},{"country":"BR","asn":101,"id":4}]
        self.assertEqual({x["asn"] for x in source_panel(a,["BR"],{7195},8)["BR"]},{100,101})
    def test_parse(self):
        self.assertEqual(city_key("São Paulo"),"sao paulo")
        self.assertIsNone(ip("127.0.0.1",4))
        self.assertIsNone(ip("224.0.0.1",4))
        self.assertEqual(ref_id("https://atlas.ripe.net/api/v2/measurements/123/"),123)
    def test_single_destination(self):
        self.assertEqual(compare(self.targets[:1],self.sources,self.obs,0,DAY)["status"],"insufficient_destinations")
if __name__ == "__main__": unittest.main()
