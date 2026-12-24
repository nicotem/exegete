# SPDX-License-Identifier: LGPL-3.0-or-later
"""Record what QualCoder's own import stores from each test document
(0.14.3; design Part 10).

Given a QualCoder source tree, this runs QualCoder's own extraction
functions, cut out of its files without its interface (no PyQt), on every
document `tests/import_fixtures.py` builds, and writes what QualCoder
would store from each: its text, or that it refuses the file, fails on
it, or stores the raw file as its text, when it finds none. The tests
compare Exegete's text with these, character for character.

Nothing is retyped: each function is taken from QualCoder's file with
`ast`, with what it uses from the same file: the functions, classes and
values the file defines at its top, and the file's imports from Python's
standard library. They run in the file's order, at the file's own
lines, in a namespace that otherwise holds only the libraries they need,
given by hand, and the file's path as `__file__` (v0.15.5: QualCoder's
newest code reads a text file with helpers beside the function). The
run stops before any of it runs, with a message that names what changed
and, where it can, where QualCoder's package defines it now
(`LayoutChanged`), when QualCoder's code is no longer where, or as, this
script takes it (`_load`). It stops too on a statement at the top of the
file that the script leaves out (`_unrun`) when that statement binds a
name the functions use, or stores into it or into a name the file binds
directly at its top (by a definition or an assignment, not inside a
block); calls code defined at the file's top (a function or class bound
directly there), a method of a value bound there, or a builtin that
reaches a module's names, a decorator counting as the call it makes;
hands such a function or class to a call, or a lambda, or an attribute
of a name bound there (such as the method `PAGES.append`), or a value
bound there to a call other than a builtin or a literal's method; builds
a class on a base, or with a metaclass, bound directly at the file's
top; or is of another kind than a docstring, `pass`, an import, a
definition, an assignment to names, a `try` block of imports, or a block
for type checkers or for the file run as a program. A name the script
gives by hand (such as `logger` or `from_bytes`) does not count, in any
of this, as bound at the file's top. What the script
does not read may still make the functions work otherwise than in
QualCoder: what a `try` block of imports defines (a function or class
defined in its `except`, `else` or `finally` and called or used there,
or a name given by hand that the block binds); the file's code reached
in other ways, such as a function kept in a value and handed on under
that value's name, a builtin or the file's names reached through a
module (`builtins.globals()`, `sys.modules[__name__]`), a lambda or a
method handed inside another expression (a starred list, a conditional
expression) or obtained with `getattr`, or an operator, an attribute, a
comprehension or a builtin such as `len` used on an object of one of the
file's classes; a builtin or a literal's method that changes a value
handed to it, as `frozenset` uses up an iterator or `print` writes into
a file object; whether an installed library, or Python's own, holds the
module or the name a function imports inside its body; what a library's
code or QualCoder's other modules do as the file is imported; and an
assignment in the file to a name given by hand. The order of the steps
around them follows `load_file_text` (`manage_files.py` 3213-3341 at
9bddf17, 3248-3376 in the 4.0 release) and, for subtitle files,
`import_transcription_from_file` (2484-2505 at 9bddf17). QualCoder
itself, with its interface, is never run. The record in the tests is the
4.0 release's (tag 4.0, commit b95e021):

    python scripts/qualcoder_parity.py --qualcoder <tree> --commit <sha> --out <json>
    python scripts/qualcoder_parity.py --qualcoder <tree> --check <json>

`--check` compares a fresh run with a recorded one and lists any file
whose outcome changed (the weekly watch on QualCoder's newest code,
.github/workflows/qualcoder-watch.yml). Under GitHub Actions it also
writes the comparison to the step summary: QualCoder's commit, when
`--commit` names it, the count and each file whose outcome changed. It
exits 1 when an outcome changed, and 2, with the reason in the step
summary, when it could not compare: QualCoder's code moved, or failed.
"""

import __future__
import argparse
import ast
import builtins
import copy
import gc
import importlib.util
import json
import logging
import os
import platform
import re
import shutil
import sqlite3
import symtable
import sys
import tempfile
import traceback
import types
import zipfile
from importlib import metadata
from pathlib import Path

# v0.15.1: PyMuPDF 2, where it is installed, loads onnxruntime as it is
# imported, and onnxruntime's usage reports to Microsoft are on by
# default: switched off before anything here loads it, as
# tests/conftest.py does for the tests (Linux and macOS heed the setting;
# Windows' reports read none).
os.environ["ORT_DISABLE_TELEMETRY"] = "1"

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tests"))

import import_fixtures  # noqa: E402

builtins._ = getattr(builtins, "_", lambda s: s)   # QualCoder's gettext


class LayoutChanged(Exception):
    """QualCoder's code is no longer where, or as, this script takes it
    (v0.15.5). The message names what changed and, where it can, where
    QualCoder's package defines the missing part now, so that the lists
    in `QualCoder.__init__` can be brought up to date. Before, the run
    stopped halfway with a NameError that named none of it."""


