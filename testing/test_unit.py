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


@pytest.fixture
def internal_error(pytester):
    pytester.makeconftest(
        """
        def pytest_runtest_makereport(item, call):
            if call.when == "call" and item.name == "test_boom":
                raise RuntimeError("<BOOM>")
    """
    )
    pytester.makepyfile(
        """
        def test_pass(): pass
        def test_boom(): pass
    """
    )


def assert_internal_error(pytester):
    html = (pytester.path / "report.html").read_text(encoding="utf-8")
    page = BeautifulSoup(html, "html.parser")
    assert_that(page.select_one("span.error").string).contains("1 Errors")

    container = page.select_one("#data-container")
    tests = json.loads(container["data-jsonblob"])["tests"]
    (error,) = tests["internal error"]
    assert_that(error["result"]).is_equal_to("Error")
    assert_that(error["log"]).contains("RuntimeError: &lt;BOOM&gt;")
    return error


@pytest.mark.parametrize("cmd_flags", [[], ["--self-contained-html"], ["-n1"]])
def test_internal_error(pytester, internal_error, cmd_flags):
    run(pytester, cmd_flags=cmd_flags)
    assert_internal_error(pytester)


def test_internal_error_with_modified_results_table(pytester, internal_error):
    pytester.makepyfile(
        modify_table="""
        def pytest_html_results_table_header(cells):
            cells.insert(1, "<th>Description</th>")
            cells.pop()

        def pytest_html_results_table_row(report, cells):
            raise ValueError("broken hook")
    """
    )
    pytester.syspathinsert()
    run(pytester, cmd_flags=["-p", "modify_table", "-k", "test_boom"])

    error = assert_internal_error(pytester)
    assert_that(error["resultsTableRow"]).is_equal_to(
        [
            '<td class="col-result">Error</td>',
            "<td></td>",
            '<td class="col-testId">internal error</td>',
            '<td class="col-duration">0 ms</td>',
        ]
    )
