import base64
import importlib.resources
import json
import sys
from pathlib import Path

import pytest
from assertpy import assert_that
from bs4 import BeautifulSoup

pytest_plugins = ("pytester",)


def run(pytester, path="report.html", cmd_flags=None):
    cmd_flags = cmd_flags or []
    path = pytester.path.joinpath(path)
    return pytester.runpytest("--html", path, *cmd_flags)


def file_content():
    return (
        importlib.resources.files("pytest_html")
        .joinpath("assets", "style.css")
        .read_bytes()
        .decode("utf-8")
        .strip()
    )


def test_duration_format_deprecation_warning(pytester):
    pytester.makeconftest(
        """
        import pytest
        @pytest.hookimpl(hookwrapper=True)
        def pytest_runtest_makereport(item, call):
            outcome = yield
            report = outcome.get_result()
            setattr(report, "duration_formatter", "%H:%M:%S.%f")
    """
    )
    pytester.makepyfile("def test_pass(): pass")
    result = run(pytester)
    result.assert_outcomes(passed=1)
    result.stdout.fnmatch_lines(
        [
            "*DeprecationWarning: 'duration_formatter'*",
        ],
    )


def test_html_results_summary_hook(pytester):
    pytester.makeconftest(
        """
        import pytest

        def pytest_html_results_summary(prefix, summary, postfix, session):
            print(prefix)
            print(summary)
            print(postfix)
            print(session)
    """
    )

    pytester.makepyfile("def test_pass(): pass")
    result = run(pytester)
    result.assert_outcomes(passed=1)


def test_chdir(pytester):
    pytester.makepyfile(
        """
        import pytest

        @pytest.fixture
        def changing_dir(tmp_path, monkeypatch):
            monkeypatch.chdir(tmp_path)

        def test_function(changing_dir):
            pass
    """
    )
    report_path = Path("reports") / "report.html"
    page = pytester.runpytest("--html", str(report_path))
    assert page.ret == 0
    assert (
        f"Generated html report: {(pytester.path / report_path).as_uri()}"
    ) in page.outlines[-2]


