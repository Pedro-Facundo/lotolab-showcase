import unittest
from lotolab.research.shadow_audit_view import render_shadow_audit

class ShadowViewTest(unittest.TestCase):
    def test_empty_and_escape(self):
        rendered = render_shadow_audit({"plan":"<script>alert(1)</script>","evaluated":0})
        self.assertIn("Auditoria científica V2",rendered)
        self.assertIn("&lt;script&gt;",rendered)
        self.assertNotIn("<script>",rendered)
        self.assertIn("Sem dinheiro real",rendered)

    def test_portfolio_values(self):
        rendered = render_shadow_audit({"portfolio":{"rates":{"11":0.31},"null_rates":{"11":0.39},
                                                      "mean_best_hits":10.14,"null_mean_best_hits":10.3}})
        self.assertIn("31,00%",rendered)
        self.assertIn("39,00%",rendered)
        self.assertIn("-8,00 pp",rendered)

if __name__ == "__main__":
    unittest.main()
