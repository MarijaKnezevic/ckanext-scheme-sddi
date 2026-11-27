"""Tests for views.py."""
import pytest

URL = "/dataset/some-dataset/restricted_request_access/some-resource"


@pytest.mark.ckan_config("ckan.plugins", "scheme_sddi")
@pytest.mark.usefixtures("with_plugins")
def test_request_access_form_requires_login(app):
    app.get(URL, status=401)