@pytest.mark.skipif(not hasattr(pytest, "SubtestReport"), reason="Requires pytest 9")
@pytest.mark.parametrize("terminal", [True, False])
def test_subtests_are_reported_in_the_parent_row(pytester, monkeypatch, terminal):
    pytester.makeini("[pytest]\ngenerate_report_on_test = True")
    test_file = pytester.makepyfile(
        """
        import pytest
        from pytest_html import extras as html_extras

        def test_mixed(subtests, extras):
            with subtests.test("passing"):
                print("successful subtest output")
                extras.append(html_extras.text("attachment from successful subtest"))
            extras.clear()
            with subtests.test("first", sample=1):
                assert False, "first failed assertion"
            with subtests.test("second", sample=2):
                assert False, "second failed assertion"

        def test_skipped_subtest(subtests):
            with subtests.test("skipping"):
                pytest.skip("skip the subtest")

        @pytest.fixture
        def check_during_teardown(subtests):
            yield
            with subtests.test("during teardown"):
                assert False, "teardown failed assertion"

        def test_teardown_subtest(check_during_teardown):
            pass

        @pytest.fixture
        def cleanup(subtests):
            yield
            with subtests.test("cleanup output"):
                print("successful cleanup")
            with subtests.test("cleanup skipped"):
                pytest.skip("skip cleanup")

        def test_cleanup(cleanup, subtests):
            print("parent output")
            with subtests.test("body"):
                print("body output")

        @pytest.fixture
        def skip_setup(cleanup):
            pytest.skip("skip setup")

        def test_no_call(skip_setup):
            pass

        @pytest.mark.xfail(raises=ValueError, reason="known issue", strict=False)
        def test_unexpected(subtests):
            with subtests.test(msg="wrong total"):
                assert 2 + 2 == 5, "unexpected arithmetic failure"

        def test_plain():
            pass
        """
    )
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    flags = [
        "-p",
        "pytest_html.plugin",
        "-p",
        "pytest_metadata.plugin",
        "-p",
        "pytest_html.fixtures",
        "--self-contained-html",
    ]
    if not terminal:
        flags += ["-p", "no:terminal"]
    result = run(pytester, cmd_flags=flags)

    assert result.ret == pytest.ExitCode.TESTS_FAILED
    page = BeautifulSoup((pytester.path / "report.html").read_text(), "html.parser")
    tests = json.loads(page.select_one("#data-container")["data-jsonblob"])["tests"]
    (mixed,) = tests[f"{test_file.name}::test_mixed"]
    assert mixed["result"] == "Failed"
    assert "[first] (sample=1)" in mixed["log"]
    assert "AssertionError: first failed assertion" in mixed["log"]
    assert "[second] (sample=2)" in mixed["log"]
    assert "AssertionError: second failed assertion" in mixed["log"]
    assert "Captured stdout call" in mixed["log"]
    assert "successful subtest output" in mixed["log"]
    (attachment,) = mixed["extras"]
    assert base64.b64decode(attachment["content"].split(",", 1)[1]) == (
        b"attachment from successful subtest"
    )
    (skipped,) = tests[f"{test_file.name}::test_skipped_subtest"]
    assert skipped["result"] == "Passed"
    assert "skip the subtest" in skipped["log"]
    call, teardown = tests[f"{test_file.name}::test_teardown_subtest"]
    assert call["result"] == "Passed"
    assert teardown["result"] == "Error"
    assert teardown["testId"].endswith("::teardown")
    assert "AssertionError: teardown failed assertion" in teardown["log"]
    (cleanup,) = tests[f"{test_file.name}::test_cleanup"]
    assert cleanup["result"] == "Passed"
    assert "body output" in cleanup["log"]
    assert cleanup["log"].count("parent output") == 1
    (no_call,) = tests[f"{test_file.name}::test_no_call"]
    assert no_call["result"] == "Skipped"
    for row in (cleanup, no_call):
        assert row["log"].count("successful cleanup") == 1
        assert row["log"].count("skip cleanup") == 1
    (unexpected,) = tests[f"{test_file.name}::test_unexpected"]
    assert unexpected["result"] == "Failed"
    assert "unexpected arithmetic failure" in unexpected["log"]
    (plain,) = tests[f"{test_file.name}::test_plain"]
    assert plain["result"] == "Passed"


@pytest.fixture
def css_file_path(pytester):
    css_one = """
        h1 {
          color: red;
        }
    """
    css_two = """
        h2 {
          color: blue;
        }
    """
    css_dir = pytester.path / "extra_css"
    css_dir.mkdir()
    file_path = css_dir / "one.css"
    with open(file_path, "w") as f:
        f.write(css_one)

    pytester.makefile(".css", two=css_two)
    pytester.makepyfile("def test_pass(): pass")

    return file_path


@pytest.fixture(params=[True, False])
def expandvar(request, css_file_path, monkeypatch):
    if request.param:
        monkeypatch.setenv("EXTRA_CSS", str(css_file_path))
        return "%EXTRA_CSS%" if sys.platform == "win32" else "${EXTRA_CSS}"
    return css_file_path


def test_custom_css(pytester, css_file_path, expandvar):
    result = run(
        pytester, "report.html", cmd_flags=["--css", expandvar, "--css", "two.css"]
    )
    result.assert_outcomes(passed=1)

    path = pytester.path.joinpath("assets", "style.css")

    with open(str(path)) as f:
        css = f.read()
        assert_that(css).contains("* " + str(css_file_path)).contains("* two.css")


def test_custom_css_selfcontained(pytester, css_file_path, expandvar):
    result = run(
        pytester,
        "report.html",
        cmd_flags=[
            "--css",
            expandvar,
            "--css",
            "two.css",
            "--self-contained-html",
        ],
    )
    result.assert_outcomes(passed=1)

    with open(pytester.path / "report.html") as f:
        html = f.read()
        assert_that(html).contains("* " + str(css_file_path)).contains("* two.css")
