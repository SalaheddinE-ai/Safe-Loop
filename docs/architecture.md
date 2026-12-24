# Architecture

## Workflow state diagram
```mermaid
stateDiagram-v2
  [*] --> init
  init --> generate
  generate --> finalize: deadline / cost / cancel / provider error
  generate --> validate
  validate --> execute
  execute --> evaluate
  evaluate --> generate: repairable failure and budget left
  evaluate --> finalize: success / infra / limits / stagnation
  finalize --> [*]
```
Loop bounds: attempt budget, deadline, cost check **before** each model call, repeated-artifact (SHA-256) and
stagnation detection (the same code as an earlier attempt, apart from comments and layout), and a LangGraph recursion limit of `6*attempts+10`.

## Data flow
```mermaid
flowchart TD
  T[Task + acceptance tests] --> G[Prompt: generate/repair<br/>evidence fenced as untrusted]
  G --> M[Model] --> X[Extract code, SHA-256, size limit]
  X --> A[AST + static policy]
  A -->|violation: never executed| D
  A --> R[Sandbox: pytest, JUnit]
  R --> E[Parse + sanitize evidence]
  E --> D{Stop policy}
  D -->|repairable| G
  D -->|terminal| F[FinalReport + persisted attempts]
```

## The judge
The container runs two processes. The **judge** (`runner.py`) runs the acceptance tests with pytest. The **candidate**
(`candidate.py`) runs the solution. The judge starts it when the tests write `import solution`, after deleting the test
file, and talks to it over two pipes, one JSON message per line (`wire.py`).

- Plain data (numbers, strings, lists, dicts, dates...) is copied. Anything else stays in the candidate and the tests get
  a stand-in that forwards calls.
- A stand-in compared with plain data is simply different, so an object with `__eq__` returning `True` proves nothing.
- The report is built in the judge's memory. There is no file for the solution to rewrite.
- Both processes have the same user id, so the judge makes itself non-dumpable: the kernel then refuses access to its
  memory and descriptors. It is PID 1 of the container, which its own processes cannot kill, and it ignores `SIGINT`.
- A run counts only if pytest finished with exit code 0.

What this does not cover: a solution can still hard-code the answers the tests expect, since the tests are part of the
prompt, and a method such as `obj.is_valid()` answers for itself.

## Terminal states
SUCCESS, FAILED_VERIFICATION, BUDGET_EXHAUSTED, DEADLINE_EXCEEDED, BLOCKED_BY_POLICY, PROVIDER_ERROR, SANDBOX_ERROR,
CANCELLED (BLOCKED_BY_POLICY: the last attempt was still prohibited code); each carries a `TerminationReason`, the triggering policy, and limitations. Success requires syntax + static
checks + ≥1 passing test + 0 failures; a model's claim of success is never evidence.

## Technology choices and replaceability
| Tech | Why | Replace by |
|---|---|---|
| Pydantic v2 | validated domain models | dataclasses (loses validation) |
| LangGraph | explicit bounded graph | any state machine |
| SQLAlchemy + SQLite | simple persistence, PostgreSQL later | change `SAFELOOP_DB_URL` (+ migrations) |
| Docker SDK | process/FS/network isolation | any `Sandbox` impl (VM, gVisor) |
| FastAPI / Typer | API / CLI over one service layer | any |
| Plain HTML, CSS and JavaScript modules | the page, served by the API; no build step, no dependency | any client of the API |
| Prometheus/Grafana/Loki | metrics / dashboards / logs | any OTLP-compatible stack |
