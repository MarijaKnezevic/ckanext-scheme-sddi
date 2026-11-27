"""Tests for helpers.py."""
import datetime

import ckanext.scheme_sddi.helpers as helpers


def test_composite_get_as_dict():
    assert helpers.composite_get_as_dict({"a": 1}) == {"a": 1}
    assert helpers.composite_get_as_dict('{"a": 1}') == {"a": 1}
    assert helpers.composite_get_as_dict("not json") == {}


def test_composite_join_list():
    assert helpers.composite_join_list(["a", "b"]) == "a, b"
    assert helpers.composite_join_list("a") == "a"


def test_composite_is_mail():
    assert helpers.composite_is_mail("someone@example.com")
    assert not helpers.composite_is_mail("not a mail")


def test_composite_get_value_dict_from_form_and_db():
    form_data = {"contact-name": "Ana", "contact-email": "ana@example.com"}
    assert helpers.composite_get_value_dict("contact", form_data) == {
        "name": "Ana", "email": "ana@example.com"}

    db_data = {"contact": '{"name": "Ana"}'}
    assert helpers.composite_get_value_dict("contact", db_data) == {"name": "Ana"}


def test_composite_repeating_get_value_dict_list_blank_form():
    subfields = [{"field_name": "name"}, {"field_name": "email"}]
    assert helpers.composite_repeating_get_value_dict_list(
        "author", subfields, {}) == [{"name": "", "email": ""}]


def test_composite_get_default_value():
    assert helpers.composite_get_default_value("composite_current_year") == \
        str(datetime.datetime.now().year)
    assert helpers.composite_get_default_value("x") == "x"
