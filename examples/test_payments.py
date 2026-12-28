# ABOUTME: Reproduces a double credit when the same payment arrives twice.
# ABOUTME: Checks balances in cents so independent payments of equal value still count.

import sqlite3
import unittest

from payments import handle, setup


class PaymentTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        setup(self.db)

    def balance(self):
        row = self.db.execute("SELECT balance FROM accounts WHERE id = 1").fetchone()
        return row[0]

    def test_retry(self):
        handle(self.db, "evt_42", 1, 5000)
        handle(self.db, "evt_42", 1, 5000)
        self.assertEqual(self.balance(), 5000)

    def test_distinct_payments(self):
        handle(self.db, "evt_42", 1, 5000)
        handle(self.db, "evt_43", 1, 5000)
        self.assertEqual(self.balance(), 10000)
