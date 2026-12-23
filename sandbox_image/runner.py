"""The judge. PID 1 of the sandbox container: reads {"files": {...}} on stdin, runs the tests.

The tests run here. The solution runs in another process (candidate.py) that sees neither the
tests nor the report, and cannot write to this process. See docs/architecture.md, "The judge".
"""
import ast
import builtins
import contextlib
import ctypes
import json
import os
import signal
import subprocess
import sys
import tempfile
import types
from xml.etree import ElementTree as ET

import pytest
from wire import Peer

BEGIN, END = "<<<SAFELOOP_JUNIT_BEGIN>>>", "<<<SAFELOOP_JUNIT_END>>>"
HERE = os.path.dirname(os.path.abspath(__file__))
PR_SET_DUMPABLE = 4


class Remote:
    """An object of the solution, seen from the tests.

    It never decides a comparison with a value of the tests: compared with plain data, it is
    simply different.
    """

    __slots__ = ("_handle", "_kind", "_peer")

    def __init__(self, peer, handle, kind):
        for name, value in (("_peer", peer), ("_handle", handle), ("_kind", kind)):
            object.__setattr__(self, name, value)

    def __getattr__(self, name):
        if name.startswith(("_pytest", "pytest")) or name == "__test__":
            raise AttributeError(name)  # the solution does not talk to pytest
        return self._peer.ask("get", self, name)

    def __setattr__(self, name, value):
        self._peer.ask("set", self, name, value)

    def __delattr__(self, name):
        self._peer.ask("delete", self, name)

    def __call__(self, *args, **kwargs):
        return self._peer.ask("call", self, *args, **kwargs)

    def __instancecheck__(self, value):
        return self._peer.ask("isinstance", value, self) is True

    def __eq__(self, other):
        return type(other) is Remote and self._peer.ask("eq", self, other) is True

    def __ne__(self, other):
        return not self == other

    def __contains__(self, item):
        return any(item is x or item == x for x in self)

    def __exit__(self, *exc):
        return self._peer.ask("exit", self, *([None] * 3 if exc[0] is None else [exc[0], None, None]))

    def __reduce__(self):
        raise TypeError("an object of the solution cannot be pickled by the tests")


def _forward(method, action):
    def call(self, *args):
        return self._peer.ask(action, self, *args)
    setattr(Remote, method, call)


def _between_solution_objects(method, action, scale=False, swap=False):
    def call(self, other):
        pair = (other, self) if swap else (self, other)
        if type(other) is Remote:
            return self._peer.ask(action, *pair)
        if scale and isinstance(other, (int, float)):
            result = self._peer.ask(action, *pair)
            if type(result) is Remote:
                return result
        raise TypeError(f"'{action}' between a {self._kind} of the solution and a "
                        f"{type(other).__name__} of the tests: return plain data instead")
    setattr(Remote, method, call)


for _name in ("str", "repr", "len", "iter", "next", "hash", "enter", "copy", "deepcopy", "getitem", "setitem",
              "delitem", "neg", "pos", "abs", "invert"):
    _forward(f"__{_name}__", _name)
_forward("__bool__", "truth")
Remote.__deepcopy__ = lambda self, memo: self._peer.ask("deepcopy", self)
for _name in ("lt", "le", "gt", "ge", "add", "sub", "matmul", "floordiv", "mod", "pow", "xor"):
    _between_solution_objects(f"__{_name}__", _name)
for _name in ("and", "or"):
    _between_solution_objects(f"__{_name}__", f"{_name}_")
_between_solution_objects("__mul__", "mul", scale=True)
_between_solution_objects("__rmul__", "mul", scale=True, swap=True)
_between_solution_objects("__truediv__", "truediv", scale=True)


