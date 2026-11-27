import json

import ckan.plugins as plugins
import ckan.plugins.toolkit as tk

import ckanext.scheme_sddi.helpers as helpers
import ckanext.scheme_sddi.validators as validators

from ckanext.scheme_sddi.views import blueprint


@tk.chained_action
@tk.side_effect_free
def scheming_dataset_schema_show(original_action, context, data_dict):
    """Return an empty schema for the type "dataset" instead of NotFound.

    ckanext-dcat always looks up the scheming schema "dataset" (see its
    profiles/base.py) and fails with ObjectNotFound when it does not exist.
    SDDI only defines its own dataset types, so without this the DCAT
    endpoints (/catalog.ttl, /dataset/<id>.rdf ...) return 404/500. An empty
    schema makes ckanext-dcat use its default (non-scheming) field mapping;
    the SDDI fields are mapped by the sddi_dcat profile (dcat_profile.py).
    All other schema lookups are unchanged.
    """
    try:
        return original_action(context, data_dict)
    except tk.ObjectNotFound:
        if data_dict.get("type") == "dataset":
            return {
                "dataset_type": "dataset",
                "dataset_fields": [],
                "resource_fields": [],
            }
        raise


class SchemeSddiPlugin(plugins.SingletonPlugin):
    plugins.implements(plugins.IConfigurer)
    plugins.implements(plugins.IValidators)
    plugins.implements(plugins.ITemplateHelpers)
    plugins.implements(plugins.IBlueprint)
    plugins.implements(plugins.IActions)

    # IActions

    def get_actions(self):
        return {
            "scheming_dataset_schema_show": scheming_dataset_schema_show,
        }

    # IConfigurer

    def update_config(self, config_):
        tk.add_template_directory(config_, "templates")
        tk.add_public_directory(config_, "public")
        tk.add_resource("assets", "scheme_sddi")

    # ITemplateHelpers

    def get_helpers(self):
        return {
            "composite_get_as_dict": helpers.composite_get_as_dict,
            "composite_get_value_dict": helpers.composite_get_value_dict,
            "composite_get_label_dict": helpers.composite_get_label_dict,
            "composite_get_choices_dict": helpers.composite_get_choices_dict,
            "composite_get_name_list": helpers.composite_get_name_list,
            "composite_repeating_get_value_dict_list": helpers.composite_repeating_get_value_dict_list,
            "composite_is_mail": helpers.composite_is_mail,
            "composite_is_list": helpers.composite_is_list,
            "composite_join_list": helpers.composite_join_list,
            "composite_get_markup": helpers.composite_get_markup,
            "composite_get_default_value": helpers.composite_get_default_value,
        }

    # IValidators

    def get_validators(self):
        return {
            "required_tags": validators.required_tags,
            "composite_group2json": validators.composite_group2json,
            "composite_repeating_group2json": validators.composite_repeating_group2json,
            "float_validator": validators.float_validator,
        }

    # IBlueprint
    def get_blueprint(self):
        return [blueprint] + _dcat_type_blueprint()


def _dcat_type_blueprint():
    """DCAT endpoints under the SDDI dataset type paths.

    ckanext-dcat only serves /dataset/<id>.<format>. This adds the same for
    every SDDI type, e.g. /geoobject/<id>.rdf, /software/<id>.ttl, using
    ckanext-dcat's own view. Only active when the dcat plugin is enabled.
    """
    if "dcat" not in tk.aslist(tk.config.get("ckan.plugins", [])):
        return []

    from flask import Blueprint
    from ckanext.dcat import utils as dcat_utils
    from ckanext.scheming.helpers import scheming_dataset_schemas

    def read_dataset(_id, _format):
        if _format not in dcat_utils.CONTENT_TYPES:
            return tk.abort(404)
        return dcat_utils.read_dataset_page(_id, _format)

    dcat_blueprint = Blueprint("sddi_dcat", __name__)
    for dataset_type in scheming_dataset_schemas() or {}:
        if dataset_type == "dataset":
            continue  # already served by ckanext-dcat
        dcat_blueprint.add_url_rule(
            "/{}/<_id>.<_format>".format(dataset_type),
            endpoint="read_dataset_{}".format(dataset_type.replace("-", "_")),
            view_func=read_dataset,
        )
    return [dcat_blueprint]
