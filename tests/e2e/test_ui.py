"""The page in a real browser, against a live API. Only the model and the sandbox are test doubles."""
import os
import re
import socket
import threading
import time

import pytest
import uvicorn

from safeloop.agents.providers.fake import FakeProvider
from safeloop.api.app import UI_FILES, WEB, create_app
from safeloop.domain.models import TaskSpec
from tests.helpers import ScriptedSandbox, junit

sync_api = pytest.importorskip("playwright.sync_api", reason="needs playwright")
expect = sync_api.expect
TESTS = """from solution import add

def test_small():
    assert add(1, 2) == 3

def test_negative():
    assert add(-1, 1) == 0
"""
WRONG = "def add(a, b):\n    return a - b  # ONE\n"
CLOSER = "def add(a, b):\n    return abs(a) + abs(b)  # TWO\n"
RIGHT = "def add(a, b):\n    return a + b  # THREE\n"


def answer(code):
    return f"```python\n{code}```"


def judged(small, negative):
    from safeloop.sandbox.base import RawExecution
    text = junit([("test_small", small), ("test_negative", negative)]).replace("assert failed", "assert -1 == 3")
    return RawExecution(stdout=text, stderr="", exit_code=0 if small and negative else 1, duration=0.4)


@pytest.fixture
def sandbox():
    return ScriptedSandbox({"# ONE": judged(False, False), "# TWO": judged(True, False), "# THREE": judged(True, True)})


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as p:
        for channel in (None, "msedge", "chrome"):
            try:
                b = p.chromium.launch(channel=channel)
                break
            except sync_api.Error:
                continue
        else:
            if os.environ.get("CI"):
                pytest.fail("no browser: run `playwright install chromium`")
            pytest.skip("no browser: run `playwright install chromium`")
        yield b
        b.close()


@pytest.fixture
def serve(manager):
    started = []

    def start(**options):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(create_app(manager, rate_limit_per_minute=0, **{"api_token": "", **options}),
                                               host="127.0.0.1", port=port, log_level="warning"))
        thread = threading.Thread(target=server.run, daemon=True); thread.start()
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.05)
        started.append((server, thread))
        return f"http://127.0.0.1:{port}"
    yield start
    for server, thread in started:
        server.should_exit = True; server.force_exit = True; thread.join(5)


@pytest.fixture
def page(browser):
    context = browser.new_context(viewport={"width": 1366, "height": 768}, locale="en-GB")
    p = context.new_page(); problems = []
    p.on("pageerror", lambda e: problems.append(str(e)))
    p.on("console", lambda m: problems.append(m.text) if "Content Security" in m.text else None)
    p.set_default_timeout(8000)
    yield p
    context.close()
    assert problems == []


def done(manager, *codes, request="Implement add(a, b) returning the sum", **kw):
    spec = TaskSpec(user_request=request, test_strategy=TESTS, **kw)
    manager.submit(spec, provider_override=FakeProvider([answer(c) for c in codes])); manager.wait(spec.task_id)
    return spec.task_id


def contact(page, name):
    return page.get_by_role("button", name=re.compile(f"^{name},"))


def test_the_circuit_shows_where_the_loop_is_cut_and_moves_with_the_attempt(manager, serve, page):
    done(manager, WRONG, CLOSER, RIGHT)
    page.goto(serve())
    expect(contact(page, "test_negative")).to_have_accessible_name("test_negative, closed")
    expect(page.locator(".lampt")).to_have_text("Accepted")
    expect(page.locator(".w.live")).to_have_count(7)  # 5 contacts, 6 wires, and the way back
    page.get_by_role("radio", name="Attempt 1").click()
    expect(contact(page, "test_small")).to_have_accessible_name("test_small, open")
    expect(page.locator(".lampt")).to_have_text("Cut")
    expect(page.locator(".w.live")).to_have_count(4)  # the current stops at the first open contact
    expect(page.locator(".gap")).to_have_text("Got-1Expected3")
    page.get_by_role("radio", name="Attempt 1").press("ArrowRight")
    expect(page.locator(".code .new")).to_have_text("    return abs(a) + abs(b)  # TWO")
    contact(page, "test_small").press("Enter")
    expect(page.locator(".why")).to_contain_text("This test passes.")
    with page.expect_download() as d:
        page.get_by_role("button", name="Download").click()
    assert d.value.suggested_filename == "solution_attempt2.py"


def test_a_copied_answer_is_said_and_prints_black_on_the_light_table(manager, serve, page):
    task = done(manager, WRONG, WRONG)
    page.goto(f"{serve()}/#/task/{task}")
    expect(page.locator(".same")).to_have_text("Same code as attempt 1: no contact could move.")
    expect(page.locator(".why")).to_contain_text("already tried")
    page.get_by_role("link", name="Compare attempts").click()
    expect(page.locator(".verdict")).to_contain_text("All black")
    page.go_back()
    expect(page.locator("#circuit svg")).to_be_visible()


def test_the_light_table_aligns_and_spreads_the_sheets(manager, serve, page):
    task = done(manager, WRONG, CLOSER, RIGHT)
    page.goto(f"{serve()}/#/task/{task}/compare")
    expect(page.locator(".sheet")).to_have_count(3)
    left = "() => [...document.querySelectorAll('.sheet')].map((e) => e.offsetLeft)"
    assert page.evaluate(left) == [0, 0, 0]
    page.get_by_label("Spread the sheets").press("End")
    spread = page.evaluate(left)
    assert spread[0] == 0 and spread[1] > 100 and spread[2] > spread[1]
    page.get_by_role("button", name="Attempt 2").click()
    expect(page.locator(".sheet")).to_have_count(2)
    assert page.locator(".sheet").first.locator("div").all_text_contents() == ["def add(a, b):", WRONG.split("\n")[1], ""]