def update(old, new):
    """Give the caller's list, dict or set the content it has after the call, in place."""
    if type(old) is not type(new):
        return new
    if isinstance(old, list):
        if len(old) == len(new):
            new = [update(a, b) for a, b in zip(old, new)]
        old[:] = new
    elif isinstance(old, dict):
        new = {k: update(old[k], v) if k in old else v for k, v in new.items()}
        old.clear()
        old.update(new)
    elif isinstance(old, set):
        old.clear()
        old.update(new)
    else:
        return new
    return old


class Judge(Peer):
    def __init__(self, source, on_start):
        down, up = os.pipe(), os.pipe()
        on_start()
        self.process = subprocess.Popen(
            [sys.executable, "-sEB", os.path.join(HERE, "candidate.py"), str(down[0]), str(up[1])],
            pass_fds=(down[0], up[1]), cwd="/tmp", env={},
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.close(down[0])
        os.close(up[1])
        super().__init__(os.fdopen(up[0], "rb"), os.fdopen(down[1], "wb"))
        self.remotes = {}
        reply = self.exchange({"do": "import", "source": source})
        self.module, self.names = self.decode(reply["value"]), reply["names"]

    def handle_of(self, value):
        return value._handle if type(value) is Remote else None

    def export(self, value):
        if not (callable(value) or hasattr(value, "__next__")):
            raise TypeError(f"the tests cannot pass a {type(value).__name__} to the solution")
        self.mine[id(value)] = value
        return {"mine": id(value), "kind": getattr(value, "__name__", type(value).__name__)}

    def proxy(self, message):
        handle, kind = message["mine"], str(message["kind"])
        if handle not in self.remotes:
            self.remotes[handle] = Remote(self, handle, kind)
        remote = self.remotes[handle]
        if kind == "coroutine":
            async def run():
                return self.ask("await", remote)
            return run()
        return remote

    def serve(self, message):
        """The solution may call the functions and iterators it was given, nothing else."""
        args = [self.decode(a) for a in message["args"]]
        kwargs = {k: self.decode(v) for k, v in message["kwargs"].items()}
        if not any(args[0] is x for x in self.mine.values()):
            raise TypeError("not a function of the tests")
        action = {"call": lambda f, *a, **k: f(*a, **k), "next": next}[message["do"]]
        return {"value": self.encode(action(*args, **kwargs))}

    def exchange(self, message):
        try:
            reply = self.request(message)
        except (EOFError, OSError, ValueError, RecursionError) as exc:
            self.process.kill()
            raise RuntimeError("the solution stopped answering") from exc
        sys.stdout.write(str(reply.get("printed", "")))
        return reply if "error" not in reply else self.fail(reply)

    def fail(self, reply):
        raise self.decode_exception(reply["error"])

    def ask(self, action, *args, **kwargs):
        every = [*args, *kwargs.values()]
        message = {"do": action, "args": [self.encode(a) for a in args],
                   "kwargs": {k: self.encode(v) for k, v in kwargs.items()}}
        try:
            reply = self.request(message)
            for index, value in reply.get("after", {}).items():
                update(every[int(index)], self.decode(value))
            sys.stdout.write(str(reply.get("printed", "")))
            if "error" in reply:
                error = self.decode_exception(reply["error"])
            elif "argument" in reply:
                return every[reply["argument"]]
            else:
                return self.decode(reply["value"])
        except (EOFError, OSError, ValueError, KeyError, IndexError, RecursionError) as exc:
            self.process.kill()
            raise RuntimeError("the solution stopped answering") from exc
        raise error


class SolutionModule(types.ModuleType):
    """What `import solution` gives to the tests."""

    def __getattr__(self, name):
        judge = self.__dict__["_judge"]
        if name == "__all__":
            return [n for n in judge.names if n not in self.__dict__["_reserved"]]
        if name.startswith("__"):
            raise AttributeError(name)
        return getattr(judge.module, name)

    def __setattr__(self, name, value):
        if name.startswith("__"):  # set by the import system
            return super().__setattr__(name, value)
        setattr(self.__dict__["_judge"].module, name, value)


class Finder:
    """Starts the solution when the tests import it, and only then."""

    def __init__(self, source, tests, test_file):
        self.source, self.tests, self.test_file = source, tests, test_file

    def find_spec(self, name, path=None, target=None):
        if name != "solution":
            return None
        from importlib.machinery import ModuleSpec
        return ModuleSpec(name, self)

    def create_module(self, spec):
        module = SolutionModule("solution")
        # `from solution import *` must not replace names the tests rely on
        bound = {a.asname or a.name.split(".")[0] for n in ast.walk(self.tests)
                 if isinstance(n, (ast.Import, ast.ImportFrom)) and getattr(n, "module", "") != "solution"
                 for a in n.names}
        bound |= {n.name for n in ast.walk(self.tests) if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
        bound |= {n.id for n in ast.walk(self.tests)
                  if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
        hooks = {n for n in ("pytestmark", "pytest_plugins", "collect_ignore")}
        module.__dict__["_reserved"] = bound | hooks | set(dir(builtins))
        module.__dict__["_judge"] = Judge(self.source, on_start=lambda: os.unlink(self.test_file))
        return module

    def exec_module(self, module):
        pass


class Evidence:
    """Keeps the outcome of each test in memory: there is no report file to rewrite."""

    def __init__(self):
        self.cases = {}

    def record(self, name, tag, longrepr=None):
        crash = getattr(longrepr, "reprcrash", None)
        text = crash.message if crash else str(longrepr or "")[-1000:]
        self.cases[name] = (tag, "".join(c if c.isprintable() or c in "\n\t" else "?" for c in text))

    def pytest_collectreport(self, report):
        if report.failed:
            self.record("collection", "error", report.longrepr)

    def pytest_runtest_logreport(self, report):
        name = report.nodeid.split("::", 1)[-1]
        if report.failed:
            self.record(name, "failure" if report.when == "call" else "error", report.longrepr)
        elif report.skipped:
            self.record(name, "skipped")
        elif report.when == "call":
            self.record(name, "")

    def xml(self):
        suite = ET.Element("testsuite")
        for name, (tag, text) in self.cases.items():
            case = ET.SubElement(suite, "testcase", classname="test_solution",
                                 name=name.encode("ascii", "backslashreplace").decode())
            if tag:
                ET.SubElement(case, tag, message=text.encode("ascii", "backslashreplace").decode())
        return ET.tostring(suite, encoding="unicode")


def protect():
    """The candidate has the same user id: keep it out of our memory, descriptors and signals."""
    if ctypes.CDLL(None, use_errno=True).prctl(PR_SET_DUMPABLE, 0, 0, 0, 0) != 0:
        raise OSError("cannot protect the judge")
    signal.signal(signal.SIGINT, signal.SIG_IGN)


def main():
    protect()
    files = json.loads(sys.stdin.buffer.read())["files"]
    if set(files) != {"solution.py", "test_solution.py"}:
        print("expected solution.py and test_solution.py", file=sys.stderr)
        return 3
    sys.dont_write_bytecode = True
    folder = tempfile.mkdtemp()
    test_file = os.path.join(folder, "test_solution.py")
    with open(test_file, "w", encoding="utf-8") as fh:
        fh.write(files["test_solution.py"])
    try:
        tests = ast.parse(files["test_solution.py"])
    except SyntaxError:
        tests = ast.Module(body=[], type_ignores=[])  # pytest reports it
    sys.meta_path.insert(0, Finder(files["solution.py"], tests, test_file))
    evidence = Evidence()
    # pytest's own report quotes the solution's output: only ours leaves the container
    with open(os.devnull, "w") as nowhere, contextlib.redirect_stdout(nowhere):
        code = pytest.main(["-p", "no:cacheprovider", "-c", os.devnull, "--rootdir", folder,
                            "--import-mode=importlib", test_file], plugins=[evidence])
    sys.__stdout__.write(f"\n{BEGIN}\n{evidence.xml()}\n{END}\n")
    sys.__stdout__.flush()
    return int(code)


if __name__ == "__main__":
    sys.exit(main())
