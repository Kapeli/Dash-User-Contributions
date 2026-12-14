Mint API
=======================

Offline reference for the [Mint API](https://docs.mint.gg/developers/api-overview). It is the REST API at `https://api.mint.gg` for generating AI-made 3D assets and retrieving their files. It covers static GLB 3D models from text or reference images (Mint Modeler), Worlds, Asset Packs, Materials, Images, Audio, Videos and Animations. It also covers long-running operations, Credit estimates, usage and file downloads. The docset indexes every HTTP operation, operation ID and named component, and it bundles the OpenAPI document it was built from.

[Mint](https://mint.gg) · [API documentation](https://docs.mint.gg/developers/api-overview) · [OpenAPI source](https://api.mint.gg/openapi.json)

### Who we are
Mint operates mint.gg and the Mint API and maintains this docset (GitHub organization [mintdotgg](https://github.com/mintdotgg)). This is a first-party docset contributed by the API's operator.

### How to generate the docset
Prerequisites:
* Python 3.9 or later. The script uses only the standard library. It needs no third-party packages, no Mint account and no API key.
* `generate.py` in this directory, which is the docset generation script.

Source documentation:
* The script downloads Mint's published OpenAPI 3.1 document from https://api.mint.gg/openapi.json and renders static HTML from it. It does not scrape any web pages. To build without network access, save that file first and pass it with `--spec`.

Run from this directory:
```bash
python3 generate.py                      # downloads the published specification
python3 generate.py --spec openapi.json  # uses a saved copy
tar --exclude='.DS_Store' -cvzf Mint_API.tgz Mint_API.docset
```
The script builds `Mint_API.docset` and updates the version in `docset.json`. The `tar` command packages the docset as `Mint_API.tgz`.

Notes:
* The displayed version follows `info.version` in the OpenAPI document (0.2.0-alpha at the time of writing). The part after `/` is a hash of the specification, so Dash offers an update whenever the reference changes between numbered releases.
* Mint's APIs are in beta, so endpoints and fields may change. The online documentation and the published OpenAPI document are the authoritative versions.
* Only the production base URL, `https://api.mint.gg`, is shown.
* The reference works offline. Calling the API needs an internet connection, a Mint account and an API key (or Mint OAuth). Generation spends Mint Credits.

### Known bugs
None known. Report docset problems in an issue on this repository or at https://github.com/mintdotgg/mint-api-skill/issues.

### Other
Mint, the API's operator, keeps this docset in step with the published OpenAPI document. Mint sends an update pull request whenever the reference changes.
