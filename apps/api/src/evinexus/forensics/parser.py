"""Bounded metadata-only parsing of a seekable, already verified input."""

import codecs
import io
import json
import stat
import sys
import unicodedata
import warnings
from importlib.metadata import version
from pathlib import PurePosixPath
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from defusedxml import ElementTree
from PIL import Image, JpegImagePlugin, PngImagePlugin, TiffImagePlugin  # noqa: F401 (preload allowed plugins)
from pypdf import PdfReader, apply_configuration
from pypdf import filters as pdf_filters  # noqa: F401 (preload decoder configuration)
from pypdf.generic import TextStringObject

from .profile import (
    FIELD_LIMIT,
    INPUT_LIMIT,
    PIXEL_LIMIT,
    XML_LIMIT,
    ZIP_EXPANDED,
    ZIP_MEMBERS,
    ZIP_RATIO,
)
from .sandbox import SandboxUnavailable, install

codecs.lookup("cp437")
PngImagePlugin.MAX_TEXT_CHUNK = XML_LIMIT
PngImagePlugin.MAX_TEXT_MEMORY = 4 * XML_LIMIT

TOOLS = {package: version(package) for package in ("Pillow", "pypdf", "defusedxml")}
TOOLS["python"] = ".".join(map(str, sys.version_info[:3]))
EXIF_TAGS = {
    271: "Camera make",
    272: "Camera model",
    274: "Orientation",
    306: "Image date/time",
    36867: "Original capture date/time",
}
OOXML = {
    "/word/document.xml": (
        "DOCX",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml",
    ),
    "/xl/workbook.xml": (
        "XLSX",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml",
    ),
    "/ppt/presentation.xml": (
        "PPTX",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml",
    ),
}
PDF_KEYS = {
    "/Title": "Title",
    "/Author": "Author",
    "/Subject": "Subject",
    "/Creator": "Creator",
    "/Producer": "Producer",
    "/CreationDate": "Declared creation date",
    "/ModDate": "Declared modification date",
}
CORE_KEYS = {
    "{http://purl.org/dc/elements/1.1/}title": "Title",
    "{http://purl.org/dc/elements/1.1/}creator": "Author",
    "{http://purl.org/dc/elements/1.1/}subject": "Subject",
    "{http://purl.org/dc/terms/}created": "Declared creation date",
    "{http://purl.org/dc/terms/}modified": "Declared modification date",
    "{http://schemas.openxmlformats.org/package/2006/metadata/core-properties}revision": "Revision",
}
CONTENT_TYPES = "{http://schemas.openxmlformats.org/package/2006/content-types}"
CORE_TYPE = (
    "{http://schemas.openxmlformats.org/package/2006/metadata/core-properties}coreProperties"
)


class UnsafeFormat(ValueError):
    """Input violates this parser profile's structural bounds."""


def clean(value):
    if type(value) not in {int, str} and not isinstance(value, TextStringObject):
        return None
    value = "".join(
        c for c in str(value)[: FIELD_LIMIT * 4] if not unicodedata.category(c).startswith("C")
    )
    return value.strip()[:FIELD_LIMIT] or None


def fields(values):
    return {key: safe for key, value in values.items() if (safe := clean(value)) is not None}


def image_metadata(file, detected):
    Image.MAX_IMAGE_PIXELS = PIXEL_LIMIT
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        with Image.open(file, formats=[detected]) as image:
            if image.width * image.height > PIXEL_LIMIT:
                raise UnsafeFormat("Image pixel budget exceeded")
            exif = image.getexif()
            values = {label: exif.get(tag) for tag, label in EXIF_TAGS.items()}
            if 34665 in exif:
                values["Original capture date/time"] = exif.get_ifd(34665).get(36867)
            summary = fields(
                {"Width": image.width, "Height": image.height, "Pixel mode": image.mode}
            )
            return summary, fields(values)


def pdf_metadata(file):
    with apply_configuration(
        maximum_declared_stream_length=4 * 1024 * 1024,
        zlib_maximum_output_length=4 * 1024 * 1024,
        stream_decoding_work_maximum_length=12 * 1024 * 1024,
        dictionary_maximum_element_count=4096,
        array_maximum_element_count=4096,
    ):
        reader = PdfReader(
            file,
            strict=True,
            root_object_recovery_limit=128,
            xref_stream_maximum_entries=50000,
            xref_rebuild_maximum_entries=50000,
        )
        if reader.is_encrypted:
            return None
        doc = reader.metadata
        return fields({label: doc.get(key) for key, label in PDF_KEYS.items()}) if doc else {}


