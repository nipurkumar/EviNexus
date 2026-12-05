"""Versioned bounds and container signature rules shared by worker and parser."""

import hashlib
import json

PROFILE = "FILE_METADATA_V1"
VERSION = "1"
INPUT_LIMIT = 64 * 1024 * 1024
OUTPUT_LIMIT = 128 * 1024
XML_LIMIT = 256 * 1024
ZIP_MEMBERS = 1024
ZIP_EXPANDED = 128 * 1024 * 1024
ZIP_RATIO = 500
PIXEL_LIMIT = 24_000_000
PARSER_SECONDS = 30
FIELD_LIMIT = 300

PROFILE_CONFIG = {
    "profile": PROFILE,
    "version": VERSION,
    "input_bytes": INPUT_LIMIT,
    "result_bytes": OUTPUT_LIMIT,
    "xml_bytes": XML_LIMIT,
    "zip_members": ZIP_MEMBERS,
    "zip_expanded_bytes": ZIP_EXPANDED,
    "zip_max_ratio": ZIP_RATIO,
    "image_pixels": PIXEL_LIMIT,
    "field_characters": FIELD_LIMIT,
    "parser_seconds": PARSER_SECONDS,
    "supported_formats": ["JPEG", "PNG", "PDF", "DOCX", "XLSX", "PPTX"],
}

CONFIG_SHA256 = hashlib.sha256(
    json.dumps(PROFILE_CONFIG, separators=(",", ":"), sort_keys=True).encode()
).hexdigest()
