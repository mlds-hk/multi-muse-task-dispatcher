#!/usr/bin/env python3
"""Tests for checker.py. Run: python3 -m unittest discover tests -v
(from the checker/ directory). No network: collect() is stubbed."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import checker


class CheckerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = {"bridge_url": "http://127.0.0.1:8790", "agent_id": "B",
                    "wake_command": "true",
                    "state_file": os.path.join(self.tmp, "state.json")}
        self.items = {}
        self.woken = []
        checker.collect = lambda url: dict(self.items)
        checker.wake = lambda cfg, new: self.woken.append(new)

    def test_new_item_wakes_once_then_dedupes(self):
        self.items = {"pending:TASK-1": {"kind": "pending", "task_id": "TASK-1"}}
        self.assertEqual(len(checker.poll_once(self.cfg)), 1)
        self.assertEqual(len(self.woken), 1)
        self.assertEqual(checker.poll_once(self.cfg), [])
        self.assertEqual(len(self.woken), 1)

    def test_item_leaving_and_returning_wakes_again(self):
        item = {"pending:TASK-1": {"kind": "pending", "task_id": "TASK-1"}}
        self.items = dict(item)
        checker.poll_once(self.cfg)
        self.items = {}
        checker.poll_once(self.cfg)
        self.items = dict(item)
        self.assertEqual(len(checker.poll_once(self.cfg)), 1)

    def test_dry_run_does_not_advance_state(self):
        self.items = {"report:7": {"kind": "report", "task_id": "TASK-1", "seq": 7}}
        self.assertEqual(len(checker.poll_once(self.cfg, dry_run=True)), 1)
        self.assertFalse(os.path.exists(self.cfg["state_file"]))
        self.assertEqual(self.woken, [])

    def test_baseline_marks_seen_without_waking(self):
        self.items = {"pending:TASK-1": {"kind": "pending", "task_id": "TASK-1"}}
        self.assertEqual(checker.poll_once(self.cfg, baseline=True), [])
        self.assertEqual(self.woken, [])
        self.assertEqual(checker.poll_once(self.cfg), [])


if __name__ == "__main__":
    unittest.main()
