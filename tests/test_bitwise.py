"""Tests for the bitwise and shift operators (& | ^ ~ << >>).

    python3 -m unittest tests.test_bitwise -v
"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from pgara import lexer  # noqa: E402
from pgara.grammar import grammar_report  # noqa: E402
from pgara.ir import eval_binop, eval_unop  # noqa: E402
from pgara.pipeline import compile_source, frontend  # noqa: E402


def wrap(x):
    x &= 0xFFFFFFFF
    return x - (1 << 32) if x & 0x80000000 else x


def run(src, inputs=(), k=3):
    r = compile_source(src, {"k": k, "train_inputs": list(inputs), "test_inputs": list(inputs)})
    assert r["ok"], r["diagnostics"]
    for name, t in r["targets"].items():
        assert t["stats"]["matches_reference"], name
    return r["execution"]["test"]["output"]


class BitwiseLexerTests(unittest.TestCase):
    def test_maximal_munch(self):
        toks, errs = lexer.tokenize("a<<=b; c>>d; e&&f&g; h||i|j; ^~")
        self.assertEqual(errs, [])
        lex = [t.lexeme for t in toks if t.kind != "EOF"]
        self.assertEqual(lex[:4], ["a", "<<", "=", "b"])     # '<<=' is not an operator
        for op in (">>", "&&", "&", "||", "|", "^", "~"):
            self.assertIn(op, lex)


class BitwiseGrammarTests(unittest.TestCase):
    def test_grammar_stays_ll1(self):
        g = grammar_report()
        conflicts = {(c["nonterminal"], c["lookahead"]) for c in g["conflicts"]}
        self.assertEqual(conflicts, {("ElsePart", "else")})
        terminals = set(g["terminals"])
        for op in ("&", "|", "^", "~", "<<", ">>"):
            self.assertIn(op, terminals)


class BitwiseSemanticsTests(unittest.TestCase):
    def test_eval_matches_c(self):
        for a in (0, 1, -1, 12, -13, 2 ** 31 - 1, -2 ** 31):
            self.assertEqual(eval_unop("bnot", a), wrap(~a))
            for b in (0, 1, 3, 10, 31, 32, -1):
                self.assertEqual(eval_binop("and", a, b), wrap(a & b))
                self.assertEqual(eval_binop("or", a, b), wrap(a | b))
                self.assertEqual(eval_binop("xor", a, b), wrap(a ^ b))
                self.assertEqual(eval_binop("shl", a, b), wrap(a << (b & 31)))
                self.assertEqual(eval_binop("shr", a, b), wrap(a >> (b & 31)))

    def test_precedence_follows_c(self):
        out = run("""
        int main() {
            print(1 + 2 << 3);      // (1+2)<<3 = 24
            print(6 & 3 == 3);      // 6 & (3==3) = 0
            print(1 | 2 ^ 3 & 4);   // 1 | (2 ^ (3&4)) = 3
            print(5 > 1 << 2);      // 5 > (1<<2) = 1
            print(~0 & 255);
            return 0;
        }""")
        self.assertEqual(out, [24, 0, 3, 1, 255])

    def test_end_to_end_all_allocators(self):
        src = """
        int popcount(int x) {
            int c = 0;
            while (x != 0) { c += x & 1; x = (x >> 1) & 2147483647; }
            return c;
        }
        int main() {
            int a = input(); int b = input(); int h = 5381; int i;
            print(a & b); print(a | b); print(a ^ b); print(~a);
            print(a << 3); print(-a >> 2); print(popcount(a));
            for (i = 0; i < 20; i++) { h = ((h << 5) + h) ^ (i * b); }
            print(h);
            return 0;
        }"""
        a, b = 12, 10
        h = 5381
        for i in range(20):
            h = wrap(wrap((h << 5) + h) ^ (i * b))
        expected = [a & b, a | b, a ^ b, ~a, a << 3, -a >> 2, bin(a).count("1"), h]
        for k in (3, 4, 8):
            self.assertEqual(run(src, [a, b], k), expected)

    def test_identities_are_simplified(self):
        r = compile_source("""
        int main() { int x = input();
            print((x & 0) + (x | 0) + (x ^ x) + (x << 0) + (x & x));
            return 0; }""", {"train_inputs": [7], "test_inputs": [7]})
        self.assertTrue(r["ok"])
        self.assertEqual(r["execution"]["test"]["output"], [21])
        listing = "\n".join(str(l) for l in r["optimized"]["main"]["listing"])
        for sym in (" & ", " | ", " ^ ", " << "):
            self.assertNotIn(sym, listing)

    def test_shift_warning(self):
        report, _, _ = frontend("int main() { print(1 << 40); return 0; }")
        self.assertTrue(any("modulo 32" in d["message"] for d in report["diagnostics"]))


if __name__ == "__main__":
    unittest.main()
