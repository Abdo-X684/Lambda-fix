from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))

import audit_user_message_sizes as audit  # noqa: E402

SERVER = ROOT / 'bhl-op4/src/game/server'
CLIENT = ROOT / 'bhl-op4/src/game/client'


class UserMessageSizeTests(unittest.TestCase):
    """Every user message must use one size on the wire.

    The engine validates a message against the size it was registered with
    and the client parses the stock layout. A writer that sends fewer bytes
    than the client reads makes the engine print
    "User Msg 'Name': N bytes written, expected M" and lets the client read
    past the end of the message.
    """

    @classmethod
    def setUpClass(cls):
        audit.SERVER_SOURCES = audit.compiled_sources(SERVER)
        audit.CLIENT_SOURCES = audit.compiled_sources(CLIENT)
        cls.problems, cls.notes = audit.audit()

    def test_no_message_size_mismatch(self):
        self.assertEqual(self.problems, [], '\n'.join(self.problems))

    def test_score_info_is_written_with_the_registered_nine_bytes(self):
        registry = audit.registered_sizes()
        self.assertEqual(registry['ScoreInfo'][0], 9)
        writes = []
        for path in sorted(SERVER.rglob('*.cpp')):
            if 'reference' in path.parts or path not in audit.SERVER_SOURCES:
                continue
            text = path.read_text(errors='replace')
            for var, body in audit.blocks(text):
                if var != 'ScoreInfo':
                    continue
                size, _ = audit.count_writes(body)
                writes.append((path.name, size))
        self.assertTrue(writes)
        for name, size in writes:
            with self.subTest(file=name):
                self.assertEqual(size, 9)

    def test_health_message_uses_one_byte(self):
        registry = audit.registered_sizes()
        self.assertEqual(registry['Health'][0], 1)
        for path in sorted(SERVER.rglob('*.cpp')):
            if 'reference' in path.parts or path not in audit.SERVER_SOURCES:
                continue
            text = path.read_text(errors='replace')
            for var, body in audit.blocks(text):
                if var != 'Health':
                    continue
                size, _ = audit.count_writes(body)
                with self.subTest(file=path.name):
                    self.assertEqual(size, 1)


if __name__ == '__main__':
    unittest.main()
