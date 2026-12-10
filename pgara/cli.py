"""Command-line interface for the PGARA compiler.

    python3 -m pgara check    prog.mc                       diagnostics only
    python3 -m pgara tokens   prog.mc                       token stream
    python3 -m pgara ast      prog.mc                       abstract syntax tree
    python3 -m pgara ir       prog.mc --stage tac|ssa|opt   three-address code
    python3 -m pgara asm      prog.mc -k 4 -a pgara         PG-RISC assembly
    python3 -m pgara run      prog.mc -i "7 10"             execute and show cost
    python3 -m pgara compare  prog.mc -k 4 --train "7 10" --test "13 10" [--all]
    python3 -m pgara dot      prog.mc --graph cfg|interference [-f main]

Inputs are whitespace-separated integers read by input().  For `compare` the
profile is collected on --train and the cycles are measured on --test (by
default both equal --input).  Exit status is 1 when the program has errors or
when any compiled version disagrees with the reference interpreter.
"""

import argparse
import json
import sys

from . import regalloc
from .pipeline import compile_source, frontend, has_errors

ALL_ALLOCATORS = list(regalloc.ALLOCATORS) + list(regalloc.EXTRA_ALLOCATORS)

# ANSI colours, disabled when stdout is not a terminal or with --no-color.
_COLOR = {"red": "31", "yellow": "33", "green": "32", "bold": "1", "dim": "2", "cyan": "36"}
_use_color = False

# Symbols, with ASCII fallbacks for consoles that cannot print Unicode (e.g. cp1252 on Windows).
SYM = {"ok": "✓", "bad": "✗", "tee": "├── ", "last": "└── ", "pipe": "│   "}
ASCII_SYM = {"ok": "ok", "bad": "XX", "tee": "|-- ", "last": "`-- ", "pipe": "|   "}


def _setup_streams():
    """Never crash on an unprintable character; fall back to ASCII symbols if needed."""
    global SYM
    for stream in (sys.stdout, sys.stderr):
        enc = getattr(stream, "encoding", None) or "ascii"
        try:
            "".join(SYM.values()).encode(enc)
        except (UnicodeEncodeError, LookupError):
            SYM = ASCII_SYM
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(errors="replace")
            except (ValueError, OSError):
                pass


def c(text, color):
    if not _use_color:
        return str(text)
    return f"\033[{_COLOR[color]}m{text}\033[0m"


def ints(text):
    try:
        return [int(x) for x in (text or "").replace(",", " ").split()]
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected integers, got {text!r}")


def read_source(path):
    if path == "-":
        return sys.stdin.read()
    with open(path) as f:
        return f.read()


def print_diagnostics(diags, path):
    for d in diags:
        color = "red" if d["severity"] == "error" else "yellow"
        print(f"{path}:{d['line']}:{d['col']}: {c(d['severity'], color)} "
              f"[{d['phase']}] {d['message']}", file=sys.stderr)


def compile_or_exit(args, **options):
    src = read_source(args.file)
    train = args.train if getattr(args, "train", None) is not None else args.input
    test = args.test if getattr(args, "test", None) is not None else args.input
    opts = {"k": args.k, "opt_level": args.opt, "train_inputs": train, "test_inputs": test,
            "interp_step_limit": 20_000_000, "sim_step_limit": 80_000_000}
    opts.update(options)
    report = compile_source(src, opts)
    print_diagnostics(report["diagnostics"], args.file)
    if not report["ok"]:
        sys.exit(1)
    return report


# -- subcommands ---------------------------------------------------------

def cmd_check(args):
    report, _, _ = frontend(read_source(args.file))
    print_diagnostics(report["diagnostics"], args.file)
    if has_errors(report):
        return 1
    n_warn = sum(d["severity"] == "warning" for d in report["diagnostics"])
    print(c("ok", "green") + (f" ({n_warn} warning(s))" if n_warn else ""))
    return 0


def cmd_tokens(args):
    report, _, _ = frontend(read_source(args.file))
    if args.json:
        print(json.dumps(report["tokens"], indent=1))
        return 0
    for t in report["tokens"]:
        print(f"{t['line']:>4}:{t['col']:<4} {c(t['kind'], 'cyan'):<6} {t['lexeme']}")
    print_diagnostics(report["diagnostics"], args.file)
    return 1 if has_errors(report) else 0