def safe_member(info):
    name = info.filename
    path_parts = name.rstrip("/").split("/")
    unix_mode = info.external_attr >> 16
    return (
        name == info.orig_filename
        and 0 < len(name) <= 256
        and not any(ord(c) < 32 for c in name)
        and not name.startswith("/")
        and ":" not in name
        and "\\" not in name
        and all(part not in {"", ".", ".."} for part in path_parts)
        and not stat.S_ISLNK(unix_mode)
        and not info.flag_bits & 1
        and info.compress_type in {ZIP_STORED, ZIP_DEFLATED}
        and info.file_size <= ZIP_RATIO * max(info.compress_size, 1)
    )


def limited_xml(archive, names, name):
    info = names[name]
    if info.file_size > XML_LIMIT:
        raise UnsafeFormat("XML exceeds metadata budget")
    with archive.open(info) as member:
        data = member.read(XML_LIMIT + 1)
    if len(data) > XML_LIMIT:
        raise UnsafeFormat("XML exceeds metadata budget")
    return ElementTree.fromstring(data, forbid_dtd=True, forbid_entities=True, forbid_external=True)


def office_metadata(file):
    with ZipFile(file) as archive:
        members = archive.infolist()
        if (
            len(members) > ZIP_MEMBERS
            or sum(info.file_size for info in members) > ZIP_EXPANDED
            or any(not safe_member(info) for info in members)
        ):
            raise UnsafeFormat("ZIP exceeds structural safety policy")
        names = {info.filename: info for info in members}
        if len(names) != len(members):
            raise UnsafeFormat("ZIP has duplicate member names")
        if "[Content_Types].xml" not in names:
            return None
        types = limited_xml(archive, names, "[Content_Types].xml")
        if types.tag != CONTENT_TYPES + "Types":
            raise UnsafeFormat("Invalid OOXML type inventory")
        if any("macro" in node.get("ContentType", "").lower() for node in types) or any(
            PurePosixPath(name).name.lower() in {"vbaproject.bin", "vbadata.xml"} for name in names
        ):
            return None
        candidates = [
            OOXML[part]
            for node in types
            if node.tag == CONTENT_TYPES + "Override"
            and (part := node.get("PartName")) in OOXML
            and part[1:] in names
            and node.get("ContentType") == OOXML[part][2]
        ]
        if len(candidates) != 1:
            return None
        kind, mime, _ = candidates[0]
        if "docProps/core.xml" not in names:
            return kind, mime, {}
        root = limited_xml(archive, names, "docProps/core.xml")
        if root.tag != CORE_TYPE:
            raise UnsafeFormat("Invalid OOXML core properties")
        return (
            kind,
            mime,
            fields({CORE_KEYS[node.tag]: node.text for node in root if node.tag in CORE_KEYS}),
        )


def inspect(file):
    if file.seek(0, io.SEEK_END) > INPUT_LIMIT:
        return {"status": "FAILED", "warning": "INPUT_LIMIT"}
    file.seek(0)
    magic = file.read(16)
    file.seek(0)
    if magic.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")):
        kind, mime = ("JPEG", "image/jpeg") if magic[0] == 255 else ("PNG", "image/png")
        meta, exif = image_metadata(file, kind)
    elif magic.startswith(b"%PDF-"):
        kind, mime, exif = "PDF", "application/pdf", {}
        meta = pdf_metadata(file)
        if meta is None:
            return {
                "status": "UNSUPPORTED",
                "format": kind,
                "mime": mime,
                "warning": "ENCRYPTED_PDF",
            }
    elif magic.startswith((b"PK\x03\x04", b"PK\x05\x06")):
        detected = office_metadata(file)
        if detected is None:
            return {
                "status": "UNSUPPORTED",
                "format": "ZIP",
                "mime": "application/zip",
                "warning": "UNSUPPORTED_ZIP",
            }
        kind, mime, meta = detected
        exif = {}
    else:
        return {"status": "UNSUPPORTED", "format": "UNKNOWN", "warning": "UNKNOWN_SIGNATURE"}
    return {"status": "SUCCEEDED", "format": kind, "mime": mime, "metadata": meta, "exif": exif}


def main():
    # These trusted imports and stdio objects are initialized before the first input read.
    file = sys.stdin.buffer
    output = sys.stdout.buffer
    try:
        install(int(sys.argv[1]) if len(sys.argv) == 2 else None)
    except (SandboxUnavailable, OSError, ValueError):
        output.write(b'{"status":"FAILED","warning":"SANDBOX_UNAVAILABLE"}\n')
        return
    try:
        result = inspect(file)
    except Exception:  # noqa: BLE001
        # Untrusted metadata and parser exceptions never appear in logs or failed artifacts.
        result = {"status": "FAILED", "warning": "PARSER_REJECTED_INPUT"}
    output.write(json.dumps({**result, "tools": TOOLS}, ensure_ascii=True).encode("ascii"))


if __name__ == "__main__":
    main()
