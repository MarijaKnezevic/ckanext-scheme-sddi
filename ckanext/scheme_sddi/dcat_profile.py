"""DCAT (ckanext-dcat) profile for the SDDI dataset schemas.

Exports ALL SDDI metadata to RDF, on two levels:

1. Standard DCAT / DCAT-AP 3 terms, wherever one exists. The SDDI values are
   translated into the field names that ckanext-dcat's standard profile
   (euro_dcat_ap_3) understands, so it writes them in the correct DCAT-AP form:

     begin/end_collection_date  -> dct:temporal (dcat:startDate / dcat:endDate)
     groups (main cat., topics) -> dcat:theme
     language (de, en)          -> dct:language  (EU language vocabulary)
     update_period              -> dct:accrualPeriodicity (EU frequency vocab.)
     version / version_note     -> owl:versionInfo / adms:versionNotes
     maintainer (or project
       manager)                 -> dcat:contactPoint (vcard)
     author                     -> dct:creator (foaf:Agent), all authors
     locationName, postalCode,
       country                  -> dct:spatial skos:prefLabel
     conformance, service
       specification, CRS       -> dct:conformsTo (CRS as OGC EPSG URI,
                                   GeoDCAT-AP style)
     horizontal_resolution      -> dcat:spatialResolutionInMeters

2. Every other SDDI field (no DCAT equivalent) under the SDDI namespace, so
   nothing is lost, e.g. sddi:serial_number, sddi:programming_language.
   Repeating composite fields become one blank node per entry; custom fields
   (extras) become sddi:customField nodes. The namespace defaults to
   <ckan.site_url>/ns/sddi# and can be set with
   ckanext.scheme_sddi.rdf_namespace.

The profile must run BEFORE the standard profile, e.g. in ckan.ini:

    ckanext.dcat.rdf.profiles = sddi_dcat euro_dcat_ap_3
    ckanext.dcat.resource.inherit.license = true

Export only (CKAN -> RDF); parsing RDF into SDDI datasets is not mapped.
"""
import json
import re

from rdflib import BNode, Literal, Namespace, URIRef
from rdflib.namespace import RDF, RDFS, XSD

from ckan.plugins import toolkit

from ckanext.dcat.profiles import RDFProfile
from ckanext.dcat.profiles.base import DCAT, DCT, FOAF

EU_LANGUAGE = "http://publications.europa.eu/resource/authority/language/"
EU_FREQUENCY = "http://publications.europa.eu/resource/authority/frequency/"
EPSG_CRS = "http://www.opengis.net/def/crs/EPSG/0/"

LANGUAGES = {"de": "DEU", "en": "ENG"}

FREQUENCIES = {
    "continual": "CONT",
    "daily": "DAILY",
    "weekly": "WEEKLY",
    "fortnightly": "BIWEEKLY",
    "semimonthly": "MONTHLY_2",
    "monthly": "MONTHLY",
    "quarterly": "QUARTERLY",
    "biannually": "ANNUAL_2",
    "annually": "ANNUAL",
    "biennially": "BIENNIAL",
    "asNeeded": "IRREG",
    "irregular": "IRREG",
    "periodic": "OTHER",
    "notPlanned": "NEVER",
    "unknown": "UNKNOWN",
}

# CKAN core / technical fields: exported by ckanext-dcat itself or not metadata
CORE_FIELDS = {
    "id", "name", "title", "notes", "url", "type", "state", "private",
    "owner_org", "organization", "groups", "group", "tags", "tag_string",
    "extras", "resources", "license_id", "license_title", "license_url",
    "spatial", "metadata_created", "metadata_modified", "creator_user_id",
    "num_resources", "num_tags", "isopen", "version",
    "relationships_as_object", "relationships_as_subject",
    # added by this profile / dcat processing
    "temporal_start", "temporal_end", "theme", "frequency", "version_notes",
    "contact_name", "contact_email", "spatial_text", "conforms_to",
    "maintainer_email", "author_email",
}

