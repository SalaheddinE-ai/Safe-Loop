"""Runs the candidate solution in a process of its own and serves the judge's requests."""
import asyncio
import contextlib
import copy
import inspect
import io
import operator
import sys
import types

from wire import Peer


class Callback:
    """A function or an iterator that belongs to the tests."""

    def __init__(self, peer, handle, name):
        self._peer, self._handle, self.__name__ = peer, handle, name

    def _ask(self, what, *args, **kwargs):
        p = self._peer
        reply = p.request({"do": what, "args": [p.encode(a) for a in (self, *args)],
                           "kwargs": {k: p.encode(v) for k, v in kwargs.items()}})
        if "error" in reply:
            raise p.decode_exception(reply["error"])
        return p.decode(reply["value"])

    def __call__(self, *args, **kwargs):
        return self._ask("call", *args, **kwargs)

    def __iter__(self):
        return self

    def __next__(self):
        return self._ask("next")


async def _finish(awaitable):
    return await awaitable


ACTIONS = {
    "get": getattr, "set": setattr, "delete": delattr, "isinstance": isinstance,
    "str": str, "repr": repr, "len": len, "iter": iter, "next": next, "hash": hash,
    "copy": copy.copy, "deepcopy": copy.deepcopy,
    "enter": lambda o: type(o).__enter__(o), "exit": lambda o, *a: type(o).__exit__(o, *a),
    "await": lambda o: asyncio.run(_finish(o)),
    "call": lambda f, *args, **kwargs: f(*args, **kwargs),
}


class Candidate(Peer):
    module = None

    def handle_of(self, value):
        return value._handle if type(value) is Callback else None

    def export(self, value):
        self.mine[id(value)] = value
        kind = "coroutine" if inspect.iscoroutine(value) else type(value).__name__
        return {"mine": id(value), "kind": kind}

    def proxy(self, message):
        return Callback(self, message["mine"], message["kind"])

    def serve(self, message):
        what = message["do"]
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed), contextlib.redirect_stderr(printed):
            if what == "import":
                self.load(message["source"])
                return {"value": self.encode(self.module), "names": [
                    n for n in getattr(self.module, "__all__", vars(self.module)) if n[:1] != "_"]}
            args = [self.decode(a) for a in message["args"]]
            kwargs = {k: self.decode(v) for k, v in message["kwargs"].items()}
            action = ACTIONS.get(what) or getattr(operator, what)
            try:
                result = action(*args, **kwargs)
                every = [*args, *kwargs.values()]
                same = [i for i, a in enumerate(every) if a is result and isinstance(a, (list, dict, set))]
                reply = {"argument": same[0]} if same else {"value": self.encode(result)}
            except BaseException as exc:
                every = [*args, *kwargs.values()]
                reply = {"error": self.encode_exception(exc)}
        # what the call did to the lists, dicts and sets it was given
        reply["after"] = {i: self.encode(a) for i, a in enumerate(every) if isinstance(a, (list, dict, set))}
        reply["printed"] = printed.getvalue()
        return reply

    def load(self, source):
        self.module = types.ModuleType("solution")
        sys.modules["solution"] = self.module
        exec(compile(source, "solution.py", "exec"), vars(self.module))


if __name__ == "__main__":
    peer = Candidate(open(int(sys.argv[1]), "rb"), open(int(sys.argv[2]), "wb"))
    with contextlib.suppress(EOFError, BrokenPipeError):
        while True:
            peer.answer(peer.receive())
