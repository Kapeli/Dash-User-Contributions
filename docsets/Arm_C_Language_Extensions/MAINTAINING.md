# Maintainer SOP: Updating the Arm ACLE Docset

All upstream revisions, file SHA-256 digests, and generated-header digests live
in `generator/src/arm_acle_docset/pins.json`. Run all commands below from
`docsets/Arm_C_Language_Extensions/`.

## Prerequisites

- CPython `>= 3.14` and `uv` (`uv sync --locked --project generator --extra test`)
- `clang-tblgen`, `llvm-mca`, and `llvm-mc` matching `llvm.version` in `pins.json`
  (on macOS with Homebrew LLVM: `/opt/homebrew/opt/llvm/bin/...`)

## Routine ACLE Bump

1. **Bump pins, licenses, and metadata:**

   ```bash
   uv run --frozen --project generator python generate_docset.py bump \
     --acle-revision <40-char-sha>
   ```

   This validates arguments, downloads updated ACLE files and SHA-256 digests,
   verifies all 74 ACLE feature anchors and declared macros against the new
   `main/acle.md`, refreshes `LICENSES/ARM-ACLE-*`, updates `pins.json`, and
   synchronizes `docset.json`, `NOTICE.md`, `LICENSES/README.md`, and the
   pinned-sources block in `README.md`.

2. **Fetch into the verified cache:**

   ```bash
   uv run --frozen --project generator python generate_docset.py fetch
   ```

3. **Rebuild the release docset and `.tgz`:**

   ```bash
   uv run --frozen --project generator python generate_docset.py build \
     --clang-tblgen /opt/homebrew/opt/llvm/bin/clang-tblgen \
     --llvm-mca /opt/homebrew/opt/llvm/bin/llvm-mca \
     --llvm-mc /opt/homebrew/opt/llvm/bin/llvm-mc \
     --output-dir .
   ```

4. **Verify archive, metadata sync, and citations:**

   ```bash
   uv run --frozen --project generator python generate_docset.py verify \
     --output-dir . \
     --source-dir ~/.arm-acle-docset-cache
   ```

5. **Clean up and open the PR:**
   - Remove `Arm_C_Language_Extensions.tgz.txt` (replaced by the new
     `Arm_C_Language_Extensions.tgz`) and remove the untracked
     `Arm_C_Language_Extensions.docset/` directory.
   - Review `git diff` (especially any changes under `LICENSES/`).

## Bumping Optional Independent Sources

Source pins are decoupled—only bump LLVM, GCC, or the Arm feature registry when
needed:

- **LLVM** (requires matching `clang-tblgen` installed locally to recompute
  generated-header SHA-256s):

  ```bash
  uv run --frozen --project generator python generate_docset.py bump \
    --llvm-version <ver> \
    --llvm-commit <40-char-sha> \
    --clang-tblgen /opt/homebrew/opt/llvm/bin/clang-tblgen
  ```

- **GCC** (manual version and/or static validation commit):

  ```bash
  uv run --frozen --project generator python generate_docset.py bump \
    --gcc-manual-version <ver> \
    --gcc-validation-commit <40-char-sha>
  ```

- **Arm A-profile feature registry** (only bump when ISA minimum-architecture
  or dependency facts change; citations use searchable `FEAT_*` names rather
  than PDF page numbers):

  ```bash
  uv run --frozen --project generator python generate_docset.py bump \
    --arm-registry-id <doc-id> \
    --arm-registry-issue <YYYY_MM> \
    --arm-registry-date <YYYY-MM-DD> \
    --arm-registry-date-display "<DD Month YYYY>" \
    --arm-registry-copyright-years "<YYYY–YYYY>" \
    --arm-registry-url "<https://...>"
  ```

- **Check or re-sync metadata without bumping:**

  ```bash
  uv run --frozen --project generator python generate_docset.py sync --check
  ```

## When Manual Edits Are Needed

Manual intervention is only expected when:

- **An ACLE heading or macro is renamed:** `bump`, `build`, and `verify` fail
  closed naming the broken feature key/anchor/macro; update the affected entry
  in `generator/src/arm_acle_docset/sources/feature_flags.py`.
- **A new ISA feature macro or target guard is added upstream:** add its
  mapping in `sources/feature_flags.py` (no line numbers or PDF page numbers
  required).
- **Upstream license text changes:** review the `LICENSES/*` diff written by
  `bump` and update `NOTICE.md` / `LICENSES/README.md` templates in
  `maintenance.py` if attribution terms changed.