# SDDI fields mapped 1:1 to a standard term (not repeated under sddi:)
MAPPED_FIELDS = {
    "begin_collection_date", "end_collection_date", "language",
    "update_period", "version_note", "conformance",
}

# Form helpers without metadata value (not exported)
INTERNAL_FIELDS = {"licence_agreement"}

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
EPSG_RE = re.compile(r"EPSG\D*(\d+)", re.IGNORECASE)


def _json_value(value):
    """Return parsed JSON for composite fields stored as JSON text."""
    if isinstance(value, (list, dict)):
        return value
    if isinstance(value, str) and value[:1] in "[{":
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


def _entries(value):
    """List of dicts from a (repeating) composite field value."""
    value = _json_value(value)
    if isinstance(value, dict):
        value = [value]
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _first(entries, *keys):
    for entry in entries:
        for key in keys:
            if entry.get(key):
                return entry[key]
    return None


def _literal(value):
    if isinstance(value, bool):
        return Literal(value)
    text = str(value).strip()
    if DATE_RE.match(text):
        return Literal(text, datatype=XSD.date)
    if text in ("true", "false"):
        return Literal(text == "true")
    return Literal(text)


class SDDIDCATProfile(RDFProfile):

    def graph_from_dataset(self, dataset_dict, dataset_ref):
        site_url = toolkit.config.get("ckan.site_url", "").rstrip("/")
        self.sddi = Namespace(
            toolkit.config.get("ckanext.scheme_sddi.rdf_namespace")
            or "{}/ns/sddi#".format(site_url)
        )
        self.g.bind("sddi", self.sddi)

        self._map_standard_fields(dataset_dict, dataset_ref, site_url)
        self._add_sddi_fields(dataset_dict, dataset_ref)

    def parse_dataset(self, dataset_dict, dataset_ref):
        # Export only; harvesting (RDF -> CKAN) is left to the standard profile.
        return dataset_dict

    # -- Level 1: standard DCAT / DCAT-AP terms ------------------------------

    def _set(self, dataset_dict, key, value):
        """Set a dcat field name unless the dataset already provides it."""
        if value and not self._get_dataset_value(dataset_dict, key):
            dataset_dict[key] = value

    def _map_standard_fields(self, dataset_dict, dataset_ref, site_url):
        g = self.g
        d = dataset_dict

        # Collection period -> dct:temporal
        self._set(d, "temporal_start", d.get("begin_collection_date"))
        self._set(d, "temporal_end", d.get("end_collection_date"))

        # Main category and topic groups -> dcat:theme
        self._set(d, "theme", [
            "{}/group/{}".format(site_url, group["name"])
            for group in d.get("groups", []) if group.get("name")
        ])

        # Language -> dct:language (EU vocabulary)
        if d.get("language") in LANGUAGES:
            d["language"] = [EU_LANGUAGE + LANGUAGES[d["language"]]]

        # Update period -> dct:accrualPeriodicity (EU vocabulary)
        if d.get("update_period") in FREQUENCIES:
            self._set(d, "frequency",
                      EU_FREQUENCY + FREQUENCIES[d["update_period"]])

        # Version note -> adms:versionNotes (version itself is picked up as is)
        self._set(d, "version_notes", d.get("version_note"))

        # Contact point: first maintainer, otherwise the project manager.
        # SDDI stores maintainer/author as JSON text, which ckanext-dcat would
        # otherwise use as a contact name, so plain values are set here.
        maintainers = _entries(d.get("maintainer"))
        authors = _entries(d.get("author"))
        # Keep the full composite values for the sddi: export (level 2)
        d["_sddi_original"] = {
            "maintainer": d.get("maintainer"),
            "author": d.get("author"),
        }
        contact_name = _first(maintainers, "maintainer_name") or d.get(
            "project_manager")
        contact_email = _first(maintainers, "maintainer_email") or d.get(
            "project_manager_mail")
        self._set(d, "contact_name", contact_name)
        self._set(d, "contact_email", contact_email)
        d["maintainer"] = _first(maintainers, "maintainer_name") or ""
        d["maintainer_email"] = _first(maintainers, "maintainer_email") or ""
        d["author"] = _first(authors, "author_name") or ""
        d["author_email"] = _first(authors, "author_email") or ""

        # All authors -> dct:creator
        for author in authors:
            if not (author.get("author_name") or author.get("author_email")):
                continue
            agent = BNode()
            g.add((agent, RDF.type, FOAF.Agent))
            if author.get("author_name"):
                g.add((agent, FOAF.name, Literal(author["author_name"])))
            if author.get("author_email"):
                g.add((agent, FOAF.mbox,
                       URIRef("mailto:" + author["author_email"])))
            g.add((dataset_ref, DCT.creator, agent))

        # Location name, postal code, country -> dct:spatial label
        location = ", ".join(
            str(d[key]) for key in ("locationName", "postalCode", "country")
            if d.get(key)
        )
        self._set(d, "spatial_text", location)

        # Standards -> dct:conformsTo
        conforms_to = []
        if d.get("conformance"):
            conforms_to.append(str(d["conformance"]))
        if d.get("service_specification"):
            spec = str(d["service_specification"]).replace("_", " ")
            if d.get("service_specification_version"):
                spec += " " + str(d["service_specification_version"])
            conforms_to.append(spec)
        for crs_field in ("default_horizontal_crs", "default_vertical_crs"):
            match = EPSG_RE.search(str(d.get(crs_field) or ""))
            if match:
                conforms_to.append(EPSG_CRS + match.group(1))
        self._set(d, "conforms_to", conforms_to)

        # Horizontal resolution (metres) -> dcat:spatialResolutionInMeters
        resolution = str(d.get("horizontal_resolution") or "").strip()
        resolution = re.sub(r"\s*m(eters?|etres?)?$", "", resolution)
        try:
            g.add((dataset_ref, DCAT.spatialResolutionInMeters,
                   Literal(float(resolution.replace(",", ".")),
                           datatype=XSD.decimal)))
        except ValueError:
            pass

    # -- Level 2: everything else under the SDDI namespace -------------------

    def _add_sddi_fields(self, dataset_dict, dataset_ref):
        g = self.g
        skip = CORE_FIELDS | MAPPED_FIELDS | INTERNAL_FIELDS
        original = dataset_dict.get("_sddi_original", {})

        for key, value in dataset_dict.items():
            if key in skip or key.startswith("_") or key.startswith("has_"):
                continue
            value = original.get(key, value)
            if value in (None, "", [], {}):
                continue
            self._add_value(dataset_ref, self.sddi[key], _json_value(value))

        # Custom fields (free key/value extras) -> sddi:customField
        for extra in dataset_dict.get("extras", []):
            key, value = extra.get("key"), extra.get("value")
            if not key or value in (None, ""):
                continue
            node = BNode()
            g.add((node, RDFS.label, Literal(key)))
            g.add((node, RDF.value, _literal(value)))
            g.add((dataset_ref, self.sddi.customField, node))

    def _add_value(self, subject, predicate, value):
        g = self.g
        if isinstance(value, dict):
            value = [value]
        if isinstance(value, list):
            for item in value:
                if isinstance(item, dict):
                    items = {k: v for k, v in item.items()
                             if v not in (None, "", [], {})}
                    if not items:
                        continue
                    node = BNode()
                    for sub_key, sub_value in items.items():
                        g.add((node, self.sddi[sub_key], _literal(sub_value)))
                    g.add((subject, predicate, node))
                elif item not in (None, ""):
                    g.add((subject, predicate, _literal(item)))
            return
        g.add((subject, predicate, _literal(value)))
