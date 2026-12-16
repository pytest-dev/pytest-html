# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
import warnings
from typing import Optional

import pytest

extras_stash_key = pytest.StashKey[tuple[list[dict[str, Optional[str]]], int]]()


@pytest.fixture
def extra(extras):
    """DEPRECATED: Add details to the HTML reports.

    .. code-block:: python

        import pytest_html


        def test_foo(extra):
            extra.append(pytest_html.extras.url("https://www.example.com/"))
    """
    warnings.warn(
        "The 'extra' fixture is deprecated and will be removed in a future release"
        ", use 'extras' instead.",
        DeprecationWarning,
    )
    return extras


@pytest.fixture
def extras(request):
    """Add details to the HTML reports.

    .. code-block:: python

        import pytest_html


        def test_foo(extras):
            extras.append(pytest_html.extras.url("https://www.example.com/"))
    """
    entries = []
    request.node.stash[extras_stash_key] = entries, 0
    return entries
