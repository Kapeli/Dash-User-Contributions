"""Metadata synchronization and pin-bump automation driven by ``pins.json``."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import tempfile
import urllib.error
import urllib.request
from dataclasses import replace
from pathlib import Path
from types import MappingProxyType
from typing import Mapping

from .pins import (
    ACLEPin,
    ArmFeatureRegistryPin,
    GCCPin,
    LLVMPin,
    PINS,
    PINS_PATH,
    SourcePins,
    write_pins,
)
from .sources.feature_flags import validate_feature_flag_citations


PINS_BLOCK_START = "<!-- pins:start -->"
PINS_BLOCK_END = "<!-- pins:end -->"
_PINS_BLOCK_RE = re.compile(
    rf"{re.escape(PINS_BLOCK_START)}.*?{re.escape(PINS_BLOCK_END)}",
    re.DOTALL,
)
_TABLEGEN_TARGETS = (
    ("arm_neon.td", "--gen-arm-neon", "arm_neon.h"),
    ("arm_neon.td", "--gen-arm-vector-type", "arm_vector_types.h"),
    ("arm_bf16.td", "--gen-arm-bf16", "arm_bf16.h"),
    ("arm_sve.td", "--gen-arm-sve-header", "arm_sve.h"),
    ("arm_sme.td", "--gen-arm-sme-header", "arm_sme.h"),
    ("arm_mve.td", "--gen-arm-mve-header", "arm_mve.h"),
)


def render_notice_markdown(pins: SourcePins) -> str:
    """Render ``NOTICE.md`` deterministically from ``pins``."""

    acle = pins.acle
    registry = pins.arm_feature_registry
    llvm = pins.llvm
    gcc = pins.gcc
    return (
        "# Third-Party Notices\n"
        "\n"
        "This notice applies to the generated **Arm C Language Extensions** Dash docset\n"
        "and its generator. The docset is an unofficial adaptation maintained by Joey\n"
        "Teng. It is not produced, sponsored, or endorsed by Arm.\n"
        "\n"
        "## Arm C Language Extensions\n"
        "\n"
        "The docset adapts material from the Arm C Language Extensions repository at\n"
        f"commit `{acle.revision}`:\n"
        "\n"
        f"<https://github.com/ARM-software/acle/tree/{acle.revision}>\n"
        "\n"
        "Copyright notices in the pinned source identify Arm Limited and/or its\n"
        "affiliates, Google LLC (`Copyright 2022 Google LLC.`), and Matt P. Dziubinski\n"
        "(`Copyright 2021 Matt P. Dziubinski <matdzb@gmail.com>`).\n"
        "The consumed Advanced SIMD and MVE classification tables also state:\n"
        "`Classification provided by Chris Walsh @ Arm.`\n"
        "\n"
        "- Specification material from `main/acle.md` is licensed under Creative Commons\n"
        "  Attribution-ShareAlike 4.0 International together with Arm's accompanying\n"
        "  patent-license grant. See `LICENSES/ARM-ACLE-SPECIFICATION.md` and\n"
        "  `LICENSES/CC-BY-SA-4.0.txt`.\n"
        "- Machine-readable intrinsic data from `tools/intrinsic_db/` is licensed under\n"
        "  Apache License 2.0. See `LICENSES/ARM-ACLE-TOOLS.md`.\n"
        "\n"
        "This docset changes the upstream presentation by normalizing heterogeneous\n"
        "sources into one static API layout, joining source-backed fields, expanding\n"
        "concrete callable declarations, generating Dash search metadata and cross-links,\n"
        "and adding explicit provenance, maturity labels, diagnostics, compilation\n"
        "examples, and model-specific performance evidence. Entries identify their\n"
        "upstream source and revision. Unresolved facts are labeled rather than inferred.\n"
        "For the portions of generated pages that constitute adapted CC BY-SA ACLE\n"
        "specification material, CC BY-SA 4.0 is the Adapter's License for the new\n"
        "copyrightable expression introduced by this docset. This statement does not\n"
        "relicense the generator source or material represented under other terms; this\n"
        "contribution makes no separate license declaration for the generator source.\n"
        "The upstream material remains subject to its original license and accompanying\n"
        "patent grant.\n"
        "\n"
        "## Arm A-profile feature registry\n"
        "\n"
        "Minimum-architecture and ISA-dependency facts are cited from *Feature names in\n"
        f"A-profile architecture*, document ID `{registry.document_id}`, version {registry.version}, issue\n"
        f"{registry.issue} ({registry.date_display}):\n"
        "\n"
        f"<{registry.url}>\n"
        "\n"
        "The source document remains subject to its Arm Proprietary Notice. The\n"
        "generator records only the factual minimum-version and dependency relationships\n"
        "needed by feature mappings, together with feature-level source references. Its\n"
        "prose, tables, images, and PDF are not copied into or distributed with the\n"
        "docset, archive, or source cache.\n"
        "\n"
        "## LLVM Project\n"
        "\n"
        "Public declaration data, compiler-feature mappings, and scheduling-model data\n"
        f"are derived from LLVM `{llvm.tag}`, peeled to commit\n"
        f"`{llvm.commit}`:\n"
        "\n"
        f"<https://github.com/llvm/llvm-project/tree/{llvm.commit}>\n"
        "\n"
        "LLVM is licensed under Apache License 2.0 with LLVM Exceptions. See\n"
        "`LICENSES/LLVM.txt`. Any latency, reciprocal-throughput, micro-op, or resource\n"
        "value attributed to LLVM is a compiler scheduling-model estimate, not a\n"
        "physical-hardware measurement.\n"
        "\n"
        "## GCC\n"
        "\n"
        f"GCC {gcc.manual_version} manuals are cited for compiler-option spellings. A fixed GCC source\n"
        f"revision, `{gcc.validation_commit}`, is used only for a transient\n"
        "static sampled cross-check; the generator does not claim to compile those\n"
        "samples with GCC. GCC source, tests, and documentation text are not copied\n"
        "into the generated docset or archive. The cited manual is licensed under\n"
        "GFDL-1.3-invariants-or-later; generated pages retain factual option spellings\n"
        "and source links without redistributing GCC manual prose.\n"
        "\n"
        "## Trademarks\n"
        "\n"
        "Arm, Neon, SVE, SME, Helium, and related names may be registered trademarks or\n"
        "trademarks of Arm Limited (or its subsidiaries) in the United States and/or\n"
        "elsewhere. All rights reserved by their respective owners. The contribution\n"
        "uses those names only to identify the documented interfaces. Arm's upstream\n"
        "notice is preserved in `LICENSES/ARM-TRADEMARK-NOTICE.md`.\n"
    )


def render_licenses_readme_markdown(pins: SourcePins) -> str:
    """Render ``LICENSES/README.md`` deterministically from ``pins``."""

    acle = pins.acle
    registry = pins.arm_feature_registry
    llvm = pins.llvm
    return (
        "# License files\n"
        "\n"
        "These files, together with the adjacent `NOTICE.md`, preserve or identify the\n"
        "license notices for source material represented in the generated docset:\n"
        "\n"
        "- `ARM-ACLE-SPECIFICATION.md` is copied from `main/LICENSE.md` at Arm ACLE\n"
        f"  commit `{acle.revision}`. It applies to adapted ACLE\n"
        "  specification material and contains the CC BY-SA 4.0 notice plus Arm's patent\n"
        "  grant. For the portions of generated pages that adapt this material, CC\n"
        "  BY-SA 4.0 is also the Adapter's License for this docset's new copyrightable\n"
        "  expression, without changing the license that continues to apply to the\n"
        "  upstream material. It does not relicense the generator source or material\n"
        "  represented under other terms; this contribution makes no separate license\n"
        "  declaration for the generator source.\n"
        "- `CC-BY-SA-4.0.txt` is the plain-text Creative Commons\n"
        "  Attribution-ShareAlike 4.0 International legal code referenced by the Arm\n"
        "  specification license.\n"
        "- `ARM-ACLE-TOOLS.md` is copied from `tools/LICENSE.md` at the same commit. The\n"
        "  Apache-2.0 portion applies to the `tools/intrinsic_db/` tables used here. The\n"
        "  upstream file also records a BSD-3-Clause exception elsewhere in `tools/`;\n"
        "  the exceptional file is not an input to this docset.\n"
        "- `ARM-TRADEMARK-NOTICE.md` is copied from `main/TRADEMARK_NOTICE.md` at the\n"
        "  same commit and preserves Arm's trademark notice for the adapted material.\n"
        "- `LLVM.txt` is copied from LLVM's `LICENSE.TXT` at commit\n"
        f"  `{llvm.commit}` (`{llvm.tag}`). It includes\n"
        "  Apache License 2.0 and the LLVM Exceptions.\n"
        "- The Arm A-profile feature registry is not redistributed and no license text\n"
        "  for it is included here. The adjacent `NOTICE.md` identifies the cited\n"
        "  document, its Arm Proprietary Notice, and the limited factual use made by the\n"
        "  generator. That notice grants no additional rights. The cited document states\n"
        f"  `Copyright © {registry.copyright_years} Arm Limited (or its affiliates). All rights reserved.`\n"
        "\n"
        "See the adjacent `NOTICE.md` for attribution, transformation, GCC validation,\n"
        "and trademark details.\n"
    )


def render_readme_pins_block(pins: SourcePins) -> str:
    """Render the auto-synced pinned-sources section embedded in ``README.md``."""

    acle = pins.acle
    registry = pins.arm_feature_registry
    llvm = pins.llvm
    gcc = pins.gcc
    return (
        f"{PINS_BLOCK_START}\n"
        "| Source | Revision | Purpose |\n"
        "| --- | --- | --- |\n"
        f"| [Arm ACLE](https://github.com/ARM-software/acle/tree/{acle.revision}) | `{acle.revision}` ({acle.date}) | Primary semantics, availability, maturity, general ACLE declarations, and the Neon/MVE intrinsic databases |\n"
        f"| [Arm A-profile feature registry]({registry.url}) | `{registry.document_id}`, version {registry.version} ({registry.date}) | Factual minimum-architecture and ISA-dependency relationships only; no document prose, tables, images, or PDF are redistributed |\n"
        f"| [LLVM](https://github.com/llvm/llvm-project/tree/{llvm.commit}) | `{llvm.tag}` at `{llvm.commit}` | Generated public declaration data, compiler-feature mappings, and LLVM scheduling-model estimates |\n"
        f"| [GCC manuals](https://gcc.gnu.org/onlinedocs/gcc-{gcc.manual_version}/gcc/) | `{gcc.manual_version}` | Version-scoped Arm and AArch64 compiler-option examples |\n"
        f"| [GCC validation source](https://github.com/gcc-mirror/gcc/tree/{gcc.validation_commit}) | `{gcc.validation_commit}` | Transient static sampled cross-check only; no GCC content is copied into the docset or archive |\n"
        "\n"
        "ACLE uses continuous publication after its 2026Q1 release. The Dash feed\n"
        f"version is therefore `{acle.feed_version}`: the immutable ACLE commit is the update\n"
        "token, while Dash's leading-slash convention hides it as an internal snapshot\n"
        "identifier instead of presenting it as an upstream release number.\n"
        f"{PINS_BLOCK_END}"
    )


def render_docset_json(current_text: str, pins: SourcePins) -> str:
    """Update ``docset.json`` version from ``pins`` while keeping formatting."""

    payload = json.loads(current_text)
    if not isinstance(payload, dict):
        raise ValueError("docset.json root must be an object")
    payload["version"] = pins.acle.feed_version
    return json.dumps(payload, indent=4, ensure_ascii=False) + "\n"


def render_readme_markdown(current_text: str, pins: SourcePins) -> str:
    """Replace the delimited pinned-sources block in ``README.md``."""

    if _PINS_BLOCK_RE.search(current_text) is None:
        raise ValueError(
            f"README.md is missing {PINS_BLOCK_START} ... {PINS_BLOCK_END} markers"
        )
    block = render_readme_pins_block(pins)
    return _PINS_BLOCK_RE.sub(lambda _match: block, current_text, count=1)


def sync_metadata(
    contribution_dir: Path,
    pins: SourcePins | None = None,
    *,
    check: bool = False,
) -> tuple[Path, ...]:
    """Synchronize or verify contribution metadata files against ``pins.json``.

    Returns the paths that changed (or would change when ``check=True``).
    """

    active_pins = PINS if pins is None else pins
    root = Path(contribution_dir)
    docset_json_path = root / "docset.json"
    notice_path = root / "NOTICE.md"
    licenses_readme_path = root / "LICENSES" / "README.md"
    readme_path = root / "README.md"

    targets: tuple[tuple[Path, str], ...] = (
        (
            docset_json_path,
            render_docset_json(docset_json_path.read_text(encoding="utf-8"), active_pins),
        ),
        (notice_path, render_notice_markdown(active_pins)),
        (licenses_readme_path, render_licenses_readme_markdown(active_pins)),
        (
            readme_path,
            render_readme_markdown(readme_path.read_text(encoding="utf-8"), active_pins),
        ),
    )

    drifted: list[Path] = []
    for path, expected in targets:
        current = path.read_text(encoding="utf-8") if path.exists() else ""
        if current != expected:
            drifted.append(path)
            if not check:
                path.write_text(expected, encoding="utf-8", newline="\n")
    return tuple(drifted)


def _download_bytes(url: str, *, timeout: float = 60.0) -> bytes:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "arm-acle-docset-generator"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read()
    except urllib.error.URLError as error:
        raise RuntimeError(f"failed to download {url}: {error}") from error


def _fetch_github_commit_date(repo: str, revision: str) -> str:
    url = f"https://api.github.com/repos/{repo}/commits/{revision}"
    payload = json.loads(_download_bytes(url).decode("utf-8"))
    date_iso = payload["commit"]["committer"]["date"]
    return str(date_iso).split("T", 1)[0]


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _recompute_generated_header_hashes(
    tablegen_bytes: Mapping[str, bytes],
    *,
    clang_tblgen: Path,
) -> dict[str, str]:
    with tempfile.TemporaryDirectory(prefix=".arm-acle-bump-") as temp_dir:
        root = Path(temp_dir)
        td_dir = root / "td"
        out_dir = root / "out"
        td_dir.mkdir()
        out_dir.mkdir()
        for filename, content in tablegen_bytes.items():
            (td_dir / filename).write_bytes(content)

        hashes: dict[str, str] = {}
        for source_name, backend, output_name in _TABLEGEN_TARGETS:
            output = out_dir / output_name
            completed = subprocess.run(
                [
                    str(clang_tblgen),
                    backend,
                    "-I",
                    str(td_dir),
                    "-o",
                    str(output),
                    str(td_dir / source_name),
                ],
                check=False,
                capture_output=True,
                text=True,
                timeout=180,
            )
            if completed.returncode != 0:
                details = (completed.stderr or completed.stdout).strip()
                raise RuntimeError(
                    f"clang-tblgen failed for {source_name}: {details[-2000:]}"
                )
            hashes[output_name] = _sha256_bytes(output.read_bytes())
        return hashes


def bump_pins(
    contribution_dir: Path,
    *,
    pins: SourcePins | None = None,
    pins_path: Path | None = None,
    acle_revision: str | None = None,
    acle_date: str | None = None,
    llvm_version: str | None = None,
    llvm_commit: str | None = None,
    llvm_tag: str | None = None,
    clang_tblgen: Path | None = None,
    gcc_manual_version: str | None = None,
    gcc_validation_commit: str | None = None,
    arm_registry_id: str | None = None,
    arm_registry_version: str | None = None,
    arm_registry_issue: str | None = None,
    arm_registry_date: str | None = None,
    arm_registry_date_display: str | None = None,
    arm_registry_copyright_years: str | None = None,
    arm_registry_url: str | None = None,
) -> tuple[SourcePins, tuple[Path, ...]]:
    """Fetch updated upstream digests, update ``pins.json``, and sync metadata."""

    current = PINS if pins is None else pins
    new_acle = current.acle
    new_llvm = current.llvm
    new_gcc = current.gcc
    new_registry = current.arm_feature_registry

    if acle_revision is not None:
        resolved_date = acle_date or _fetch_github_commit_date(
            "ARM-software/acle", acle_revision
        )
        acle_files: dict[str, str] = {}
        acle_markdown_bytes: bytes | None = None
        for upstream_path in current.acle.files:
            url = (
                "https://raw.githubusercontent.com/ARM-software/acle/"
                f"{acle_revision}/{upstream_path}"
            )
            data = _download_bytes(url)
            acle_files[upstream_path] = _sha256_bytes(data)
            if upstream_path == "main/acle.md":
                acle_markdown_bytes = data
        if acle_markdown_bytes is not None:
            with tempfile.NamedTemporaryFile(
                suffix=".md", delete=True
            ) as tmp_md:
                tmp_md.write(acle_markdown_bytes)
                tmp_md.flush()
                validate_feature_flag_citations(Path(tmp_md.name))
        new_acle = ACLEPin(
            revision=acle_revision,
            date=resolved_date,
            files=MappingProxyType(acle_files),
        )

    if llvm_version is not None or llvm_commit is not None or llvm_tag is not None:
        if llvm_version is None or llvm_commit is None:
            raise ValueError(
                "bumping LLVM requires both --llvm-version and --llvm-commit"
            )
        if clang_tblgen is None:
            raise ValueError(
                "bumping LLVM requires --clang-tblgen to recompute generated header hashes"
            )
        resolved_tag = llvm_tag or f"llvmorg-{llvm_version}"
        td_bytes: dict[str, bytes] = {}
        td_hashes: dict[str, str] = {}
        for filename in current.llvm.tablegen_files:
            url = (
                "https://raw.githubusercontent.com/llvm/llvm-project/"
                f"{llvm_commit}/clang/include/clang/Basic/{filename}"
            )
            data = _download_bytes(url)
            td_bytes[filename] = data
            td_hashes[filename] = _sha256_bytes(data)
        header_hashes: dict[str, str] = {}
        for filename in current.llvm.resource_headers:
            url = (
                "https://raw.githubusercontent.com/llvm/llvm-project/"
                f"{llvm_commit}/clang/lib/Headers/{filename}"
            )
            header_hashes[filename] = _sha256_bytes(_download_bytes(url))
        generated_hashes = _recompute_generated_header_hashes(
            td_bytes, clang_tblgen=clang_tblgen
        )
        new_llvm = LLVMPin(
            version=llvm_version,
            tag=resolved_tag,
            commit=llvm_commit,
            tablegen_files=MappingProxyType(td_hashes),
            resource_headers=MappingProxyType(header_hashes),
            generated_headers=MappingProxyType(generated_hashes),
        )

    if gcc_manual_version is not None or gcc_validation_commit is not None:
        resolved_manual = gcc_manual_version or current.gcc.manual_version
        resolved_commit = gcc_validation_commit or current.gcc.validation_commit
        validation_files = dict(current.gcc.validation_files)
        if gcc_validation_commit is not None:
            validation_files = {}
            for upstream_path in current.gcc.validation_files:
                url = (
                    "https://raw.githubusercontent.com/gcc-mirror/gcc/"
                    f"{resolved_commit}/{upstream_path}"
                )
                validation_files[upstream_path] = _sha256_bytes(
                    _download_bytes(url)
                )
        new_gcc = GCCPin(
            manual_version=resolved_manual,
            validation_commit=resolved_commit,
            validation_files=MappingProxyType(validation_files),
        )

    registry_updates: dict[str, str] = {}
    if arm_registry_id is not None:
        registry_updates["document_id"] = arm_registry_id
    if arm_registry_version is not None:
        registry_updates["version"] = arm_registry_version
    if arm_registry_issue is not None:
        registry_updates["issue"] = arm_registry_issue
    if arm_registry_date is not None:
        registry_updates["date"] = arm_registry_date
    if arm_registry_date_display is not None:
        registry_updates["date_display"] = arm_registry_date_display
    if arm_registry_copyright_years is not None:
        registry_updates["copyright_years"] = arm_registry_copyright_years
    if arm_registry_url is not None:
        registry_updates["url"] = arm_registry_url
    if registry_updates:
        new_registry = replace(current.arm_feature_registry, **registry_updates)

    updated = SourcePins(
        acle=new_acle,
        llvm=new_llvm,
        gcc=new_gcc,
        arm_feature_registry=new_registry,
    )
    write_pins(updated, path=PINS_PATH if pins_path is None else pins_path)
    synced = sync_metadata(contribution_dir, updated, check=False)
    return updated, synced


__all__ = [
    "PINS_BLOCK_END",
    "PINS_BLOCK_START",
    "bump_pins",
    "render_docset_json",
    "render_licenses_readme_markdown",
    "render_notice_markdown",
    "render_readme_markdown",
    "render_readme_pins_block",
    "sync_metadata",
]
