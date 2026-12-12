"""Static linter for the Space Race Python-subset flight VM.

Usage:
    python tools/lint_vm.py flight_sw/ascent_v1.py [step|step_site] [--strict]

Errors are constructs the published VM grammar rejects (400 compile_error).
Warnings are constructs the grammar does not list as supported; --strict makes
them fatal. Source: spacerace-docs/SKILL.md section 6.1 and schema.json
.flight_computer_docs.vm_spec.
"""
import ast
import sys
from pathlib import Path

MAX_SOURCE_BYTES = 24_576

BUILTINS = {
    "abs", "fabs", "sqrt", "sin", "cos", "tan", "asin", "acos", "atan", "atan2",
    "hypot", "exp", "log", "log10", "pow", "floor", "ceil", "round", "radians",
    "degrees", "clamp", "min", "max", "sum", "len", "int", "float", "bool",
    "isnan", "isinf", "range",
}
MATH_FUNCS = {
    "fabs", "sqrt", "sin", "cos", "tan", "asin", "acos", "atan", "atan2",
    "hypot", "exp", "log", "log10", "pow", "floor", "ceil", "radians",
    "degrees", "isnan", "isinf",
}
MATH_CONSTS = {"pi", "e", "tau"}

FORBIDDEN_NODES = (
    ast.Lambda, ast.ClassDef, ast.Try, ast.With, ast.AsyncWith, ast.Global,
    ast.Nonlocal, ast.Delete, ast.Assert, ast.Yield, ast.YieldFrom, ast.Await,
    ast.AsyncFunctionDef, ast.AsyncFor, ast.Raise,
)
if hasattr(ast, "TryStar"):
    FORBIDDEN_NODES = FORBIDDEN_NODES + (ast.TryStar,)
if hasattr(ast, "Match"):
    FORBIDDEN_NODES = FORBIDDEN_NODES + (ast.Match,)

# Not listed in the supported grammar: reported as warnings.
UNLISTED_NODES = (
    ast.ListComp, ast.DictComp, ast.SetComp, ast.GeneratorExp, ast.Set,
    ast.JoinedStr, ast.Starred, ast.NamedExpr, ast.Slice, ast.Tuple,
)
ALLOWED_AUG = (ast.Add, ast.Sub, ast.Mult, ast.Div)
ALLOWED_BINOPS = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow)
ALLOWED_METHODS = {"get"}


def lint_source(src, expected_entry="step"):
    """Return (errors, warnings) for VM source text."""
    errs, warns = [], []
    nbytes = len(src.encode("utf-8"))
    if nbytes > MAX_SOURCE_BYTES:
        errs.append("Source exceeds %d bytes (%d B)" % (MAX_SOURCE_BYTES, nbytes))
    try:
        tree = ast.parse(src)
    except SyntaxError as exc:
        return (["Line %s: syntax error: %s" % (exc.lineno, exc.msg)], warns)

    funcs = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    if expected_entry not in funcs:
        errs.append("Missing top-level entry point: def %s(telem, mem):" % expected_entry)
    elif len(funcs[expected_entry].args.args) != 2:
        errs.append("Entry point %s must take exactly (telem, mem)" % expected_entry)

    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.Import, ast.Assign, ast.Expr)):
            warns.append("Line %d: unusual top-level statement %s" % (node.lineno, type(node).__name__))

    for node in ast.walk(tree):
        ln = getattr(node, "lineno", 0)
        if isinstance(node, FORBIDDEN_NODES):
            errs.append("Line %d: unsupported VM syntax %s" % (ln, type(node).__name__))
        elif isinstance(node, UNLISTED_NODES):
            warns.append("Line %d: %s is not in the published grammar" % (ln, type(node).__name__))
        elif isinstance(node, ast.Compare):
            if any(isinstance(op, (ast.Is, ast.IsNot)) for op in node.ops):
                errs.append("Line %d: use == None / != None instead of is / is not" % ln)
        elif isinstance(node, ast.AugAssign):
            if not isinstance(node.op, ALLOWED_AUG):
                errs.append("Line %d: augmented %s not supported (only += -= *= /=)" % (ln, type(node.op).__name__))
        elif isinstance(node, ast.BinOp):
            if not isinstance(node.op, ALLOWED_BINOPS):
                warns.append("Line %d: operator %s is not in the published grammar" % (ln, type(node.op).__name__))
        elif isinstance(node, ast.Import):
            if any(a.name != "math" or a.asname for a in node.names):
                errs.append("Line %d: only 'import math' is permitted" % ln)
        elif isinstance(node, ast.ImportFrom):
            errs.append("Line %d: 'from ... import' not permitted; use 'import math'" % ln)
        elif isinstance(node, ast.FunctionDef):
            if node.decorator_list:
                errs.append("Line %d: decorators not supported" % ln)
            a = node.args
            if a.vararg or a.kwarg or a.kwonlyargs or a.defaults or a.kw_defaults:
                warns.append("Line %d: only plain positional parameters are in the published grammar" % ln)
            if node not in tree.body:
                warns.append("Line %d: nested def is not in the published grammar" % ln)
        elif isinstance(node, (ast.While, ast.For)):
            if node.orelse:
                warns.append("Line %d: loop else-clause is not in the published grammar" % ln)
        elif isinstance(node, ast.Attribute):
            if isinstance(node.value, ast.Name) and node.value.id == "math":
                if node.attr not in MATH_FUNCS and node.attr not in MATH_CONSTS:
                    errs.append("Line %d: math.%s is not a VM builtin" % (ln, node.attr))
            elif node.attr not in ALLOWED_METHODS:
                warns.append("Line %d: attribute/method .%s is not in the published grammar" % (ln, node.attr))
        elif isinstance(node, ast.Call):
            if node.keywords:
                warns.append("Line %d: keyword arguments are not in the published grammar" % ln)
            if isinstance(node.func, ast.Name):
                if node.func.id not in BUILTINS and node.func.id not in funcs:
                    errs.append("Line %d: call to unknown function %s()" % (ln, node.func.id))
    return (errs, warns)


def lint_vm_source(path, expected_entry="step"):
    """Cookbook-compatible wrapper: returns the list of errors only."""
    return lint_source(Path(path).read_text(), expected_entry)[0]


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("--")]
    strict = "--strict" in argv
    if not args:
        print("usage: lint_vm.py <script.py> [step|step_site] [--strict]")
        return 2
    p = Path(args[0])
    entry = args[1] if len(args) > 1 else "step"
    src = p.read_text()
    errs, warns = lint_source(src, entry)
    for msg in warns:
        print("VM LINT WARNING:", msg)
    for msg in errs:
        print("VM LINT ERROR:", msg)
    if errs or (strict and warns):
        return 1
    print("OK: %s passes Space Race Python-subset VM checks (%d / %d bytes)" % (
        p, len(src.encode("utf-8")), MAX_SOURCE_BYTES))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
