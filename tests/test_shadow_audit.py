import copy
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from lotolab.research.shadow_audit import audit, rows_from_db


def rows():
    return [
        {"competition_plan": "v", "model_identity": name, "target_contest": t,
         "training_end_contest": t-1, "numbers": list(range(1, 16)),
         "actual_numbers": list(range(1, 16)), "hits": 15}
        for t in (10,11,12) for name in ("a@1","b@1")
    ]


class ShadowAuditTest(unittest.TestCase):
    def test_duplicates_and_reproducible_null(self):
        r = audit(rows(), plan="v", simulations=100, seed=42)
        self.assertEqual(r, audit(rows(), plan="v", simulations=100, seed=42))
        self.assertEqual(r["evaluated"], 6)
        self.assertEqual(r["pairs"][0]["identical"], 3)
        self.assertIsNone(r["pairs"][0]["hit_correlation"])
        self.assertEqual(r["portfolio"]["unique_counts"], {1:3})
        self.assertEqual(r["portfolio"]["best_hit_counts"], {15:3})
        self.assertFalse(r["real_money_authorized"])

    def test_partial_contests_and_pending(self):
        data = rows()[:-1]
        pending = copy.deepcopy(data[0])
        pending.update(target_contest=13, training_end_contest=12, hits=None, actual_numbers=None)
        r = audit(data+[pending], plan="v", simulations=10)
        self.assertEqual(r["complete_contests"], 2)
        self.assertEqual(r["incomplete_contests"], 1)
        self.assertEqual(r["pending"], 1)

    def test_invalid_input(self):
        for field,value in [("hits",14),("training_end_contest",10),("numbers",[1]*15)]:
            with self.subTest(field=field):
                data = rows()
                data[0][field] = value
                with self.assertRaises(ValueError):
                    audit(data, plan="v", simulations=10)

    def test_conflicting_results_and_duplicates(self):
        data = rows()
        data[1].update(actual_numbers=list(range(2,17)), hits=14)
        with self.assertRaises(ValueError):
            audit(data, plan="v", simulations=10)
        with self.assertRaises(ValueError):
            audit(rows()+[rows()[0]], plan="v", simulations=10)

    def test_db_adapter_readonly_and_plan_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "lab.db"
            conn = sqlite3.connect(db)
            conn.executescript("""
            CREATE TABLE shadow_predictions (
                payload_hash TEXT, target_contest INT, training_end_contest INT,
                model_id TEXT, model_version TEXT, numbers_json TEXT, metadata_json TEXT);
            CREATE TABLE shadow_evaluations (
                prediction_hash TEXT, actual_numbers_json TEXT, hits INT);
            """)
            nums = json.dumps(list(range(1,16)))
            conn.execute("INSERT INTO shadow_predictions VALUES (?,?,?,?,?,?,?)",
                         ("x",10,9,"a","1",nums,json.dumps({"competition_plan":"v"})))
            conn.execute("INSERT INTO shadow_predictions VALUES (?,?,?,?,?,?,?)",
                         ("y",10,9,"manual:b","1",nums,json.dumps({"competition_plan":"v"})))
            conn.execute("INSERT INTO shadow_evaluations VALUES (?,?,?)",("x",nums,15))
            conn.commit()
            conn.close()
            before = db.read_bytes()
            data = rows_from_db(db)
            self.assertEqual(len(data),1)
            self.assertEqual(audit(data,plan="v",simulations=10)["evaluated"],1)
            self.assertEqual(audit(data,plan="other",simulations=10)["verdict"],"INSUFFICIENT_DATA")
            self.assertEqual(db.read_bytes(),before)

if __name__ == "__main__":
    unittest.main()
