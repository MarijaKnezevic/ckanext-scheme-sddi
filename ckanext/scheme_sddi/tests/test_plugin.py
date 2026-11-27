"""Tests for plugin.py (CKAN 2.9 to 2.12)."""
import pytest

import ckan.plugins as plugins
import ckan.plugins.toolkit as tk


@pytest.mark.ckan_config("ckan.plugins", "scheme_sddi")
@pytest.mark.usefixtures("with_plugins")
def test_plugin_loaded():
    assert plugins.plugin_loaded("scheme_sddi")


@pytest.mark.ckan_config("ckan.plugins", "scheme_sddi")
@pytest.mark.usefixtures("with_plugins")
@pytest.mark.parametrize("name", [
    "required_tags",
    "composite_group2json",
    "composite_repeating_group2json",
    "float_validator",
])
def test_validators_registered(name):
    assert tk.get_validator(name)


@pytest.mark.ckan_config("ckan.plugins", "scheme_sddi")
@pytest.mark.usefixtures("with_plugins", "with_request_context")
def test_helpers_registered():
    assert tk.h.composite_is_list([1]) is True