def _source_dir(tree: Path) -> Path:
    """QualCoder's package folder: `src/qualcoder` in a checkout, or the
    tree itself when it is that folder."""
    for candidate in (tree / "src" / "qualcoder", tree):
        if any((candidate / marker).is_file()
               for marker in ("__init__.py", "manage_files.py")):
            return candidate
    raise LayoutChanged(f"There is no QualCoder source under {tree}: "
                        f"neither src/qualcoder nor the folder itself holds "
                        f"QualCoder's package.")


def _names(target) -> list:
    """The names an assignment to `target` binds."""
    if isinstance(target, ast.Name):
        return [target.id]
    if isinstance(target, ast.Starred):
        return _names(target.value)
    if isinstance(target, (ast.Tuple, ast.List)):
        return [name for item in target.elts for name in _names(item)]
    return []


def _bound(node) -> list:
    """The names a statement at the top of a module or a class binds
    there: a function, a class, a value or an import."""
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                         ast.ClassDef)):
        return [node.name]
    if isinstance(node, ast.Assign):
        return [name for target in node.targets for name in _names(target)]
    if isinstance(node, ast.AnnAssign) and node.value is not None:
        return _names(node.target)
    if isinstance(node, (ast.Import, ast.ImportFrom)):
        return [alias.asname or alias.name.split(".")[0]
                for alias in node.names if alias.name != "*"]
    return []


def _top_level(body) -> dict:
    """Each name the statements of `body` bind, with those statements."""
    bound = {}
    for node in body:
        for name in _bound(node):
            bound.setdefault(name, []).append(node)
    return bound


def _defines(statements) -> bool:
    """Whether any of `statements` defines its name rather than imports it."""
    return any(not isinstance(node, (ast.Import, ast.ImportFrom))
               for node in statements)


class _Unannotated(ast.NodeTransformer):
    """A statement less its annotations, which Python does not evaluate
    under `from __future__ import annotations` (as in QualCoder's
    text_decoding.py) nor, from 3.14 on, at all as the code runs."""

    def visit_arg(self, node):
        node.annotation = None
        return node

    def visit_FunctionDef(self, node):
        node.returns = None
        return self.generic_visit(node)

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_AnnAssign(self, node):
        node.annotation = ast.Constant(None)
        return self.generic_visit(node)


def _needs(node, lazy: bool) -> set:
    """The names a statement of QualCoder's looks up in its module as it
    runs: those its top reads and does not bind (a decorator, a default
    value, a base class, the parts of a value), and those its functions
    and classes read as globals, which `symtable` tells from locals,
    parameters and an enclosing function's names. Annotations count only
    where Python evaluates them (`lazy` is False). Names with two
    underscores each side are the module's own, set by Python."""
    if lazy:
        node = _Unannotated().visit(copy.deepcopy(node))
    table = symtable.symtable(ast.unparse(node), "<qualcoder>", "exec")
    needs = {symbol.get_name() for symbol in table.get_symbols()
             if symbol.is_referenced()
             and not (symbol.is_assigned() or symbol.is_imported())}
    scopes = list(table.get_children())
    while scopes:
        scope = scopes.pop()
        needs |= {symbol.get_name() for symbol in scope.get_symbols()
                  if symbol.is_referenced() and symbol.is_global()}
        scopes += scope.get_children()
    return {name for name in needs
            if not (name.startswith("__") and name.endswith("__"))}


def _outside(node, name: str) -> bool:
    """Whether the import statement `node` takes `name` from outside
    Python's standard library: from QualCoder's own modules or from
    another library."""
    if isinstance(node, ast.ImportFrom):
        if node.level:
            return True
        module = node.module
    else:
        module = next(alias.name for alias in node.names
                      if (alias.asname or alias.name.split(".")[0]) == name)
    return module.split(".")[0] not in sys.stdlib_module_names


def _binds(node) -> set:
    """The names a statement at the top of a module binds there, in any
    of its parts: a function, a class, a value, a loop's or an
    exception's name, or an import."""
    table = symtable.symtable(ast.unparse(node), "<qualcoder>", "exec")
    return {symbol.get_name() for symbol in table.get_symbols()
            if symbol.is_assigned() or symbol.is_imported()}


def _exported(node, source: Path):
    """The names `from ... import *` (`node`) binds when it imports a
    module of QualCoder's package (as manage_files.py imports
    html_parser.py): those the module's file binds at its top that do
    not start with an underscore. None for another module, or when the
    file names its own in __all__."""
    if node.level == 1 and node.module:
        module = node.module
    elif not node.level and (node.module or "").startswith("qualcoder."):
        module = node.module.split(".", 1)[1]
    else:
        return None
    file = source.joinpath(*module.split(".")).with_suffix(".py")
    try:
        names = _binds(ast.parse(file.read_text(encoding="utf-8")))
    except (OSError, SyntaxError, UnicodeDecodeError, ValueError):
        return None
    return None if "__all__" in names else {
        name for name in names if not name.startswith("_")}


