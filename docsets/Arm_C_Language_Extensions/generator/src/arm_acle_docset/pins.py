"""Single source of truth for all pinned upstream versions and digests."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping


PINS_SCHEMA_VERSION = 1
PINS_PATH = Path(__file__).with_name("pins.json")


def _require_non_empty(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError(f"{label} must be a non-empty trimmed string")
    return value


def _require_sha1(value: Any, label: str) -> str:
    text = _require_non_empty(value, label)
    if len(text) != 40 or any(ch not in "0123456789abcdef" for ch in text):
        raise ValueError(f"{label} must be a lowercase hexadecimal SHA-1")
    return text


def _require_sha256_map(value: Any, label: str) -> Mapping[str, str]:
    if not isinstance(value, Mapping) or not value:
        raise ValueError(f"{label} must be a non-empty mapping")
    result: dict[str, str] = {}
    for key, digest in value.items():
        path = _require_non_empty(key, f"{label} key")
        sha = _require_non_empty(digest, f"{label}[{path}]")
        if len(sha) != 64 or any(ch not in "0123456789abcdef" for ch in sha):
            raise ValueError(
                f"{label}[{path}] must be a lowercase hexadecimal SHA-256"
            )
        result[path] = sha
    return MappingProxyType(result)


@dataclass(frozen=True, slots=True)
class ACLEPin:
    revision: str
    date: str
    files: Mapping[str, str]

    @property
    def docset_version(self) -> str:
        return self.revision[:12]

    @property
    def feed_version(self) -> str:
        return f"/{self.docset_version}"


@dataclass(frozen=True, slots=True)
class LLVMPin:
    version: str
    tag: str
    commit: str
    tablegen_files: Mapping[str, str]
    resource_headers: Mapping[str, str]
    generated_headers: Mapping[str, str]


@dataclass(frozen=True, slots=True)
class GCCPin:
    manual_version: str
    validation_commit: str
    validation_files: Mapping[str, str]

    @property
    def manual_minor(self) -> str:
        parts = self.manual_version.split(".")
        return ".".join(parts[:2]) if len(parts) >= 2 else self.manual_version


@dataclass(frozen=True, slots=True)
class ArmFeatureRegistryPin:
    document_id: str
    title: str
    version: str
    issue: str
    date: str
    date_display: str
    copyright_years: str
    license_id: str
    url: str

    @property
    def version_label(self) -> str:
        return f"{self.version} ({self.issue})"


@dataclass(frozen=True, slots=True)
class SourcePins:
    acle: ACLEPin
    llvm: LLVMPin
    gcc: GCCPin
    arm_feature_registry: ArmFeatureRegistryPin

    def to_json_dict(self) -> dict[str, Any]:
        return {
            "schema_version": PINS_SCHEMA_VERSION,
            "acle": {
                "revision": self.acle.revision,
                "date": self.acle.date,
                "files": dict(self.acle.files),
            },
            "llvm": {
                "version": self.llvm.version,
                "tag": self.llvm.tag,
                "commit": self.llvm.commit,
                "tablegen_files": dict(self.llvm.tablegen_files),
                "resource_headers": dict(self.llvm.resource_headers),
                "generated_headers": dict(self.llvm.generated_headers),
            },
            "gcc": {
                "manual_version": self.gcc.manual_version,
                "validation_commit": self.gcc.validation_commit,
                "validation_files": dict(self.gcc.validation_files),
            },
            "arm_feature_registry": {
                "document_id": self.arm_feature_registry.document_id,
                "title": self.arm_feature_registry.title,
                "version": self.arm_feature_registry.version,
                "issue": self.arm_feature_registry.issue,
                "date": self.arm_feature_registry.date,
                "date_display": self.arm_feature_registry.date_display,
                "copyright_years": self.arm_feature_registry.copyright_years,
                "license_id": self.arm_feature_registry.license_id,
                "url": self.arm_feature_registry.url,
            },
        }


def parse_pins(payload: Mapping[str, Any]) -> SourcePins:
    if payload.get("schema_version") != PINS_SCHEMA_VERSION:
        raise ValueError(
            f"unsupported pins schema_version {payload.get('schema_version')!r}; "
            f"expected {PINS_SCHEMA_VERSION}"
        )

    acle_raw = payload.get("acle")
    llvm_raw = payload.get("llvm")
    gcc_raw = payload.get("gcc")
    registry_raw = payload.get("arm_feature_registry")
    if not all(
        isinstance(section, Mapping)
        for section in (acle_raw, llvm_raw, gcc_raw, registry_raw)
    ):
        raise ValueError("pins.json must define acle, llvm, gcc, and arm_feature_registry")

    acle = ACLEPin(
        revision=_require_sha1(acle_raw["revision"], "acle.revision"),
        date=_require_non_empty(acle_raw["date"], "acle.date"),
        files=_require_sha256_map(acle_raw["files"], "acle.files"),
    )
    llvm = LLVMPin(
        version=_require_non_empty(llvm_raw["version"], "llvm.version"),
        tag=_require_non_empty(llvm_raw["tag"], "llvm.tag"),
        commit=_require_sha1(llvm_raw["commit"], "llvm.commit"),
        tablegen_files=_require_sha256_map(
            llvm_raw["tablegen_files"], "llvm.tablegen_files"
        ),
        resource_headers=_require_sha256_map(
            llvm_raw["resource_headers"], "llvm.resource_headers"
        ),
        generated_headers=_require_sha256_map(
            llvm_raw["generated_headers"], "llvm.generated_headers"
        ),
    )
    gcc = GCCPin(
        manual_version=_require_non_empty(
            gcc_raw["manual_version"], "gcc.manual_version"
        ),
        validation_commit=_require_sha1(
            gcc_raw["validation_commit"], "gcc.validation_commit"
        ),
        validation_files=_require_sha256_map(
            gcc_raw["validation_files"], "gcc.validation_files"
        ),
    )
    registry_url = _require_non_empty(
        registry_raw["url"], "arm_feature_registry.url"
    )
    if not registry_url.startswith("https://"):
        raise ValueError("arm_feature_registry.url must use HTTPS")
    registry = ArmFeatureRegistryPin(
        document_id=_require_non_empty(
            registry_raw["document_id"], "arm_feature_registry.document_id"
        ),
        title=_require_non_empty(
            registry_raw["title"], "arm_feature_registry.title"
        ),
        version=_require_non_empty(
            registry_raw["version"], "arm_feature_registry.version"
        ),
        issue=_require_non_empty(
            registry_raw["issue"], "arm_feature_registry.issue"
        ),
        date=_require_non_empty(
            registry_raw["date"], "arm_feature_registry.date"
        ),
        date_display=_require_non_empty(
            registry_raw["date_display"], "arm_feature_registry.date_display"
        ),
        copyright_years=_require_non_empty(
            registry_raw["copyright_years"], "arm_feature_registry.copyright_years"
        ),
        license_id=_require_non_empty(
            registry_raw["license_id"], "arm_feature_registry.license_id"
        ),
        url=registry_url,
    )
    return SourcePins(
        acle=acle,
        llvm=llvm,
        gcc=gcc,
        arm_feature_registry=registry,
    )


def load_pins(path: Path | None = None) -> SourcePins:
    target = PINS_PATH if path is None else Path(path)
    payload = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(payload, Mapping):
        raise ValueError(f"{target} root must be a JSON object")
    return parse_pins(payload)


def write_pins(pins: SourcePins, path: Path | None = None) -> SourcePins:
    validated = parse_pins(pins.to_json_dict())
    target = PINS_PATH if path is None else Path(path)
    rendered = json.dumps(validated.to_json_dict(), indent=2, ensure_ascii=True) + "\n"
    target.write_text(rendered, encoding="utf-8", newline="\n")
    return validated


PINS = load_pins()

ACLE_REVISION = PINS.acle.revision
DOCSET_VERSION = PINS.acle.docset_version
LLVM_VERSION = PINS.llvm.version
LLVM_TAG = PINS.llvm.tag
LLVM_COMMIT = PINS.llvm.commit
GCC_MANUAL_VERSION = PINS.gcc.manual_version
GCC_MANUAL_MINOR = PINS.gcc.manual_minor
GCC_COMMIT = PINS.gcc.validation_commit
ARM_FEATURE_REGISTRY_DOCUMENT_ID = PINS.arm_feature_registry.document_id
ARM_FEATURE_REGISTRY_TITLE = PINS.arm_feature_registry.title
ARM_FEATURE_REGISTRY_VERSION = PINS.arm_feature_registry.version_label
ARM_FEATURE_REGISTRY_LICENSE = PINS.arm_feature_registry.license_id
ARM_FEATURE_REGISTRY_URL = PINS.arm_feature_registry.url
PINNED_HEADER_SHA256 = PINS.llvm.generated_headers


__all__ = [
    "ACLEPin",
    "ACLE_REVISION",
    "ARM_FEATURE_REGISTRY_DOCUMENT_ID",
    "ARM_FEATURE_REGISTRY_LICENSE",
    "ARM_FEATURE_REGISTRY_TITLE",
    "ARM_FEATURE_REGISTRY_URL",
    "ARM_FEATURE_REGISTRY_VERSION",
    "ArmFeatureRegistryPin",
    "DOCSET_VERSION",
    "GCCPin",
    "GCC_COMMIT",
    "GCC_MANUAL_MINOR",
    "GCC_MANUAL_VERSION",
    "LLVMPin",
    "LLVM_COMMIT",
    "LLVM_TAG",
    "LLVM_VERSION",
    "PINNED_HEADER_SHA256",
    "PINS",
    "PINS_PATH",
    "PINS_SCHEMA_VERSION",
    "SourcePins",
    "load_pins",
    "parse_pins",
    "write_pins",
]
