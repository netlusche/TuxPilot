#!/usr/bin/env python3
"""Developer check before every commit: syntax (AST), `_` is never overwritten, msgids without % placeholders.

Usage: tools/check.py [file ...]   (default: tuxpilot.py), afterwards run pyflakes.
"""
import ast
import re
import sys

GETTEXT = {"_", "N_", "ngettext"}
# what xgettext would treat as a python-format placeholder (e.g. "80 % a" → "% a")
PYFORMAT = re.compile(r"%(\([^)]*\))?[-+ #0]*(\d+|\*)?(\.(\d+|\*))?[diouxXeEfFgGcrsa]")


def targets(node):
    """All names bound by an assignment-like node."""
    if isinstance(node, ast.Name):
        yield node
    elif isinstance(node, (ast.Tuple, ast.List)):
        for elt in node.elts:
            yield from targets(elt)
    elif isinstance(node, ast.Starred):
        yield from targets(node.value)


def check(path):
    src = open(path, encoding="utf-8").read()
    tree = ast.parse(src, path)
    problems = []

    def bad(node, what):
        problems.append(f"{path}:{node.lineno}: {what}")

    for node in ast.walk(tree):
        if isinstance(node, (ast.For, ast.AsyncFor, ast.comprehension)):
            for t in targets(node.target):
                if t.id in GETTEXT:
                    bad(node, f"loop variable overwrites {t.id}()")
        elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            for tgt in (node.targets if isinstance(node, ast.Assign) else [node.target]):
                for t in targets(tgt):
                    if t.id in GETTEXT and not (isinstance(node, ast.Assign) and t.id == "_TRANSLATION"):
                        bad(node, f"assignment overwrites {t.id}()")
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            a = node.args
            for arg in a.posonlyargs + a.args + a.kwonlyargs + [a.vararg, a.kwarg]:
                if arg is not None and arg.arg in GETTEXT:
                    bad(node, f"parameter shadows {arg.arg}()")
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            for item in node.items:
                if item.optional_vars is not None:
                    for t in targets(item.optional_vars):
                        if t.id in GETTEXT:
                            bad(node, f"with-target overwrites {t.id}()")
        elif isinstance(node, ast.ExceptHandler) and node.name in GETTEXT:
            bad(node, f"except-name overwrites {node.name}()")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in GETTEXT:
            for arg in node.args[:2]:
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    if PYFORMAT.search(arg.value.replace("%%", "")):
                        bad(node, f"msgid contains a % placeholder: {arg.value[:50]!r}")
                elif not isinstance(arg, ast.Constant) and node.func.id != "_":
                    bad(node, f"{node.func.id}() needs a literal string")
    return problems


def main(argv):
    files = argv or ["tuxpilot.py"]
    problems = [p for f in files for p in check(f)]
    for p in problems:
        print(p)
    if not problems:
        print("AST check OK: " + ", ".join(files))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
