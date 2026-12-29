# HTTPX2

Contributed by [tgrecojs](https://github.com/tgrecojs).

The [HTTPX2 documentation](https://pydantic.dev/docs/httpx2/get-started/) includes the HTTP client, async and WebSocket guides, and HTTPCore 2. Try `AsyncClient.get`, `Response.raise_for_status`, or `ConnectTimeout` in Dash.

## Rebuild

1. Install [uv](https://docs.astral.sh/uv/). Run the following from the repository root with an internet connection. The [shared generator](../Pydantic_Validation/generate.py) declares its Python 3.11+ dependencies inline and uses [dash.css](../Pydantic_Validation/dash.css).
2. For a new stable release, check that the published docs are current and update `version` in this directory's `docset.json` to match PyPI.
3. Run `uv run docsets/Pydantic_Validation/generate.py HTTPX2`.
4. Extract `docsets/HTTPX2/HTTPX2.tgz` and open the enclosed bundle in Dash.

The generator downloads the published pages listed under `httpx2/` in the [sitemap](https://pydantic.dev/docs/sitemap.xml). It indexes API headings and member lists, then verifies local links, images and search destinations before writing the archive and icons.

The Emscripten demo shows its Python source offline. Use **View online** to run it. The bundle includes the upstream license, the Pydantic docs favicon and [H2g2bob's proxy diagram](https://commons.wikimedia.org/wiki/File:Open_proxy_h2g2bob.svg) (CC0).
