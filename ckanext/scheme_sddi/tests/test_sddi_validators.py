"""Tests for validators.py."""
from collections import defaultdict

import pytest

import ckan.lib.navl.dictization_functions as df

import ckanext.scheme_sddi.validators as validators


def _call(validator, value):
    key = ("field",)
    data = {key: value}
    errors = defaultdict(list)
    validator(key, data, errors, {})
    return data[key], errors[key]


def test_float_validator_normalises_value():
    value, errors = _call(validators.float_validator, "3")
    assert value == "3.0"
    assert errors == []


@pytest.mark.usefixtures("with_request_context")
def test_float_validator_rejects_text():
    with pytest.raises(df.StopOnError):
        _call(validators.float_validator, "abc")


def test_float_validator_ignores_empty():
    value, errors = _call(validators.float_validator, "")
    assert value == ""
    assert errors == []
