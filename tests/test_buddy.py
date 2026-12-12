import unittest

from brain.buddy_gate import BuddyGate


class TestBuddyGate(unittest.TestCase):
    def setUp(self):
        self.gate = BuddyGate("buddy")

    def test_ignores_until_wake(self):
        turn = self.gate.feed("echo salam")
        self.assertEqual(turn.kind, "ignore")
        self.assertFalse(self.gate.armed)

    def test_buddy_in_the_middle_does_not_wake(self):
        turn = self.gate.feed("please buddy open this")
        self.assertEqual(turn.kind, "ignore")

    def test_wake_then_task_then_sleep(self):
        wake = self.gate.feed("BUDDY")
        self.assertEqual(wake.kind, "listen")
        self.assertTrue(self.gate.armed)
        task = self.gate.feed("echo salam")
        self.assertEqual(task.kind, "run")
        self.assertEqual(task.command, "echo salam")
        self.assertFalse(self.gate.armed)
        again = self.gate.feed("echo again")
        self.assertEqual(again.kind, "ignore")

    def test_wake_with_task_on_same_line(self):
        turn = self.gate.feed("hey buddy, echo salam")
        self.assertEqual(turn.kind, "run")
        self.assertEqual(turn.command, "echo salam")
        self.assertFalse(self.gate.armed)

    def test_cancel_while_armed(self):
        self.gate.feed("ok buddy")
        turn = self.gate.feed("bas")
        self.assertEqual(turn.kind, "cancel")
        self.assertFalse(self.gate.armed)

    def test_exit_always_works(self):
        self.assertEqual(self.gate.feed("exit").kind, "exit")
        self.gate.feed("buddy")
        self.assertEqual(self.gate.feed("quit").kind, "exit")
        self.assertFalse(self.gate.armed)
