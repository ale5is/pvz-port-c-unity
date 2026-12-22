"""Regression tests for required Frame gate readiness."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from android5_frame_gate_contract import required_frame_gate_blockers


class RequiredFrameGateTests(unittest.TestCase):
    def test_title_panorama_rejection_is_a_readiness_blocker(self):
        source = 'let unsupported = if frame.title { Some("title panorama frames") } else { None };'
        blockers = required_frame_gate_blockers(source)
        self.assertEqual(len(blockers), 1)
        self.assertIn("Frame.title", blockers[0])

    def test_removing_title_gate_without_a_native_pass_is_not_enough(self):
        source = "let unsupported = None;"
        self.assertTrue(required_frame_gate_blockers(source))

    def test_wired_native_title_pass_without_rejection_is_accepted(self):
        source = "let unsupported = None; if frame_title { self.renderer.draw_title_panorama(&panorama, frame.yaw, frame.pitch)?; }"
        self.assertEqual(required_frame_gate_blockers(source), [])

    def test_title_pass_does_not_override_a_remaining_fail_closed_gate(self):
        source = 'let unsupported = if frame.title { Some("title panorama frames") } else { None }; if frame_title { self.renderer.draw_title_panorama(&panorama, frame.yaw, frame.pitch)?; }'
        self.assertTrue(required_frame_gate_blockers(source))


if __name__ == "__main__":
    unittest.main()