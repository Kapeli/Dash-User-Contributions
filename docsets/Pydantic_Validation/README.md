# Pydantic Validation

Contributed by [tgrecojs](https://github.com/tgrecojs) for [request #4382](https://github.com/Kapeli/Dash-User-Contributions/issues/4382).

Search for `BaseModel.model_validate`, `field_validator`, or an error code like `int_parsing`. The docset covers the [Pydantic Validation documentation](https://pydantic.dev/docs/validation/latest/get-started/), including pydantic-core, Settings and Extra Types.

## Rebuild

1. Install [uv](https://docs.astral.sh/uv/). Run the following from the repository root with an internet connection. The script declares its Python 3.11+ dependencies inline.
2. For a new stable release, update `version` in this directory's `docset.json` once the published docs match PyPI.
3. Run `uv run docsets/Pydantic_Validation/generate.py Pydantic_Validation`.
4. Extract `docsets/Pydantic_Validation/Pydantic_Validation.tgz` and open the enclosed bundle in Dash.

The generator reads the [sitemap](https://pydantic.dev/docs/sitemap.xml), downloads the English HTML under `validation/latest/`, and builds the SQLite index and Dash table of contents. It checks local links, images and index destinations before writing the archive and icons. The stylesheet and generator are shared with HTTPX2. Omit the project argument to rebuild both.

Code annotations and tab variants are expanded offline. External references and the contributor video open online. The bundle includes upstream license notices and uses the Pydantic docs favicon.