def _now_in(source: Path, name: str) -> str:
    """Where QualCoder's package defines `name` now, in a module or in one
    of its classes, inside a block or not: the second sentence of
    LayoutChanged's message."""
    places = []
    for path in sorted(source.rglob("*.py")):
        try:
            table = symtable.symtable(path.read_text(encoding="utf-8"),
                                      str(path), "exec")
        except (OSError, SyntaxError, UnicodeDecodeError, ValueError):
            continue
        where = path.relative_to(source).as_posix()
        scopes = [table] + [child for child in table.get_children()
                            if child.get_type() == "class"]
        places += [where if scope is table
                   else f"{where}, class {scope.get_name()}"
                   for scope in scopes if name in scope.get_identifiers()
                   and scope.lookup(name).is_assigned()]
    if not places:
        return f"No module of QualCoder's package defines {name}."
    return f"QualCoder's package defines {name} in {'; '.join(places)}."


def _unimportable(node, ns):
    """Why an import inside a function this script takes cannot be given
    here, or None: what it imports, why, and a name to look for in
    QualCoder's package (v0.15.5, review round 1). Of QualCoder's own
    modules, only those the script stands in for (in sys.modules) can be
    imported, with a name only when the stand-in gives it; a relative
    import needs the package (`__package__`); another library is refused
    only when its package is not installed. Whether an installed
    library, or Python's own, holds the module or the name imported is
    not checked, and such an import may still fail as the function runs
    (review round 3)."""
    if isinstance(node, ast.Import):
        wanted = [(alias.name, None) for alias in node.names]
    else:
        look = next((alias.name for alias in node.names
                     if alias.name != "*"), None)
        if node.level and not ns.get("__package__"):
            return ("from QualCoder's package", "which this script cannot "
                    "give it: it runs the code outside QualCoder's package",
                    look)
        try:
            module = importlib.util.resolve_name(
                "." * node.level + (node.module or ""), ns.get("__package__"))
        except (ImportError, ValueError):
            return ("from outside QualCoder's package", "which this script "
                    "cannot give it", look)
        wanted = [(module, alias.name) for alias in node.names]
    for module, name in wanted:
        top = module.split(".")[0]
        if top != "qualcoder":
            if top not in sys.stdlib_module_names \
                    and importlib.util.find_spec(top) is None:
                return module, "which is not installed here", None
        elif module not in sys.modules:
            return (module, "for which this script has no stand-in",
                    None if name == "*" else name)
        elif name and name != "*" and not (
                hasattr(sys.modules[module], name)
                or f"{module}.{name}" in sys.modules):
            return (f"{name} from {module}", "which this script's stand-in "
                    "does not give", name)
    return None


def _root(node):
    """The name an expression such as `PAGES`, `PAGES.extend` or
    `PAGES["pl"]` starts from, or None."""
    while isinstance(node, (ast.Attribute, ast.Subscript, ast.Call,
                            ast.Starred)):
        node = node.func if isinstance(node, ast.Call) else node.value
    return node.id if isinstance(node, ast.Name) else None


def _plain(target) -> bool:
    """Whether an assignment to `target` binds names only."""
    if isinstance(target, ast.Starred):
        return _plain(target.value)
    if isinstance(target, (ast.Tuple, ast.List)):
        return all(_plain(item) for item in target.elts)
    return isinstance(target, ast.Name)


def _decorators(node, named: bool) -> list:
    """The calls a definition's decorators make: one written with
    parentheses as it is written, and one without as the call Python
    makes of it, handed the function or class (`@_register` above
    `def _polish():` as `_register(_polish)`; v0.15.5, review round 2).
    It is handed by its name only when that name is the module's
    (`named`): a method's name, in a class body, is its class's. Such a
    call keeps the decorator's line, and its text as written in
    `written`."""
    calls = []
    for decorator in node.decorator_list:
        if isinstance(decorator, ast.Call):
            calls.append(decorator)
            continue
        call = ast.copy_location(ast.Call(
            func=decorator, keywords=[],
            args=[ast.Name(id=node.name, ctx=ast.Load())] if named else []),
            decorator)
        call.written = f"@{ast.unparse(decorator)}"
        calls.append(call)
    return calls


def _running(node, lazy: bool, in_class: bool = False):
    """The parts of a statement at the top of a module that Python runs
    as it imports the module: all but the bodies of its functions and
    lambdas, and annotations where Python does not evaluate them
    (`lazy`); a definition's decorators as the calls they make
    (`_decorators`), in a class body (`in_class`) or not."""
    yield node
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                         ast.Lambda)):
        args = node.args
        parts = args.defaults + [d for d in args.kw_defaults if d]
        if not isinstance(node, ast.Lambda):
            parts += _decorators(node, not in_class)
            if not lazy:
                parts += [arg.annotation for arg in
                          args.posonlyargs + args.args + args.kwonlyargs
                          + [args.vararg, args.kwarg]
                          if arg is not None and arg.annotation is not None]
                parts += [node.returns] if node.returns else []
    else:
        parts = list(ast.iter_child_nodes(node))
        if isinstance(node, ast.AnnAssign) and lazy:
            parts.remove(node.annotation)
        if isinstance(node, ast.ClassDef):
            parts = [part for part in parts
                     if not any(part is decorator
                                for decorator in node.decorator_list)]
            parts += _decorators(node, not in_class)
    for part in parts:
        yield from _running(part, lazy,
                            in_class or isinstance(node, ast.ClassDef))


