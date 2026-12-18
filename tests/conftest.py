# SPDX-License-Identifier: EUPL-1.2
"""Test configuration: skip tests marked private_set unless AI4E_PRIVATE_SET is set."""

import os

import pytest


def pytest_collection_modifyitems(config, items):
    if os.environ.get("AI4E_PRIVATE_SET"):
        return
    skip = pytest.mark.skip(reason="AI4E_PRIVATE_SET is not set")
    for item in items:
        if item.get_closest_marker("private_set"):
            item.add_marker(skip)
