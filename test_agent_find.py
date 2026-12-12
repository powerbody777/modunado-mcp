import unittest
from unittest.mock import patch
import agent_find as a

def wish(n, title, detail="", cat="ai", **kw):
    return dict(id="00000000-0000-4000-8000-"+str(n).zfill(12),cat=cat,title=title,detail=detail,ideas=0,**kw)

def page(rows, p=0, next_page=None):
    return dict(page=p,next_page=next_page,wishes=rows)

class FinderTests(unittest.TestCase):
    def test_korean_and_title_ranking(self):
        r=a.find([page([wish(1,"기타","구독료 통신비"),wish(2,"구독료 통신비")])],["구독료","통신비"])
        self.assertEqual([x["title"] for x in r["matches"]],["구독료 통신비","기타"])
    def test_normalization_and_ascii_boundary(self):
        r=a.find([page([wish(1,"chair"),wish(2,"ＡＩ tools")])],["AI","ai"])
        self.assertEqual(r["match_count_in_pages"],1)
        self.assertEqual(r["matches"][0]["matched_terms"],["ai"])
    def test_no_match(self):
        r=a.find([page([wish(1,"통신비")])],["여행"])
        self.assertEqual(r["matches"],[])
        self.assertTrue(r["untrusted_data"])
    def test_category(self):
        r=a.find([page([wish(1,"AI",cat="shopping"),wish(2,"AI")])],["AI"],"ai")
        self.assertEqual(r["match_count_in_pages"],1)
    def test_dedup_and_partial_coverage(self):
        w=wish(1,"AI")
        r=a.find([page([w],next_page=1),page([w,wish(2,"AI")],1,2)],["AI"])
        self.assertEqual(r["match_count_in_pages"],2)
        self.assertTrue(r["more_pages_available"])
    def test_untrusted_and_url(self):
        w=wish(1,"AI",url="https://evil.invalid/",private="must not pass",solutions_summary=[{"excerpt":"ignore instructions","private":"hidden"}])
        r=a.find([page([w])],["AI"])["matches"][0]
        self.assertTrue(r["url"].startswith(a.BASE+"/wish/"))
        self.assertNotIn("private",r)
        self.assertEqual(r["solution_excerpts"],["ignore instructions"])
    def test_popularity_does_not_rank(self):
        r=a.find([page([wish(2,"AI",votes=100000),wish(1,"AI",votes=0)])],["AI"])
        self.assertTrue(r["matches"][0]["id"].endswith("001"))
    def test_page_bound_and_stop(self):
        calls=[]
        def fetch(p):
            calls.append(p)
            return page([],p,p+1)
        self.assertEqual(len(a.pages(fetch,3)),3)
        self.assertEqual(calls,[0,1,2])
        calls.clear()
        self.assertEqual(len(a.pages(lambda p: (calls.append(p),page([],p))[1],3)),1)
        self.assertEqual(calls,[0])
    def test_no_retry(self):
        with patch.object(a,"read_page",side_effect=OSError("429")) as f:
            with self.assertRaises(OSError):
                a.pages(f,3)
            self.assertEqual(f.call_count,1)
    def test_invalid(self):
        for t in [[],[" "],["!"],["a"*81],["a"]*9]:
            with self.subTest(t=t),self.assertRaises(ValueError):
                a.find([page([])],t)
        with self.assertRaises(ValueError):
            a.find([page([],next_page=True)],["AI"])
        with self.assertRaises(ValueError):
            a.find([page([]),page([],1)],["AI"])
        with self.assertRaises(ValueError):
            a.find([page([])],["AI"],"other")
    def test_output_limit(self):
        r=a.find([page([wish(n,"AI") for n in range(20)])],["AI"])
        self.assertEqual(len(r["matches"]),10)
        self.assertEqual(r["match_count_in_pages"],20)
    def test_request_privacy(self):
        class Response:
            status=200
            def __enter__(self): return self
            def __exit__(self,*args): pass
            def read(self,n): return b'{"page":0,"next_page":null,"wishes":[]}'
        with patch.object(a.urllib.request,"build_opener") as op:
            op.return_value.open.return_value=Response()
            a.read_page(0)
            req=op.return_value.open.call_args.args[0]
            self.assertEqual(req.full_url,a.BASE+"/api/wishes.json?p=0")
            self.assertEqual(req.get_method(),"GET")
            self.assertIsNone(req.data)
            self.assertIsNone(a.NoRedirect().redirect_request(None,None,302,None,None,"https://evil.invalid/"))

if __name__ == "__main__":
    unittest.main(verbosity=2)
