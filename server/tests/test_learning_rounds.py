import json
import unittest
from dataclasses import asdict
from pathlib import Path

from app.core.learning_rounds import LearningProgress

FIXTURE = Path(__file__).with_name("fixtures") / "learning_session.json"


class LearningRoundTests(unittest.TestCase):
    def test_walkthrough(self) -> None:
        state = LearningProgress()
        items: set[str] = set()
        for step in json.loads(FIXTURE.read_text(encoding="utf-8")):
            with self.subTest(tab=step["tab"], action=step["action"]):
                match step["action"]:
                    case "start":
                        self.assertEqual(state, LearningProgress())
                    case "diagnose":
                        state = state.diagnose(len(step["probe_replies"]), step["level"])
                    case "capture":
                        state = state.capture()
                        items.add(step["item"])
                    case "fuse":
                        parents = set(step["parents"])
                        self.assertEqual(len(parents), 2)
                        self.assertTrue(parents <= items)
                        state = state.fuse()
                        items.add(step["item"])
                    case "ask_question":
                        state = state.ask_question()
                    case "debrief":
                        self.assertIn(step["item"], items)
                        state = state.debrief()
                    case "close_round":
                        state = state.close_round(step["level"])
                    case "submit":
                        self.assertIn(step["item"], items)
                        state = state.submit()
                    case "resume":
                        state = LearningProgress(**json.loads(json.dumps(asdict(state))))
                    case action:
                        self.fail(f"Unknown walkthrough action {action}")
                snapshot = asdict(state)
                self.assertEqual({key: snapshot[key] for key in step["expect"]}, step["expect"])
        self.assertEqual((state.round_no, state.phase), (3, "revealed"))
        with self.assertRaises(ValueError):
            state.submit()

    def test_limits_and_exempt_debrief(self) -> None:
        state = LearningProgress().diagnose(3, "NO_KNOWLEDGE")
        for _ in range(5):
            state = state.capture()
        with self.assertRaisesRegex(ValueError, "Photo allowance"):
            state.capture()
        for _ in range(3):
            state = state.ask_question()
        with self.assertRaisesRegex(ValueError, "Question allowance"):
            state.ask_question()
        state = state.fuse()
        with self.assertRaisesRegex(ValueError, "Fusion allowance"):
            state.fuse()
        self.assertEqual(state.debrief().questions, 3)

    def test_round_prerequisites_and_reveal_gate(self) -> None:
        state = LearningProgress()
        for count in [0, 1, 4]:
            with self.assertRaises(ValueError):
                state.diagnose(count, "NO_KNOWLEDGE")
        state = state.diagnose(2, "NO_KNOWLEDGE")
        with self.assertRaisesRegex(ValueError, "Discover an item"):
            state.debrief()
        state = state.capture().capture().debrief()
        with self.assertRaisesRegex(ValueError, "three photos"):
            state.close_round("SOME_KNOWLEDGE")
        state = state.capture()
        with self.assertRaisesRegex(ValueError, "latest clue"):
            state.close_round("SOME_KNOWLEDGE")
        state = state.debrief().close_round("SOME_KNOWLEDGE")
        with self.assertRaises(ValueError):
            state.diagnose(2, "KNOWLEDGEABLE")
        with self.assertRaisesRegex(ValueError, "needs a fusion"):
            state.capture().debrief().close_round("KNOWLEDGEABLE")
        with self.assertRaisesRegex(ValueError, "final_submission"):
            state.submit()
        state = state.fuse().debrief().close_round("KNOWLEDGEABLE")
        with self.assertRaisesRegex(ValueError, "latest clue"):
            state.close_round("KNOWLEDGEABLE")
        with self.assertRaises(ValueError):
            state.submit()
