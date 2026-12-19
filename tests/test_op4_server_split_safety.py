from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class Op4ServerSplitSafetyTests(unittest.TestCase):
    def test_rejected_split_never_reads_or_broadcasts_the_previous_vector_entry(self):
        source = (ROOT / "integration/op4_server/sr_server.cpp").read_text()
        body = source.split("void SplitNow(const char* map)", 1)[1].split(
            "void Command_Split()", 1
        )[0]

        append_check = body.index("g_Timer.SplitAt(map) < 0 || g_Timer.Splits().empty()")
        back_read = body.index("g_Timer.Splits().back()")
        self.assertLess(append_check, back_read)
        self.assertIn("if (split.map != map)", body)
        self.assertLess(back_read, body.index("BroadcastSplit(map, split)"))

    def test_split_failure_is_safe_in_no_exceptions_engine_build(self):
        core = (ROOT / "src/speedrun/sr_core.cpp").read_text()
        server = (ROOT / "integration/op4_server/sr_server.cpp").read_text()
        self.assertIn("#define SR_FAIL_RET(exc, msg, value) do { sr::detail::SetLastError(msg); return value; } while (0)", core)
        self.assertIn("if (g_Timer.SplitAt(map) < 0 || g_Timer.Splits().empty())", server)

        compiler = shutil.which("g++")
        if not compiler:
            self.skipTest("g++ missing")
        harness = r'''#include "sr_core.h"
#include <cassert>
int main() {
    sr::FakeClock clock;
    sr::RunTimer timer(clock);
    timer.Start();
    assert(timer.SplitAt("of1a1") >= 0);
    assert(timer.Splits().size() == 1);
    assert(timer.SplitAt("of1a1") < 0); // duplicate/reverse transition
    assert(timer.Splits().size() == 1);
    assert(timer.SplitAt("not_an_op4_map") < 0);
    assert(timer.Splits().size() == 1);
}
'''
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory)
            source = temp / "split_probe.cpp"
            binary = temp / "split_probe"
            source.write_text(harness)
            result = subprocess.run(
                [compiler, "-std=c++17", "-fno-exceptions", "-I", str(ROOT / "src/speedrun"),
                 str(source), str(ROOT / "src/speedrun/sr_core.cpp"), "-o", str(binary)],
                capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            result = subprocess.run([str(binary)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
