"""Tests for the command-line interface (python3 -m pgara ...)."""

import contextlib
import io
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from pgara.cli import main  # noqa: E402

BENCH = os.path.join(ROOT, "benchmarks")
EXAMPLES = os.path.join(ROOT, "examples")


def cli(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = main(list(argv))
        except SystemExit as e:
            code = e.code
    return code, out.getvalue(), err.getvalue()


class CLITests(unittest.TestCase):
    def test_check_ok_and_error(self):
        code, out, _ = cli("check", os.path.join(BENCH, "01_straightline.mc"))
        self.assertEqual((code, out.strip()), (0, "ok"))
        path = os.path.join(os.path.dirname(__file__), "_bad.mc")
        with open(path, "w") as f:
            f.write("int main() { return y; }")
        try:
            code, _, err = cli("check", path)
        finally:
            os.remove(path)
        self.assertEqual(code, 1)
        self.assertIn("undeclared identifier 'y'", err)

    def test_tokens_and_ast(self):
        code, out, _ = cli("tokens", "--json", os.path.join(EXAMPLES, "bitwise.mc"))
        self.assertEqual(code, 0)
        lexemes = [t["lexeme"] for t in json.loads(out)]
        self.assertIn(">>", lexemes)
        code, out, _ = cli("ast", os.path.join(BENCH, "01_straightline.mc"))
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("Program"))

    def test_ir_stages(self):
        for stage in ("tac", "ssa", "opt"):
            code, out, _ = cli("ir", os.path.join(BENCH, "02_arraysum.mc"), "-i", "7", "--stage", stage)
            self.assertEqual(code, 0)
            self.assertIn("function main", out)
        self.assertIn("φ", cli("ir", os.path.join(BENCH, "02_arraysum.mc"), "-i", "7", "--stage", "ssa")[1])

    def test_run_matches_reference(self):
        code, out, err = cli("run", os.path.join(EXAMPLES, "bitwise.mc"), "-i", "12 10", "-k", "3")
        self.assertEqual(code, 0)
        self.assertEqual(out.split()[:4], ["8", "14", "6", "-13"])
        self.assertIn("matches reference", err)

    def test_asm_and_compare(self):
        code, out, _ = cli("asm", os.path.join(BENCH, "05_rarebranch.mc"), "-i", "7 10", "-a", "linearscan")
        self.assertEqual(code, 0)
        self.assertIn("main:", out)
        code, out, _ = cli("compare", os.path.join(BENCH, "05_rarebranch.mc"), "--train", "7 10",
                           "--test", "13 10", "--k-list", "3 4", "--json")
        self.assertEqual(code, 0)
        rows = [json.loads(line) for line in out.splitlines()]
        self.assertEqual([r["k"] for r in rows], [3, 4])
        for r in rows:
            self.assertTrue(all(v["matches_reference"] for v in r["results"].values()))
            self.assertLessEqual(r["results"]["pgara"]["cycles"], r["results"]["linearscan"]["cycles"])

    def test_dot_export(self):
        code, out, _ = cli("dot", os.path.join(BENCH, "02_arraysum.mc"), "-i", "7")
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith('digraph "main"'))
        self.assertIn("->", out)
        code, out, _ = cli("dot", os.path.join(BENCH, "02_arraysum.mc"), "-i", "7", "--graph", "interference")
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith('graph "main"'))
        self.assertIn("--", out)

    def test_no_color_before_or_after_command(self):
        path = os.path.join(BENCH, "01_straightline.mc")
        self.assertEqual(cli("--no-color", "check", path)[0], 0)
        self.assertEqual(cli("check", path, "--no-color")[0], 0)

    def test_non_unicode_console_does_not_crash(self):
        # Simulate a Windows cp1252 console: compare and ast must fall back to ASCII.
        import pgara.cli as cli_mod
        raw = io.BytesIO()
        stream = io.TextIOWrapper(raw, encoding="cp1252")
        saved, saved_sym = sys.stdout, cli_mod.SYM
        sys.stdout = stream
        try:
            code = main(["compare", os.path.join(BENCH, "05_rarebranch.mc"), "-i", "7 10", "--no-color"])
            code2 = main(["ast", os.path.join(BENCH, "01_straightline.mc")])
            stream.flush()
        finally:
            sys.stdout = saved
            cli_mod.SYM = saved_sym
        self.assertEqual((code, code2), (0, 0))
        text = raw.getvalue().decode("cp1252")
        self.assertIn("Linear scan", text)
        self.assertIn("`-- ", text)

    def test_missing_file(self):
        code, _, err = cli("check", "does_not_exist.mc")
        self.assertEqual(code, 2)
        self.assertIn("does_not_exist.mc", err)


if __name__ == "__main__":
    unittest.main()
