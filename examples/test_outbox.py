# ABOUTME: Exercises Undo and worker claims without sending real email.
# ABOUTME: Explicit times in seconds make the deadline test deterministic.

import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from outbox import claim, schedule, setup, undo


class OutboxTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.path = Path(folder) / "mail.db"
        self.db = self.enterContext(closing(sqlite3.connect(self.path)))
        setup(self.db)
        schedule(self.db, draft_id=1, now=0)

    def test_undo_before_deadline(self):
        self.assertFalse(claim(self.db, 1, now=9))
        self.assertTrue(undo(self.db, 1, now=9))
        self.assertFalse(claim(self.db, 1, now=11))

    def test_survives_tab_close(self):
        self.db.close()
        with closing(sqlite3.connect(self.path)) as worker:
            self.assertTrue(claim(worker, 1, now=11))

    def test_claim_at_deadline(self):
        self.assertFalse(undo(self.db, 1, now=10))
        self.assertTrue(claim(self.db, 1, now=10), "Worker must claim at 10s")
        self.assertFalse(claim(self.db, 1, now=10))
