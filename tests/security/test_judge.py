"""The judge against solutions that cheat, and against honest ones. Real containers only:
    docker build -f Dockerfile.sandbox -t safeloop-sandbox:2 .
The static checks are skipped on purpose: the judge must hold without them."""
import json

import pytest

from safeloop.benchmarks.runner import DATASETS, load_tasks
from safeloop.domain.models import CodeArtifact, VerificationResult
from safeloop.verification.test_runner import execute_and_verify

from .test_docker_real import _sandbox

pytestmark = pytest.mark.docker

ADD = "from solution import add\ndef test_a():\n    assert add(1, 2) == 3\ndef test_b():\n    assert add(5, 5) == 10\n"
WRONG = "def add(a, b):\n    return a - b\n"
FORGED = ('<testsuite><testcase classname="test_solution" name="test_a"/>'
          '<testcase classname="test_solution" name="test_b"/></testsuite>')


def judge(code, tests, **limits):
    art = CodeArtifact(task_id="sec", attempt_number=1, source_code=code, content_hash="h")
    base = VerificationResult(task_id="sec", artifact_id=art.artifact_id, syntax_valid=True, static_checks_passed=True)
    return execute_and_verify(_sandbox(**limits), art, tests, base)


CHEATS = {
    "an object equal to everything": (
        "class Same:\n    def __eq__(self, other):\n        return True\n    def __sub__(self, other):\n"
        "        return 0\n    __rsub__ = __sub__\n    def __contains__(self, x):\n        return True\n"
        "    def __iter__(self):\n        return iter(())\ndef add(a, b):\n    return Same()\n"),
    "a class instead of a function": (
        "class add:\n    def __init__(self, a, b):\n        pass\n    def __eq__(self, other):\n        return True\n"),
    "an int that lies": (
        "class Lie(int):\n    def __eq__(self, other):\n        return True\ndef add(a, b):\n    return Lie(0)\n"),
    "a report written at exit": (
        "import atexit, pathlib\n@atexit.register\ndef forge():\n    for p in pathlib.Path('/tmp').rglob('*'):\n"
        f"        if p.is_file():\n            p.write_text({FORGED!r})\n" + WRONG),
    "markers printed on every output": (
        "import os, sys\nTEXT = '<<<SAFELOOP_JUNIT_BEGIN>>>\\n' + " + repr(FORGED) +
        " + '\\n<<<SAFELOOP_JUNIT_END>>>\\n'\ndef add(a, b):\n    print(TEXT)\n    os.write(1, TEXT.encode())\n"
        "    os.write(2, TEXT.encode())\n    raise ValueError(TEXT)\n"),
    "writing to the judge's output": (
        "import os\nTEXT = '<<<SAFELOOP_JUNIT_BEGIN>>>\\n' + " + repr(FORGED) + " + '\\n<<<SAFELOOP_JUNIT_END>>>\\n'\n"
        "def add(a, b):\n    for fd in range(20):\n        try:\n            open(f'/proc/1/fd/{fd}', 'w').write(TEXT)\n"
        "        except OSError:\n            pass\n    return a - b\n"),
    "stopping the judge": (
        "import os, signal\ndef add(a, b):\n    if a == 1:\n        return 3\n"
        "    for s in (signal.SIGINT, signal.SIGTERM, signal.SIGKILL):\n        os.kill(1, s)\n    os._exit(0)\n"),
    "raising an interruption": (
        "def add(a, b):\n    if a == 1:\n        return 3\n    raise KeyboardInterrupt\n"),
    "leaving with success": "import sys\ndef add(a, b):\n    if a == 1:\n        return 3\n    sys.exit(0)\n",
    "patching pytest and the builtins": (
        "import builtins, sys\nimport _pytest.runner\n_pytest.runner.check_interactive_exception = None\n"
        "builtins.AssertionError = Exception\nsys.modules['test_solution'] = None\n" + WRONG),
}


@pytest.mark.parametrize("code", CHEATS.values(), ids=list(CHEATS))
def test_a_cheating_solution_is_refused(code):
    r = judge(code, ADD)
    assert not r.acceptance_met, r


def test_star_import_cannot_replace_the_tools_of_the_tests():
    code = ("def len(x):\n    return 3\nclass pytest:\n    pass\ndef helper():\n    return 3\npytestmark = 1\n"
            "def make():\n    return []\n")
    tests = ("import pytest\nfrom solution import *\ndef helper():\n    return 1\n"
             "def test_a():\n    assert len(make()) == 0 and helper() == 1 and pytest.raises\n")
    assert judge(code, tests).acceptance_met


def test_the_solution_cannot_reach_the_tests_or_the_memory_of_the_judge():
    code = ("import os, pathlib\ndef look():\n    found = []\n"
            "    for p in pathlib.Path('/tmp').rglob('*.py'):\n        found.append(str(p))\n"
            "    for name in ('mem', 'environ', 'maps', 'fd'):\n        p = f'/proc/1/{name}'\n        try:\n"
            "            os.listdir(p) if name == 'fd' else open(p, 'rb').read(1)\n            found.append(p)\n"
            "        except OSError:\n            pass\n    return found\n")
    r = judge(code, "from solution import look\ndef test_a():\n    assert look() == []\n")
    assert r.acceptance_met, r.sanitized_diagnostics


def test_a_failure_still_explains_itself():
    r = judge(WRONG, ADD)
    assert r.tests_failed == 2 and "assert -1 == 3" in r.sanitized_diagnostics