def cmd_ast(args):
    report, _, _ = frontend(read_source(args.file))
    print_diagnostics(report["diagnostics"], args.file)
    if args.json:
        print(json.dumps(report["ast"], indent=1))
        return 0

    def walk(node, prefix, last, root):
        branch = "" if root else (SYM["last"] if last else SYM["tee"])
        typ = f"  {c(':' + node['type'], 'dim')}" if node.get("type") else ""
        print(f"{prefix}{branch}{node['label']}{typ}")
        kids = node.get("children", [])
        ext = "" if root else ("    " if last else SYM["pipe"])
        for i, ch in enumerate(kids):
            walk(ch, prefix + ext, i == len(kids) - 1, False)

    walk(report["ast"], "", True, True)
    return 1 if has_errors(report) else 0


def cmd_ir(args):
    r = compile_or_exit(args, allocators=["pgara"])
    for name in r["tac"]:
        print(c(f"function {name}", "bold"))
        if args.stage == "tac":
            lines = r["tac"][name]
        elif args.stage == "ssa":
            lines = r["ssa"][name]["listing"]
        else:
            lines = r["optimized"][name]["listing"]
        for ln in lines:
            print(ln["text"])
        if args.stage == "opt":
            log = r["opt_log"][name]
            print(c(f"; {log['instrs_before']} -> {log['instrs_after']} instructions", "dim"))
        print()
    return 0


def cmd_asm(args):
    r = compile_or_exit(args, allocators=[args.allocator])
    for ins in r["targets"][args.allocator]["asm"]:
        text = ins["text"]
        if args.annotate and ins.get("ir"):
            text = f"{text:<28s} {c('; ' + ins['ir'], 'dim')}"
        elif ins.get("tag") in ("spill_load", "spill_store"):
            text = f"{text:<28s} {c('; spill', 'yellow')}"
        print(text)
    return 0


def cmd_run(args):
    r = compile_or_exit(args, allocators=[args.allocator])
    s = r["targets"][args.allocator]["stats"]
    for v in s["output"]:
        print(v)
    if s["error"]:
        print(c(f"runtime error: {s['error']}", "red"), file=sys.stderr)
    if not args.quiet:
        print(c(f"-- {regalloc.ALLOCATOR_NAMES[args.allocator]}, k={args.k}: "
                f"{s['cycles']} cycles, {s['instructions']} instructions, "
                f"{s['spill_memops']} spill memory ops, "
                f"{'matches' if s['matches_reference'] else 'DIFFERS FROM'} reference", "dim"),
              file=sys.stderr)
    return 0 if s["matches_reference"] and not s["error"] else 1


def cmd_compare(args):
    allocators = ALL_ALLOCATORS if args.all else list(regalloc.ALLOCATORS)
    budgets = args.k_list or [args.k]
    ok = True
    for k in budgets:
        args.k = k
        r = compile_or_exit(args, allocators=allocators)
        rows = [(a, r["targets"][a]["stats"]) for a in allocators]
        base = dict(rows)["linearscan"]["cycles"]
        best = min(s["cycles"] for _, s in rows)
        if args.json:
            print(json.dumps({"k": k, "results": {a: {key: s[key] for key in (
                "cycles", "instructions", "spill_memops", "save_restore", "register_utilization",
                "code_size", "matches_reference")} for a, s in rows}}))
            ok &= all(s["matches_reference"] for _, s in rows)
            continue
        print(c(f"k = {k}   train = {r['options']['train_inputs']}   "
                f"test = {r['options']['test_inputs']}   output = {r['execution']['test']['output']}", "bold"))
        print(f"{'allocator':32s} {'cycles':>10s} {'vs LS':>7s} {'spill ops':>10s} "
              f"{'reg util':>8s} {'size':>5s}  ok")
        for a, s in sorted(rows, key=lambda x: x[1]["cycles"]):
            mark = c(SYM["ok"], "green") if s["matches_reference"] else c(SYM["bad"], "red")
            ok &= s["matches_reference"]
            cyc = f"{s['cycles']:>10d}"
            if s["cycles"] == best:
                cyc = c(cyc, "green")
            print(f"{regalloc.ALLOCATOR_NAMES[a]:32s} {cyc} {s['cycles'] / base:>7.3f} "
                  f"{s['spill_memops']:>10d} {s['register_utilization']:>8.3f} {s['code_size']:>5d}  {mark}")
        print()
    return 0 if ok else 1


