"""Supervisor-side digest checks, sandbox launch and result validation."""

import hashlib
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryFile
from typing import Annotated, BinaryIO, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

from .profile import FIELD_LIMIT, INPUT_LIMIT, OUTPUT_LIMIT, PARSER_SECONDS

CHUNK = 1024 * 1024
Tag = Annotated[
    str, StringConstraints(min_length=1, max_length=FIELD_LIMIT, pattern=r"^[^\x00-\x1f\x7f]+$")
]
Metadata = Annotated[dict[Tag, Tag], Field(max_length=16)]
Format = Literal["JPEG", "PNG", "PDF", "DOCX", "XLSX", "PPTX", "ZIP", "UNKNOWN"]
Warning = Literal[
    "UNKNOWN_SIGNATURE",
    "UNSUPPORTED_ZIP",
    "ENCRYPTED_PDF",
    "INPUT_LIMIT",
    "PARSER_REJECTED_INPUT",
    "SANDBOX_UNAVAILABLE",
    "PARSER_TIMEOUT",
    "PARSER_EXIT",
    "INVALID_PARSER_OUTPUT",
    "EXTENSION_MISMATCH",
    "DECLARED_MIME_MISMATCH",
]

MIME = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "PDF": "application/pdf",
    "DOCX": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "XLSX": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "PPTX": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "ZIP": "application/zip",
}
EXTENSIONS = {
    "JPEG": {".jpg", ".jpeg", ".jpe"},
    "PNG": {".png"},
    "PDF": {".pdf"},
    "DOCX": {".docx"},
    "XLSX": {".xlsx"},
    "PPTX": {".pptx"},
    "ZIP": {".zip"},
}
MIME_ALIASES = {"image/jpg": "image/jpeg", "application/x-zip-compressed": "application/zip"}


class ParserResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["SUCCEEDED", "UNSUPPORTED", "FAILED"]
    format: Format | None = None
    mime: Tag | None = None
    metadata: Metadata = Field(default_factory=dict)
    exif: Metadata = Field(default_factory=dict)
    tools: Annotated[dict[Tag, Tag], Field(max_length=4)] = Field(default_factory=dict)
    warning: Warning | None = None

    @model_validator(mode="after")
    def check_result(self):
        if self.mime != MIME.get(self.format):
            raise ValueError("MIME does not match parser's selected signature")
        if self.status == "SUCCEEDED":
            if (
                self.format not in {"JPEG", "PNG", "PDF", "DOCX", "XLSX", "PPTX"}
                or self.warning
                or (set(self.tools) != {"Pillow", "pypdf", "defusedxml", "python"})
            ):
                raise ValueError("Incomplete parser result")
        elif not self.warning or self.metadata or self.exif:
            raise ValueError("Invalid terminal parser result")
        return self


def sha256_stream(stream: BinaryIO, *, limit: int = INPUT_LIMIT) -> tuple[bytes, int]:
    size = 0
    digest = hashlib.sha256()
    while buffer := stream.read(CHUNK):
        size += len(buffer)
        if size > limit:
            raise ValueError("Input size limit exceeded")
        digest.update(buffer)
    return digest.digest(), size


def parse_staged(file: BinaryIO, cwd: Path, *, timeout: float = PARSER_SECONDS) -> ParserResult:
    with TemporaryFile(dir=cwd) as stdout:
        try:
            process = subprocess.run(
                [sys.executable, "-I", "-B", "-m", "evinexus.forensics.parser", str(os.getpid())],
                stdin=file,
                stdout=stdout,
                stderr=subprocess.DEVNULL,
                cwd=cwd,
                env={},
                close_fds=True,
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return ParserResult(status="FAILED", warning="PARSER_TIMEOUT")
        except OSError:
            return ParserResult(status="FAILED", warning="SANDBOX_UNAVAILABLE")
        if process.returncode:
            return ParserResult(status="FAILED", warning="PARSER_EXIT")
        stdout.seek(0)
        raw = stdout.read(OUTPUT_LIMIT + 1)
    if len(raw) <= OUTPUT_LIMIT:
        try:
            return ParserResult.model_validate_json(raw)
        except ValidationError:
            pass
    return ParserResult(status="FAILED", warning="INVALID_PARSER_OUTPUT")


def compare_labels(result, filename, declared_mime):
    suffix = Path(filename).suffix.lower()
    normalized = MIME_ALIASES.get(declared_mime, declared_mime)
    observations = []
    if result.format in EXTENSIONS and suffix and suffix not in EXTENSIONS[result.format]:
        observations.append("EXTENSION_MISMATCH")
    if result.mime and normalized not in {None, "application/octet-stream", result.mime}:
        observations.append("DECLARED_MIME_MISMATCH")
    return observations
