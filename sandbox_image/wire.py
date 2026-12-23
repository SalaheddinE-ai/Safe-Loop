"""The only channel between the judge (pytest) and the candidate: one JSON message per line.

Values cross as plain data. Anything else stays where it was created and is reached through a
handle, so candidate code never runs inside the judge. No pickle, no eval.
"""
import builtins
import datetime
import decimal
import fractions
import json
import pathlib
from collections import namedtuple

MAX_MESSAGE = 16 * 1024 * 1024
SMALL = 2**63


class Peer:
    """One end of the channel. Subclasses decide what a handle looks like and what to serve."""

    def __init__(self, reader, writer):
        self.reader, self.writer = reader, writer
        self.mine = {}  # objects the other side holds a handle to
        self.exceptions = {}  # exception classes known by name on both sides

    # ---- to be defined by each side
    def handle_of(self, value):
        """The other side's handle if value stands for one of its objects, else None."""
        raise NotImplementedError

    def export(self, value):
        """Describe an object that stays here. May refuse with TypeError."""
        raise NotImplementedError

    def proxy(self, message):
        """Stand-in for an object that lives on the other side."""
        raise NotImplementedError

    def serve(self, message):
        """Do what the other side asks and return the reply."""
        raise NotImplementedError

    # ---- values
    def encode(self, v):
        if v is None or isinstance(v, bool):
            return v
        if isinstance(v, int):
            v = int.__int__(v)
            return v if -SMALL < v < SMALL else {"i": hex(v)}
        if isinstance(v, float):
            return float.__float__(v)
        if isinstance(v, str):
            return str.__str__(v)
        many = lambda items: [self.encode(x) for x in items]
        if isinstance(v, tuple):
            fields = getattr(type(v), "_fields", None)
            return {"n": [type(v).__name__, list(fields), many(v)]} if fields else {"t": many(v)}
        if isinstance(v, dict):
            return {"d": [many(pair) for pair in v.items()]}
        for tag, kind in (("l", list), ("s", set), ("f", frozenset)):
            if isinstance(v, kind):
                return {tag: many(v)}
        if isinstance(v, bytes):
            return {"b": v.hex()}
        if isinstance(v, complex):
            return {"c": [v.real, v.imag]}
        if isinstance(v, range):
            return {"r": many((v.start, v.stop, v.step))}
        if isinstance(v, decimal.Decimal):
            return {"D": str(v)}
        if isinstance(v, fractions.Fraction):
            return {"F": many((v.numerator, v.denominator))}
        if isinstance(v, datetime.timedelta):
            return {"m": [v.days, v.seconds, v.microseconds]}
        for tag, kind in (("dt", datetime.datetime), ("da", datetime.date), ("ti", datetime.time)):
            if isinstance(v, kind):
                return {tag: v.isoformat()}
        if isinstance(v, pathlib.PurePath):
            return {"p": str(v)}
        if (handle := self.handle_of(v)) is not None:
            return {"yours": handle}
        if isinstance(v, type):
            if issubclass(v, BaseException):
                return {"E": self.describe_exception(v)}
            if getattr(builtins, v.__name__, None) is v:
                return {"T": v.__name__}
        return self.export(v)

    def decode(self, m):
        if not isinstance(m, dict):
            if m is None or isinstance(m, (bool, int, float, str)):
                return m
            raise ValueError("malformed message")
        many = lambda items: [self.decode(x) for x in items]
        if "mine" in m:
            return self.proxy(m)
        ((tag, x),) = m.items()
        if tag == "yours":
            return self.mine[x]
        if tag == "n":
            return namedtuple(x[0], x[1])(*many(x[2]))
        if tag == "d":
            return {k: v for k, v in map(many, x)}
        if tag == "E":
            return self.exception_class(x)
        if tag == "T":
            kind = getattr(builtins, x)
            if not isinstance(kind, type):
                raise ValueError("malformed message")
            return kind
        return {
            "i": lambda: int(x, 16),
            "l": lambda: many(x),
            "t": lambda: tuple(many(x)),
            "s": lambda: set(many(x)),
            "f": lambda: frozenset(many(x)),
            "b": lambda: bytes.fromhex(x),
            "c": lambda: complex(*x),
            "r": lambda: range(*many(x)),
            "D": lambda: decimal.Decimal(x),
            "F": lambda: fractions.Fraction(*many(x)),
            "m": lambda: datetime.timedelta(*x),
            "dt": lambda: datetime.datetime.fromisoformat(x),
            "da": lambda: datetime.date.fromisoformat(x),
            "ti": lambda: datetime.time.fromisoformat(x),
            "p": lambda: pathlib.Path(x),
        }[tag]()

    # ---- exceptions: the same class hierarchy exists on both sides, by name
    def describe_exception(self, cls):
        if getattr(builtins, cls.__name__, None) is cls:
            return [cls.__name__, []]
        name = vars(cls).get("_wire_name") or f"{cls.__module__}.{cls.__qualname__}"
        self.exceptions[name] = cls
        bases = [b for b in cls.__bases__ if issubclass(b, BaseException)]
        return [name, [self.describe_exception(b) for b in bases]]

    def exception_class(self, tree):
        name, bases = tree
        if not bases:
            cls = getattr(builtins, name)
            if not (isinstance(cls, type) and issubclass(cls, BaseException)):
                raise ValueError("malformed message")
            return cls
        if name not in self.exceptions:
            self.exceptions[name] = type(
                name.rsplit(".", 1)[-1], tuple(self.exception_class(b) for b in bases),
                {"__str__": lambda e: getattr(e, "_text", ""), "_wire_name": name},
            )
        return self.exceptions[name]

    def encode_exception(self, exc):
        def simple(v):
            try:
                return self.encode(v)
            except Exception:
                return f"<{type(v).__name__}>"

        try:
            text = str(exc)
        except Exception:
            text = ""
        return {"class": self.describe_exception(type(exc)), "args": [simple(a) for a in exc.args],
                "attrs": {k: simple(v) for k, v in vars(exc).items()}, "text": text}

    def decode_exception(self, m):
        cls = self.exception_class(m["class"])
        args = [self.decode(a) for a in m["args"]]
        try:
            exc = cls(*args)
        except Exception:
            exc = cls.__new__(cls)
            exc.args = tuple(args)
        for name, value in {**m["attrs"], "_text": m["text"]}.items():
            try:
                object.__setattr__(exc, name, self.decode(value))
            except (AttributeError, TypeError):
                pass
        return exc

    # ---- messages
    def send(self, message):
        line = json.dumps(message).encode() + b"\n"
        if len(line) > MAX_MESSAGE:
            raise ValueError("value too large to leave the solution")
        self.writer.write(line)
        self.writer.flush()

    def receive(self):
        line = self.reader.readline(MAX_MESSAGE)
        if not line.endswith(b"\n"):
            raise EOFError
        return json.loads(line)

    def request(self, message):
        """Send a request, serve the other side's own requests meanwhile, return the reply."""
        self.send(message)
        while True:
            reply = self.receive()
            if "do" not in reply:
                return reply
            self.answer(reply)

    def answer(self, message):
        try:
            reply = self.serve(message)
        except BaseException as exc:
            reply = {"error": self.encode_exception(exc)}
        try:
            self.send(reply)
        except (ValueError, TypeError, RecursionError) as exc:
            self.send({"error": self.encode_exception(exc)})
