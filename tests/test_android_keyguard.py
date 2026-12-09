"""Wake-time keyguard checks without a physical Android phone."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from phone_harness.android import Android  # noqa: E402


class Keyguard(unittest.TestCase):
    def phone(self, policy, unlock_after=None, asleep=False):
        phone = Android.__new__(Android)
        phone._gate_at = 0
        calls, reads = [], 0

        def shell(command):
            nonlocal reads
            calls.append(command)
            if command.startswith("dumpsys power"):
                awake = not asleep or "input keyevent KEYCODE_WAKEUP" in calls
                return "mWakefulness=" + ("Awake" if awake else "Asleep")
            if command == "dumpsys window policy":
                return policy
            if command.startswith("dumpsys window"):
                reads += 1
                locked = unlock_after is None or reads < unlock_after
                return f"isKeyguardShowing={str(locked).lower()}"
            return ""

        phone._sh = shell
        return phone, calls

    @patch("phone_harness.android.time.sleep")
    def test_wake_dismisses_nonsecure_keyguard_and_waits(self, sleep):
        phone, calls = self.phone("  secure=false\n", unlock_after=4, asleep=True)
        phone._gate()
        self.assertEqual(calls.count("input keyevent KEYCODE_WAKEUP"), 1)
        self.assertEqual(calls.count("wm dismiss-keyguard"), 1)
        self.assertGreater(phone._gate_at, 0)
        self.assertGreaterEqual(sleep.call_count, 3)

    def test_secure_keyguard_is_never_dismissed(self):
        phone, calls = self.phone("  secure=true\n")
        with self.assertRaisesRegex(RuntimeError, "locked"):
            phone._gate()
        self.assertNotIn("wm dismiss-keyguard", calls)
        self.assertEqual(phone._gate_at, 0)

    def test_missing_or_ambiguous_security_is_not_dismissed(self):
        for policy in ("", "secure=unknown\n", "secure=false\nsecure=true\n"):
            with self.subTest(policy=policy):
                phone, calls = self.phone(policy)
                with self.assertRaisesRegex(RuntimeError, "locked"):
                    phone._gate()
                self.assertNotIn("wm dismiss-keyguard", calls)

    @patch("phone_harness.android.time.sleep")
    def test_failed_dismissal_is_bounded_and_still_blocks(self, sleep):
        phone, calls = self.phone("secure=false\n")
        with self.assertRaisesRegex(RuntimeError, "locked"):
            phone._gate()
        self.assertEqual(calls.count("wm dismiss-keyguard"), 1)
        self.assertEqual(sleep.call_count, 15)
        self.assertEqual(phone._gate_at, 0)

    def test_unlocked_phone_needs_no_policy_check(self):
        phone, calls = self.phone("secure=true\n", unlock_after=1)
        phone._gate()
        self.assertNotIn("wm dismiss-keyguard", calls)
        self.assertNotIn("dumpsys window policy", calls)

    def test_policy_command_failure_propagates(self):
        phone, calls = self.phone("secure=false\n")
        original_shell = phone._sh

        def shell(command):
            if command == "dumpsys window policy":
                raise RuntimeError("adb unavailable")
            return original_shell(command)

        phone._sh = shell
        with self.assertRaisesRegex(RuntimeError, "adb unavailable"):
            phone._gate()
        self.assertNotIn("wm dismiss-keyguard", calls)


if __name__ == "__main__":
    unittest.main()