def test_prohibited_code_never_reaches_the_tests(manager, serve, page):
    done(manager, "import os\n", maximum_attempts=1)
    page.goto(serve())
    expect(contact(page, "Allowed code")).to_have_accessible_name("Allowed code, open")
    expect(page.locator(".why")).to_contain_text("import 'os' is prohibited")
    for name in ("Execution", "test_small"):
        expect(contact(page, name)).to_have_accessible_name(f"{name}, not reached")


def test_each_test_written_adds_a_contact_and_the_task_runs(manager, serve, page):
    page.goto(serve())  # no task yet: the page opens on the wiring
    expect(page.locator(".k")).to_have_count(4)
    page.get_by_label("Acceptance tests").fill(TESTS)
    expect(page.locator(".k")).to_have_count(5)
    page.get_by_role("button", name="Power on").click()
    expect(page.get_by_role("alert").filter(has_text="10 characters")).to_be_visible()
    page.get_by_label("What the code must do").fill("Implement add(a, b) returning the sum")
    page.get_by_label("Attempts (1 to 10)").fill("2")
    page.get_by_role("button", name="Power on").click()
    expect(page.locator("#req")).to_have_text("Implement add(a, b) returning the sum")
    expect(page.locator(".rail [aria-current]")).to_have_text("add")
    page.get_by_role("button", name="Edit and run again").click()
    expect(page.get_by_label("Attempts (1 to 10)")).to_have_value("2")


class Held(FakeProvider):
    """Answers the first attempt at once; the second waits until the test lets it go."""
    def __init__(self, codes):
        super().__init__([answer(c) for c in codes]); self.go = threading.Event()

    def repair_code(self, prompt, *, timeout):
        self.go.wait(20)
        return super().repair_code(prompt, timeout=timeout)


@pytest.mark.parametrize("stopped", [False, True])
def test_a_running_task_is_followed_live_and_can_be_stopped(manager, serve, page, stopped):
    model = Held([WRONG, RIGHT])
    spec = TaskSpec(user_request="Implement add(a, b) returning the sum", test_strategy=TESTS)
    manager.submit(spec, provider_override=model)
    try:
        page.goto(serve())
        expect(page.locator(".plate").first).to_contain_text("The model is working on attempt 2.")
        expect(contact(page, "test_small")).to_have_accessible_name("test_small, waiting")
        if stopped:
            page.get_by_role("button", name="Stop").click()
            expect(page.get_by_role("button", name="Stopping…")).to_be_disabled()
    finally:
        model.go.set()
    if stopped:
        expect(page.locator(".why")).to_contain_text("you stopped it")
    else:
        expect(page.locator(".lampt")).to_have_text("Accepted")
        expect(page.locator(".rail .dot.ok")).to_have_count(1)


def test_code_and_requests_are_shown_as_text_never_run(manager, serve, page):
    evil = "<img src=x onerror=\"document.title='owned'\">"
    done(manager, f"x = '''{evil}'''  # ONE\n", request=f"Implement add {evil}", maximum_attempts=1)
    page.goto(serve())
    expect(page.locator(".code")).to_contain_text("onerror")
    assert page.locator("main img, header img").count() == 0 and page.title() == "Safe-Loop"


def test_the_token_is_asked_for_and_a_wrong_one_refused(manager, serve, page):
    done(manager, RIGHT)
    page.goto(serve(api_token="right"))
    for value in ("wrong", "right"):
        page.get_by_label("Access token").fill(value)
        page.get_by_role("button", name="Continue").click()
        if value == "wrong":
            expect(page.get_by_text("This token was refused.")).to_be_visible()
    expect(page.locator(".lampt")).to_have_text("Accepted")


def test_a_missing_sandbox_and_a_dead_api_are_said(manager, serve, page):
    done(manager, RIGHT)
    manager._sandbox_health = lambda: (False, "docker daemon unreachable")
    page.goto(serve())
    expect(page.locator("#alarm")).to_contain_text("docker daemon unreachable")
    page.route("**/api/v1/tasks*", lambda r: r.abort())
    page.get_by_label("Show").select_option("SUCCESS")
    expect(page.locator("#alarm")).to_contain_text("The API does not answer")
    page.unroute("**/api/v1/tasks*")
    expect(page.locator("#alarm")).not_to_contain_text("The API does not answer")  # it tried again


def test_french_and_small_screens(manager, serve, page):
    done(manager, WRONG, RIGHT)
    page.set_viewport_size({"width": 360, "height": 740})
    page.goto(serve())
    page.get_by_role("button", name="Afficher en français").click()
    expect(page.locator(".lampt")).to_have_text("Accepté")
    expect(page.locator("#circuit svg")).to_have_class("up")
    assert page.evaluate("document.documentElement.scrollWidth") <= 360
    page.reload()
    expect(page.locator("html")).to_have_attribute("lang", "fr")


def test_every_sentence_exists_in_both_languages():
    text = (WEB / "text.js").read_text("utf-8")
    keys = set(re.findall(r'(\w+): \["(?:[^"\\]|\\.)+", "(?:[^"\\]|\\.)+"\]', text))
    used = set()
    for name in UI_FILES:
        used |= set(re.findall(r'\bt\("(\w+)"', (WEB / name).read_text("utf-8")))
    assert used <= keys and len(used) > 40
    assert {f.name for f in WEB.iterdir()} == set(UI_FILES)