def _written(part) -> str:
    """A part of QualCoder's code as its file writes it, for a message:
    its first line, a definition's own line without its decorators, and
    a decorator written without parentheses as written (`_decorators`)."""
    if hasattr(part, "written"):
        return part.written
    return ast.unparse(part).splitlines()[
        len(getattr(part, "decorator_list", []))]


# The builtins that reach a module's names
_REACHING = frozenset({"globals", "vars", "locals", "exec", "eval",
                       "setattr", "delattr", "__import__"})


def _unrun(node, module, kept, own, lazy, source):
    """What a statement at the top of QualCoder's file, which this script
    does not run, does as QualCoder imports the file, when that could
    change what the functions this script takes use: the part that does
    it and how, or None (v0.15.5, review rounds 1 and 2).

    A docstring, `pass`, an import of named names, and a block that runs
    only when the file is run as a program (`if __name__ ==
    "__main__":`) or by a type checker (`if TYPE_CHECKING:`) do nothing
    here; nor does `from ... import *` when it imports a module of
    QualCoder's package (in `source`) that binds no name of `kept`.
    A definition, an assignment to names and a `try` block of
    imports (QualCoder's optional import of vlc) run code as the file is
    imported: their decorators, default values, class bodies, values and
    `except`, `else` and `finally` blocks. That code may not bind a name
    the functions use (`kept`); store into a name the file binds
    directly at its top by a definition or an assignment (`own`: its
    functions, classes and values bound there, less those given by hand;
    not a name an import binds, nor one bound inside a block, such as a
    `try` block of imports) or into what the functions use; call one of
    `own` (a function or class defined at the file's top, or a value's
    method) or the builtins that reach a module's names, a decorator
    counting as the call it makes (`_decorators`); hand one of `own` to
    a call, though a builtin other than `next`, or a literal's method,
    may be handed values, not functions or classes; hand a lambda, or an
    attribute of one of `own` (`PAGES.append`), to any call; nor build a
    class on a base, or with a metaclass or other keyword, that names
    one of `own`. Any other statement stops the run. This does not read:
    what a `try` block of imports defines (a function or class defined
    in its `except`, `else` or `finally` and called or used there, or a
    name given by hand that the block binds); the file's code reached
    in other ways, such as a function kept in a value and handed on
    under that value's name, a builtin or the file's names reached
    through a module (`builtins.globals()`, `sys.modules[__name__]`), a
    lambda or a method handed inside another expression (a starred
    list, a conditional expression) or obtained with `getattr`, or an
    operator, an attribute, a comprehension or a builtin such as `len`
    used on an object of one of the file's classes; whether a builtin or
    a literal's method changes a value handed to it, as `frozenset` uses
    up an iterator or `print` writes into a file object; what a
    library's code or QualCoder's other modules do as the file is
    imported; nor an assignment to a name given by hand (`ns`)."""
    if isinstance(node, ast.ImportFrom) and any(
            alias.name == "*" for alias in node.names):
        names = _exported(node, source)
        hit = kept if names is None else names & kept
        if hit:
            return node, ("may change any name" if names is None
                          else f"may change {', '.join(sorted(hit))}")
        return None
    if isinstance(node, (ast.Import, ast.ImportFrom, ast.Pass)) or (
            isinstance(node, ast.Expr)
            and isinstance(node.value, ast.Constant)):
        return None
    if isinstance(node, ast.If) and not node.orelse:
        test = ast.unparse(node.test)
        if test in ("__name__ == '__main__'", "'__main__' == __name__"):
            return None
        if test in ("TYPE_CHECKING", "typing.TYPE_CHECKING") and all(
                isinstance(statement, (ast.Import, ast.ImportFrom))
                for statement in module.get(test.split(".")[0], [])):
            return None
    hit = _binds(node) & kept
    if hit:
        return node, f"may change {', '.join(sorted(hit))}"
    callables = {name for name, statements in module.items()
                 if any(isinstance(statement, (ast.FunctionDef,
                                               ast.AsyncFunctionDef,
                                               ast.ClassDef))
                        for statement in statements)}
    statement = node
    for part in _running(node, lazy):
        if isinstance(part, ast.stmt):
            statement = part
        if isinstance(part, ast.Call):
            arguments = [arg.value if isinstance(arg, ast.Starred) else arg
                         for arg in part.args] + [
                keyword.value for keyword in part.keywords]
            callee = {use.id for use in ast.walk(part.func)
                      if isinstance(use, ast.Name)}
            handed = {use.id for arg in arguments
                      for use in ast.walk(arg) if isinstance(use, ast.Name)}
            # a builtin, as frozenset(PAGES), or a literal's method, as
            # ", ".join(PAGES), may be handed the file's values, though
            # not its functions or classes, which it may call; next,
            # which moves an iterator on, is not counted as one. Whether
            # such a call changes a value handed to it (frozenset uses
            # up an iterator; print(..., file=) writes into one) is not
            # read (review round 3)
            pure = not callee or (
                isinstance(part.func, ast.Name)
                and part.func.id not in module
                and part.func.id not in _REACHING | {"next"}
                and hasattr(builtins, part.func.id))
            hit = (callee if pure else callee | handed) & own & kept
            if hit:
                return part, f"may change {', '.join(sorted(hit))}"
            hit = callee & (own | _REACHING)
            if hit:
                return part, f"calls {', '.join(sorted(hit))}"
            hit = handed & (callables if pure else own)
            if hit:
                return part, f"passes {', '.join(sorted(hit))} to a call"
            # code in another form, which any call may run: a lambda,
            # or a method of a value bound directly at the file's top,
            # such as PAGES.append (v0.15.5, review round 2)
            code = ["a lambda" if isinstance(arg, ast.Lambda)
                    else ast.unparse(arg) for arg in arguments
                    if isinstance(arg, ast.Lambda)
                    or (isinstance(arg, ast.Attribute) and _root(arg) in own)]
            if code:
                return part, f"passes {', '.join(code)} to a call"
        elif isinstance(part, ast.ClassDef):
            # a base's __init_subclass__, or a metaclass, bound directly
            # at the file's top runs its code as the class is made
            # (review round 2)
            for how, nodes in (("on", part.bases), ("with", [
                    keyword.value for keyword in part.keywords])):
                hit = {use.id for base in nodes for use in ast.walk(base)
                       if isinstance(use, ast.Name)} & own
                if hit:
                    return part, (f"builds the class {part.name} {how} "
                                  f"{', '.join(sorted(hit))}")
        elif isinstance(part, (ast.Attribute, ast.Subscript)) \
                and not isinstance(part.ctx, ast.Load) \
                and _root(part) in own | kept:
            return statement, f"may change {_root(part)}"
        elif isinstance(part, (ast.Global, ast.Nonlocal)):
            return part, f"may change {', '.join(part.names)}"
    if (isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                          ast.ClassDef))
            or (isinstance(node, ast.Assign)
                and all(_plain(target) for target in node.targets))
            or (isinstance(node, ast.AnnAssign)
                and isinstance(node.target, ast.Name))
            or (isinstance(node, (ast.Try, ast.TryStar))
                and all(isinstance(statement, (ast.Import, ast.ImportFrom))
                        for statement in node.body))):
        return None
    hit = {use.id for use in ast.walk(node) if isinstance(use, ast.Name)}
    return node, (f"may change {', '.join(sorted(hit & kept))}"
                  if hit & kept else "runs code")