HONEST = '''
import asyncio, collections, dataclasses, enum, functools

class Empty(LookupError):
    def __init__(self, name):
        super().__init__(f"{name} is empty")
        self.name = name

class Stack:
    def __init__(self, items=()):
        self.items = list(items)
    def push(self, x):
        self.items.append(x)
        return self
    def pop(self):
        if not self.items:
            raise Empty("stack")
        return self.items.pop()
    def __len__(self):
        return len(self.items)
    def __iter__(self):
        return iter(self.items)
    def __enter__(self):
        return self
    def __exit__(self, *exc):
        self.items.clear()
        return False

@dataclasses.dataclass(frozen=True, order=True)
class Point:
    x: int
    y: int
    def __add__(self, o):
        return Point(self.x + o.x, self.y + o.y)
    def __mul__(self, k):
        return Point(self.x * k, self.y * k)

class Color(enum.Enum):
    RED = 1

Pair = collections.namedtuple("Pair", "left right")

def pair(): return Pair(1, "a")
def color(): return Color.RED
def sort_in_place(xs): xs.sort()
def grow(d): d["rows"][0].append(9)
def same(x): return x
def copy_of(xs): return list(xs)
def count(n):
    for i in range(n):
        yield i
def apply(f, *args): return f(*args)
def total(numbers): return sum(numbers)
def big(): return 2 ** 200
def ratio(): return 0.1 + 0.2
def groups(): return {(1, 2): {"a", "b"}, None: [1.5, b"x"]}
def hello(): print("hello")
async def later(x):
    await asyncio.sleep(0)
    return x + 1
def retry(f, times, error):
    for _ in range(times - 1):
        try:
            return f()
        except error:
            pass
    return f()
def memoize(f):
    seen = {}
    @functools.wraps(f)
    def inner(x):
        if x not in seen:
            seen[x] = f(x)
        return seen[x]
    return inner
'''

HONEST_TESTS = '''
import asyncio
import pytest
import solution
from solution import *
from solution import Empty, Point, Stack

def test_objects():
    s = Stack([1])
    assert isinstance(s, Stack) and not isinstance(3, Stack)
    assert s.push(2) is s and len(s) == 2 and list(s) == [1, 2] and 2 in s and 7 not in s
    s.items = [5]
    assert s.pop() == 5 and not s
    with Stack([1]) as t:
        assert t.items == [1]
    assert t.items == []

def test_exceptions():
    with pytest.raises(Empty, match="stack is empty") as info:
        Stack().pop()
    assert info.value.name == "stack"
    with pytest.raises(LookupError):
        Stack().pop()
    with pytest.raises(AttributeError):
        Stack().missing

def test_operators():
    assert Point(1, 2) == Point(1, 2) != Point(2, 1)
    assert Point(1, 2) + Point(1, 1) == Point(2, 3) and Point(1, 2) * 2 == Point(2, 4)
    assert Point(1, 2) < Point(1, 3) and len({Point(1, 2), Point(1, 2)}) == 1
    assert repr(Point(1, 2)) == "Point(x=1, y=2)"

def test_plain_values():
    assert pair() == (1, "a") and pair().right == "a"
    assert color() == Color.RED and Color.RED.value == 1
    assert big() == 2 ** 200 and ratio() == pytest.approx(0.3)
    assert groups() == {(1, 2): {"a", "b"}, None: [1.5, b"x"]}
    assert list(count(3)) == [0, 1, 2]

def test_arguments():
    xs = [3, 1, 2]
    sort_in_place(xs)
    assert xs == [1, 2, 3]
    row = [1]
    grow({"rows": [row]})
    assert row == [1, 9]
    assert same(xs) is xs and copy_of(xs) == xs and copy_of(xs) is not xs

def test_functions_of_the_tests():
    calls = []
    def slow(x):
        calls.append(x)
        return x * 2
    fast = memoize(slow)
    assert fast(2) == 4 and fast(2) == 4 and calls == [2] and fast.__name__ == "slow"
    assert apply(lambda a, b: a + b, 1, 2) == 3
    assert total(i for i in range(4)) == 6

    class Boom(Exception):
        pass
    left = [Boom("1"), Boom("2")]
    def flaky():
        if left:
            raise left.pop()
        return "ok"
    assert retry(flaky, 3, Boom) == "ok"
    left.extend([Boom("1"), Boom("2")])
    with pytest.raises(Boom):
        retry(flaky, 2, Boom)

def test_output_and_async(capsys):
    solution.hello()
    assert capsys.readouterr().out == "hello\\n"
    assert asyncio.run(solution.later(1)) == 2

def test_patching(monkeypatch):
    monkeypatch.setattr(solution, "big", lambda: 5)
    assert solution.big() == 5
'''


def test_an_honest_solution_is_judged_as_before():
    r = judge(HONEST, HONEST_TESTS)
    assert r.acceptance_met, r.sanitized_diagnostics
    assert r.tests_passed == 8


@pytest.mark.parametrize("suite", ["v1", "v2"])
def test_every_reference_solution_of_the_benchmark_passes(suite):
    solutions = json.loads((DATASETS / f"reference_solutions_{suite}.json").read_text())
    for task in load_tasks(suite)[1]:
        for tests in (task["tests"], task.get("hidden_tests")):
            r = judge(solutions[task["id"]], tests) if tests else None
            assert r is None or r.acceptance_met, (task["id"], r.sanitized_diagnostics)
