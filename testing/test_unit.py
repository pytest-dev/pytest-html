import importlib.resources
import sys
from pathlib import Path

import pytest
from assertpy import assert_that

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


@pytest.mark.parametrize(
    "flags", [["--co"], ["--collect-only", "--self-contained-html"]]
)
def test_collect_only_lists_selected_items(pytester, flags):
    pytester.makepyfile(
        test_sample="""
        import pytest

        @pytest.mark.parametrize("value", [1, 2], ids=["<one>", "two"])
        def test_selected(value):
            assert False

        def test_other():
            assert False
        """
    )
    result = run(pytester, cmd_flags=[*flags, "-k", "selected"])
    assert result.ret == pytest.ExitCode.OK
    html = (pytester.path / "report.html").read_text(encoding="utf-8")
    assert "Collected tests (2)" in html
    assert "Collection only. No tests were run." in html
    assert "test_sample.py::test_selected[&lt;one&gt;]" in html
    assert "test_sample.py::test_selected[two]" in html
    assert "test_other" not in html


def test_normal_run_omits_collection_list(pytester):
    pytester.makepyfile("def test_pass(): pass")
    run(pytester).assert_outcomes(passed=1)
    html = (pytester.path / "report.html").read_text(encoding="utf-8")
    assert "Collected tests (" not in html
    assert 'class="run-count"' in html


def test_collect_only_no_selected_items(pytester):
    pytester.makepyfile("def test_example(): pass")
    result = run(pytester, cmd_flags=["--co", "-k", "missing"])
    assert result.ret == pytest.ExitCode.NO_TESTS_COLLECTED
    html = (pytester.path / "report.html").read_text(encoding="utf-8")
    assert "Collected tests (0)" in html


def test_collect_only_preserves_collection_errors(pytester):
    pytester.makepyfile(
        test_good="def test_example(): pass",
        test_bad="raise ValueError('broken collection')",
    )
    result = run(pytester, cmd_flags=["--collect-only"])
    assert result.ret == pytest.ExitCode.INTERRUPTED
    html = (pytester.path / "report.html").read_text(encoding="utf-8")
    assert "Collected tests (1)" in html
    assert "test_good.py::test_example" in html
    assert "broken collection" in html
