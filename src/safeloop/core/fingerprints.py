"""Content hashing (SHA-256) and AST fingerprints.

Two sources with the same fingerprint are the same code, apart from comments and layout. Names and
constants count: changing `n < 10` into `n < 11` can be the whole repair.
"""
import ast
import hashlib


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def code_fingerprint(source: str) -> str | None:
    try:
        return sha256_hex(ast.dump(ast.parse(source)))
    except SyntaxError:
        return None