def cmd_dot(args):
    r = compile_or_exit(args, allocators=["pgara"])
    fn = args.function or ("main" if "main" in r["functions"] else next(iter(r["functions"])))
    if fn not in r["functions"]:
        print(f"no function '{fn}'; have: {', '.join(r['functions'])}", file=sys.stderr)
        return 1
    f = r["functions"][fn]
    out = [f'digraph "{fn}" {{' if args.graph == "cfg" else f'graph "{fn}" {{',
           '  node [fontname="Helvetica" fontsize=10];']
    if args.graph == "cfg":
        out.append("  node [shape=box];")
        back = {tuple(e) for e in f["back_edges"]}
        for b in f["blocks"]:
            body = "\\l".join(x.replace('"', '\\"') for x in [f"{b['name']}  (x{b['count']})"] + b["instrs"])
            out.append(f'  "{b["name"]}" [label="{body}\\l"];')
        for e in f["edges"]:
            style = ' style=dashed color="#888888"' if (e["from"], e["to"]) in back else ""
            out.append(f'  "{e["from"]}" -> "{e["to"]}" [label="{e["count"]}"{style}];')
    else:
        alloc = f["allocations"]["pgara"]
        regs = alloc["registers"]
        palette = ["#8dd3c7", "#ffffb3", "#bebada", "#fb8072", "#80b1d3", "#fdb462",
                   "#b3de69", "#fccde5", "#d9d9d9", "#bc80bd", "#ccebc5", "#ffed6f"]
        out.append("  node [shape=ellipse style=filled];")
        for v in f["interference"]["nodes"]:
            if v in regs:
                reg = str(regs[v])
                idx = int("".join(ch for ch in reg if ch.isdigit()) or 0)
                out.append(f'  "{v}" [label="{v}\\n{reg}" fillcolor="{palette[idx % len(palette)]}"];')
            else:
                out.append(f'  "{v}" [label="{v}\\nspill" fillcolor="white" style="dashed"];')
        for a, b in f["interference"]["edges"]:
            out.append(f'  "{a}" -- "{b}";')
    out.append("}")
    print("\n".join(out))
    return 0


# -- argument parsing ----------------------------------------------------

def build_parser():
    ap = argparse.ArgumentParser(prog="pgara", description="PGARA: MiniC compiler with "
                                 "profile-guided adaptive register allocation")
    ap.add_argument("--no-color", action="store_true", help="disable coloured output")
    sub = ap.add_subparsers(dest="command", metavar="command")
    sub.required = True

    def add(name, func, help_, compile_opts=False):
        p = sub.add_parser(name, help=help_)
        p.add_argument("file", help="MiniC source file ('-' for stdin)")
        p.set_defaults(func=func)
        p.add_argument("--no-color", action="store_true", dest="no_color_sub", help="disable coloured output")
        if compile_opts:
            p.add_argument("-k", type=int, default=4, help="number of allocatable registers (default 4)")
            p.add_argument("-O", "--opt", type=int, default=2, choices=[0, 1, 2], help="optimisation level")
            p.add_argument("-i", "--input", type=ints, default=[], help="program input, e.g. \"7 10\"")
        return p

    add("check", cmd_check, "report lexical, syntax and semantic diagnostics")
    p = add("tokens", cmd_tokens, "print the token stream")
    p.add_argument("--json", action="store_true")
    p = add("ast", cmd_ast, "print the abstract syntax tree")
    p.add_argument("--json", action="store_true")
    p = add("ir", cmd_ir, "print three-address code", True)
    p.add_argument("--stage", choices=["tac", "ssa", "opt"], default="opt")
    p = add("asm", cmd_asm, "print PG-RISC assembly", True)
    p.add_argument("-a", "--allocator", choices=ALL_ALLOCATORS, default="pgara")
    p.add_argument("--annotate", action="store_true", help="show the IR behind each instruction")
    p = add("run", cmd_run, "compile, simulate and print the program's output", True)
    p.add_argument("-a", "--allocator", choices=ALL_ALLOCATORS, default="pgara")
    p.add_argument("-q", "--quiet", action="store_true", help="do not print the cost summary")
    p = add("compare", cmd_compare, "compare register allocators on one program", True)
    p.add_argument("--train", type=ints, help="profiling input (default: --input)")
    p.add_argument("--test", type=ints, help="measurement input (default: --input)")
    p.add_argument("--k-list", type=ints, help="several register budgets, e.g. \"3 4 8\"")
    p.add_argument("--all", action="store_true", help="include the three extra baselines")
    p.add_argument("--json", action="store_true", help="one JSON object per register budget")
    p = add("dot", cmd_dot, "export a CFG or interference graph in Graphviz DOT", True)
    p.add_argument("--graph", choices=["cfg", "interference"], default="cfg")
    p.add_argument("-f", "--function", help="function to draw (default main)")
    return ap


def main(argv=None):
    global _use_color
    _setup_streams()
    args = build_parser().parse_args(argv)
    _use_color = sys.stdout.isatty() and not (args.no_color or getattr(args, "no_color_sub", False))
    try:
        return args.func(args)
    except FileNotFoundError as e:
        print(f"pgara: {e}", file=sys.stderr)
        return 2
    except BrokenPipeError:
        return 0


if __name__ == "__main__":
    sys.exit(main())