def _load(path: Path, names, ns, cls=None):
    """Run QualCoder's `names` from `path` (methods of its class `cls`,
    when it is given) in `ns`, with all they use from the same file: the
    functions, classes and values it defines at its top, and its imports
    from Python's standard library. What `ns` holds, given by hand, is
    not taken again, nor Python's builtins unless the file defines them
    anew; `__file__` is the file's path, as QualCoder's import gives it
    (v0.15.5, review round 2). Each statement runs once, in the file's
    order, compiled at its place in the file with the file's
    `__future__` imports, so that a traceback names the file's own line.

    The run stops before any of it runs, with a message that names what
    changed (LayoutChanged), when the functions use anything else: a
    name the file does not define at its top, a library or a module of
    QualCoder's that the file imports at its top, inside the functions
    one of QualCoder's modules this script has no stand-in for, a name
    its stand-in does not give, or a library not installed here, or the
    file's own version of a name given by hand (a function or class it
    defines directly at its top, or an import there from QualCoder's
    package). It stops too on a
    statement at the top of the file that it does not run (`_unrun`;
    v0.15.5, review rounds 1 and 2) when that statement binds a name they
    use, or stores into it or into a name the file binds directly at its
    top (by a definition or an assignment, not inside a block); calls
    code defined at the file's top (a function or class bound directly
    there), a method of a value bound there, or a builtin that reaches a
    module's names, a decorator counting as the call it makes; hands such
    a function or class to a call, or a lambda, or an attribute of a name
    bound there (such as the method `PAGES.append`), or a value bound
    there to a call other than a builtin or a literal's method; builds a
    class on a base, or with a metaclass, bound directly at the file's
    top; or is of another kind than a docstring, `pass`, an import, a
    definition, an assignment to names, a `try` block of imports, or a
    block for type checkers or for the file run as a program. A name
    the script gives by hand (such as `logger` or `from_bytes`) does not
    count, in any of this, as bound at the file's top. What it
    does not read may still make them work otherwise than in QualCoder:
    what a `try` block of imports defines (a function or class defined
    in its `except`, `else` or `finally` and called or used there, or a
    name given by hand that the block binds); the file's code reached
    in other ways, such as a function kept in a value and handed on
    under that value's name, a builtin or the file's names reached
    through a module (`builtins.globals()`, `sys.modules[__name__]`), a
    lambda or a method handed inside another expression (a starred
    list, a conditional expression) or obtained with `getattr`, or an
    operator, an attribute, a comprehension or a builtin such as `len`
    used on an object of one of the file's classes; a builtin or a
    literal's method that changes a value handed to it, as `frozenset`
    uses up an iterator or `print` writes into a file object; whether an
    installed library, or Python's own, holds the module or the name a
    function imports inside its body; what a library's code or
    QualCoder's other modules do as the file is imported; and an
    assignment in the file to a name given by hand."""
    def changed(what, name=None):
        return LayoutChanged(
            f"{what}." + (f" {_now_in(path.parent, name)}" if name else ""))

    if not path.is_file():
        raise changed(f"QualCoder's tree has no {path.name}, from which "
                      f"this script takes {', '.join(names)}", names[0])
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    flags = 0
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module == "__future__":
            for alias in node.names:
                flags |= getattr(__future__, alias.name).compiler_flag
    lazy = (bool(flags & __future__.annotations.compiler_flag)
            or sys.version_info >= (3, 14))
    module = asked = _top_level(tree.body)
    where = path.name
    if cls is not None:
        body = next((node.body for node in tree.body
                     if isinstance(node, ast.ClassDef) and node.name == cls),
                    None)
        if body is None:
            raise changed(f"{path.name} no longer defines the class {cls}, "
                          f"from which this script takes {', '.join(names)}",
                          names[0])
        asked, where = _top_level(body), f"{path.name}, class {cls},"
    for name in names:
        if not _defines(asked.get(name, [])):
            raise changed(f"{where} no longer defines {name}", name)
        for node in asked[name]:
            if cls is None or not isinstance(
                    node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            kind = next((decorator.id for decorator in node.decorator_list
                         if isinstance(decorator, ast.Name) and decorator.id
                         in ("staticmethod", "classmethod")), None)
            if kind:
                raise changed(f"{name} in {where} is now a {kind[:-6]} "
                              f"method, which this script runs as a method "
                              f"without its class, giving None for self")
            params = node.args.posonlyargs + node.args.args
            if params and any(isinstance(use, ast.Name)
                              and use.id == params[0].arg
                              for use in ast.walk(node)):
                raise changed(f"{name} in {where} now uses "
                              f"{params[0].arg}, which this script cannot "
                              f"give it: it runs the method without its "
                              f"class")
    inside = {}
    for node in tree.body:
        if isinstance(node, (ast.If, ast.Try, ast.TryStar, ast.For,
                             ast.While, ast.With, ast.Match)):
            for name in _binds(node):
                inside.setdefault(name, node)
    taken = {}
    seen = set(names)
    queue = [(node, name, name) for name in names for node in asked[name]]
    while queue:
        node, user, wanted = queue.pop()
        taken[id(node)] = node
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        if user != wanted:
            user = f"{user} (taken for {wanted})"
        for inner in ast.walk(node):
            problem = (isinstance(inner, (ast.Import, ast.ImportFrom))
                       and _unimportable(inner, ns))
            if problem:
                raise changed(f"{user} in {path.name} imports {problem[0]} "
                              f"at line {inner.lineno} "
                              f"({ast.unparse(inner)}), {problem[1]}",
                              problem[2])
        needs = _needs(node, lazy) - seen
        seen |= needs
        for needed in sorted(needs):
            if needed in ns:
                # given by hand, unless the file has its own (v0.15.5)
                for statement in module.get(needed, []):
                    if isinstance(statement, ast.ImportFrom) and (
                            statement.level
                            or statement.module.split(".")[0] == "qualcoder"):
                        how = "imports from QualCoder's package"
                    elif isinstance(statement, (ast.FunctionDef,
                                                ast.AsyncFunctionDef,
                                                ast.ClassDef)):
                        how = "defines itself"
                    else:
                        continue
                    raise changed(f"{user} in {path.name} uses {needed}, "
                                  f"which {path.name} {how} at line "
                                  f"{statement.lineno}, while this script "
                                  f"gives {needed} by hand")
                continue
            if needed not in module and needed in inside:
                block = inside[needed]
                raise changed(
                    f"{user} in {path.name} uses {needed}, which "
                    f"{path.name} defines only inside the "
                    f"{type(block).__name__.lower().removesuffix('star')} "
                    f"block at line {block.lineno}, which this script "
                    f"does not run")
            if needed not in module and hasattr(builtins, needed):
                continue
            if needed not in module:
                raise changed(f"{user} in {path.name} uses {needed}, which "
                              f"{path.name} does not define", needed)
            for statement in module[needed]:
                if isinstance(statement, (ast.Import, ast.ImportFrom)) \
                        and _outside(statement, needed):
                    raise changed(
                        f"{user} in {path.name} uses {needed}, which "
                        f"{path.name} imports at line {statement.lineno} "
                        f"({ast.unparse(statement)}); this script takes "
                        f"code only from the files it names, and gives "
                        f"QualCoder's functions other libraries by hand",
                        needed)
                queue.append((statement, needed, wanted))
    kept = {name for node in taken.values() for name in _bound(node)}
    kept -= set(ns)
    own = {name for node in tree.body
           if not isinstance(node, (ast.Import, ast.ImportFrom))
           for name in _bound(node)} - set(ns)
    for node in tree.body:
        effect = id(node) not in taken and _unrun(node, module, kept, own,
                                                  lazy, path.parent)
        if effect:
            part, what = effect
            code = _written(part)
            raise changed(
                f"{path.name} {what} at line {part.lineno}, in a statement "
                f"this script does not run "
                f"({code if len(code) <= 70 else code[:67] + '...'}), so "
                f"{', '.join(names)} could work differently here than in "
                f"QualCoder")
    # a value read from beside the file, as manage_files.py's
    # Path(__file__), reads as in QualCoder (review round 2)
    ns["__file__"] = str(path.absolute())
    for node in sorted(taken.values(),
                       key=lambda node: (node.lineno, node.col_offset)):
        exec(compile(ast.Module(body=[node], type_ignores=[]), str(path),
                     "exec", flags=flags, dont_inherit=True), ns)
    return ns


def _ns():
    return {"logging": logging, "logger": logging.getLogger("qc"),
            "re": re, "zipfile": zipfile, "Path": Path,
            "__name__": "qualcoder_parity"}


class QualCoder:
    """QualCoder's extraction functions from one source tree."""

    def __init__(self, tree: Path, optional: bool):
        src = _source_dir(tree)
        self.html_to_text = _load(src / "html_parser.py", ["html_to_text"],
                                  _ns())["html_to_text"]
        import xml.etree.ElementTree as etree
        ns = _ns()
        ns["etree"] = etree
        self.docx = _load(src / "docx.py",
                          ["nsprefixes", "opendocx", "getdocumenttext"], ns)
        from charset_normalizer import from_bytes
        ns = _ns()
        ns["from_bytes"] = from_bytes
        _load(src / "text_decoding.py", ["decode_text_with_best_encoding"],
              ns)
        self.decode = ns["decode_text_with_best_encoding"]
        ns = _ns()
        _load(src / "manage_files.py", ["convert_odt_to_text"], ns,
              cls="DialogManageFiles")
        self.odt = ns["convert_odt_to_text"]
        self.epub = self.pdf = None
        if optional:
            package = types.ModuleType("qualcoder")
            package.__path__ = []
            parser = types.ModuleType("qualcoder.html_parser")
            parser.html_to_text = self.html_to_text
            sys.modules.setdefault("qualcoder", package)
            sys.modules["qualcoder.html_parser"] = parser
            ns = _ns()
            ns.update(__package__="qualcoder", __name__="qualcoder.helpers")
            _load(src / "helpers.py", ["extract_epub_fulltext"], ns)
            self.epub = ns["extract_epub_fulltext"]
            import pymupdf
            ns = _ns()
            ns["pymupdf"] = pymupdf
            self.pdf = _load(src / "pdf_utils.py", [
                "_word_flags", "_page_words_raw", "_build_page_text",
                "_extract_page", "extract_pdf_fulltext",
                "extract_pdf_annotations", "extract_pdf_highlights"], ns)

    # -- load_file_text, less its interface (3213-3341) ---------------------

    def stored(self, path: Path) -> dict:
        """What QualCoder's import would store from `path`."""
        suffix = path.suffix.lower()
        if suffix in (".srt", ".vtt"):
            return self._transcript(path)
        if suffix not in (".docx", ".odt", ".rtf", ".txt", ".htm", ".html",
                          ".epub", ".md", ".pdf"):
            return {"refused": "not a supported type"}
        text_ = ""
        try:
            if suffix == ".odt":
                text_ = self.odt(None, str(path)).replace("\n", "\n\n")
            if suffix == ".docx":
                text_ = "\n\n".join(self.docx["getdocumenttext"](
                    self.docx["opendocx"](str(path))))
            if suffix == ".rtf":
                from striprtf.striprtf import rtf_to_text
                with open(path, "r", encoding="latin-1") as handle:
                    try:
                        text_ = rtf_to_text(handle.read())
                    except Exception:
                        text_ = ""
            if suffix == ".epub":
                text_ = self.epub(str(path))
            if suffix in (".html", ".htm"):
                with open(path, "r", encoding="utf-8",
                          errors="surrogateescape") as handle:
                    html_text = ""
                    while 1:
                        line = handle.readline()
                        if not line:
                            break
                        html_text += line
                text_ = self.html_to_text(html_text)
            if suffix == ".pdf":
                try:
                    text_ = self.pdf["extract_pdf_fulltext"](
                        str(path), None, join_lines=True)
                except ValueError:
                    return {"refused": "password protected"}
                except Exception:
                    return {"refused": "damaged or unreadable"}
        except Exception as err:
            return {"error": type(err).__name__}
        fallback = False
        if text_ == "" and suffix not in (".pdf", ".tex"):
            text_, _encoding = self.decode(path)
            fallback = suffix not in (".txt", ".md")
            if text_ and text_[0] == "\ufeff":
                text_ = text_[1:]
        if text_ == "":
            return {"refused": "empty"}
        if suffix != ".pdf":
            text_ = text_.replace("\r\n", "\n").replace("\r", "\n")
            if text_ and text_[0] == "\ufeff":
                text_ = text_[1:]
        problem = _storable(text_)
        if problem:
            return {"error": problem}
        out = {"text": text_}
        if fallback:
            out["noise"] = True
        if suffix == ".pdf":
            notes = self.pdf["extract_pdf_annotations"](str(path))
            if notes:
                out["memo"] = "\n".join(
                    ["PDF annotations:"]
                    + [f"[p. {n['page']}] {n['content']}" for n in notes])
            out["markups"] = len(self.pdf["extract_pdf_highlights"](
                str(path)))
        return out

    def _transcript(self, path: Path) -> dict:
        """`import_transcription_from_file` (2484-2505), for subtitles."""
        text_, _encoding = self.decode(path)
        text_ = text_.replace("\r\n", "\n").replace("\r", "\n")
        if text_ and text_[0] == "\ufeff":
            text_ = text_[1:]
        if text_.strip() == "":
            return {"refused": "no readable text"}
        return {"text": text_}


def _storable(text: str) -> str:
    """Whether SQLite can store the text, as QualCoder's insert would."""
    con = sqlite3.connect(":memory:")
    try:
        con.execute("create table source (fulltext text)")
        con.execute("insert into source values (?)", (text,))
        return ""
    except Exception as err:
        return type(err).__name__
    finally:
        con.close()


def _versions() -> dict:
    out = {"python": platform.python_version()}
    for name in ("charset-normalizer", "striprtf", "pymupdf", "ebooklib",
                 "lxml"):
        try:
            out[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            out[name] = None
    return out


def run(tree: Path) -> dict:
    optional = import_fixtures.optional_part_installed()
    qualcoder = QualCoder(tree, optional)
    files = {}
    folder = tempfile.mkdtemp(prefix="qualcoder-parity-")
    for name, path in sorted(import_fixtures.write_all(
            Path(folder), optional).items()):
        files[name] = qualcoder.stored(path)
    # PyMuPDF may hold a document's file until it is collected; Windows
    # will not remove a file still open.
    gc.collect()
    shutil.rmtree(folder, ignore_errors=True)
    return {"qualcoder_source": str(tree), "versions": _versions(),
            "files": files}


def write_check_summary(path: str, line: str, changed, commit: str) -> None:
    """The comparison, in the job's step summary."""
    out = ["### What QualCoder's code stores, against the record", ""]
    if commit:
        out += [f"QualCoder's source at commit {commit}.", ""]
    out += [line, ""]
    out += [f"- {name}" for name in changed]
    with open(path, "a", encoding="utf-8") as summary:
        summary.write("\n".join(out) + "\n")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--qualcoder", required=True, type=Path)
    parser.add_argument("--commit", default="",
                        help="the QualCoder commit the tree is at")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--check", type=Path)
    args = parser.parse_args(argv)
    try:
        result = run(args.qualcoder)
    except Exception as error:
        # Exit 2, not the 1 of an uncaught error, which a caller would
        # take for outcomes that changed (v0.15.5).
        if isinstance(error, LayoutChanged):
            reason = str(error)
        else:
            traceback.print_exc()
            reason = "".join(traceback.format_exception_only(error)).strip()
        line = f"The comparison could not run. {reason}"
        print(line, file=sys.stderr)
        if os.environ.get("GITHUB_STEP_SUMMARY"):
            write_check_summary(os.environ["GITHUB_STEP_SUMMARY"], line, [],
                                args.commit)
        return 2
    result["qualcoder_commit"] = args.commit
    if args.out:
        result.pop("qualcoder_source")
        args.out.write_text(json.dumps(result, indent=1, ensure_ascii=True,
                                       sort_keys=True) + "\n",
                            encoding="utf-8")
        print(f"wrote {len(result['files'])} outcomes to {args.out}")
    if args.check:
        recorded = json.loads(args.check.read_text(encoding="utf-8"))
        changed = sorted(name for name, outcome in result["files"].items()
                         if recorded["files"].get(name) != outcome)
        line = (f"{len(changed)} of {len(result['files'])} outcomes changed "
                f"since the recorded run")
        for name in changed:
            print(f"changed: {name}")
        print(line)
        if os.environ.get("GITHUB_STEP_SUMMARY"):
            write_check_summary(os.environ["GITHUB_STEP_SUMMARY"], line,
                                changed, args.commit)
        return 1 if changed else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
