#!/usr/bin/env python3
"""Build the Mint API docset for Dash and Zeal from Mint's published OpenAPI document.

Standard library only; needs no Mint account or API key.

    python3 generate.py                      # downloads https://api.mint.gg/openapi.json
    python3 generate.py --spec openapi.json  # uses a saved copy
    tar --exclude='.DS_Store' -cvzf Mint_API.tgz Mint_API.docset
"""

import argparse
import copy
import hashlib
import html
import json
import re
import shutil
import sqlite3
import sys
import urllib.request
from pathlib import Path

SPEC_URL = "https://api.mint.gg/openapi.json"
PRODUCTION_SERVER = "https://api.mint.gg"
DOCS_URL = "https://docs.mint.gg/developers/api-overview"
HERE = Path(__file__).resolve().parent
DOCSET = HERE / "Mint_API.docset"
NON_PRODUCTION = re.compile(r"(?i)https?://(?:[a-z0-9-]+\.)*(?:dev\.mint\.gg|mint\.localhost)[^\s\"')<]*")
METHODS = ("get", "post", "put", "patch", "delete")
COMPONENT_TYPES = {
    "schemas": "Type",
    "responses": "Object",
    "parameters": "Parameter",
    "headers": "Field",
    "securitySchemes": "Guide",
}

STYLE = """
body { font: 14px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif; margin: 24px; color: #1d1d1f; max-width: 960px; }
h1 { font-size: 22px; margin-bottom: 4px; } h2 { font-size: 17px; margin-top: 28px; } h3 { font-size: 15px; }
code, pre { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 12.5px; }
pre { background: #f5f5f7; padding: 10px 12px; border-radius: 6px; overflow-x: auto; }
table { border-collapse: collapse; width: 100%; margin: 8px 0 16px; } th, td { border: 1px solid #d2d2d7; padding: 6px 8px; text-align: left; vertical-align: top; }
th { background: #f5f5f7; } .method { font-weight: 700; text-transform: uppercase; margin-right: 6px; } .muted { color: #6e6e73; }
a { color: #0a66c2; text-decoration: none; } a:hover { text-decoration: underline; }
@media (prefers-color-scheme: dark) { body { background: #1d1d1f; color: #f5f5f7; } pre, th { background: #2c2c2e; } th, td { border-color: #3a3a3c; } a { color: #4ea1ff; } .muted { color: #a1a1a6; } }
"""


def load_spec(path):
    if path:
        return json.loads(Path(path).read_text())
    request = urllib.request.Request(SPEC_URL, headers={"User-Agent": "Mozilla/5.0 (compatible; Mint-API-docset-generator)"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.loads(response.read())


def production_only(spec):
    spec = copy.deepcopy(spec)
    spec["servers"] = [{"url": PRODUCTION_SERVER, "description": "Production"}]
    for item in spec.get("paths", {}).values():
        item.pop("servers", None)
        for method in METHODS:
            if method in item:
                item[method].pop("servers", None)
    text = json.dumps(spec)
    if NON_PRODUCTION.search(text):
        # Map development hosts to their production hosts and keep the path.
        def to_production(match):
            url = re.sub(r"(?i)^http://", "https://", match.group(0))
            url = re.sub(r"(?i)\.dev\.mint\.gg|\.mint\.localhost", ".mint.gg", url, count=1)
            return re.sub(r"(?i)//dev\.mint\.gg|//mint\.localhost", "//mint.gg", url, count=1)
        spec = json.loads(NON_PRODUCTION.sub(to_production, text))
    return spec


def esc(value):
    return html.escape(str(value), quote=True)


def slug(value):
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", str(value)).strip("-") or "item"


def markdown(text):
    """Minimal Markdown: paragraphs, inline code, links. Images become plain links."""
    if not text:
        return ""
    blocks = re.split(r"\n\s*\n", str(text).strip())
    out = []
    for block in blocks:
        if block.startswith("```"):
            body = re.sub(r"^```[^\n]*\n?|```$", "", block.strip())
            out.append(f"<pre><code>{esc(body)}</code></pre>")
            continue
        value = esc(block)
        value = re.sub(r"!\[([^\]]*)\]\(([^)\s]+)\)", r'<a href="\2">\1</a>', value)
        value = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", r'<a href="\2">\1</a>', value)
        value = re.sub(r"`([^`]+)`", r"<code>\1</code>", value)
        value = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", value)
        out.append("<p>" + value.replace("\n", "<br>") + "</p>")
    return "\n".join(out)


class Builder:
    def __init__(self, spec):
        self.spec = spec
        self.components = spec.get("components", {})
        self.entries = []
        self.files = {}

    def ref_target(self, ref):
        # "#/components/schemas/Name" -> ("schemas", "Name")
        parts = ref.split("/")
        if len(parts) == 4 and parts[0] == "#" and parts[1] == "components":
            return parts[2], parts[3]
        return None, None

    def ref_link(self, ref):
        group, name = self.ref_target(ref)
        if not group:
            return esc(ref)
        return f'<a href="{esc(group)}-{esc(slug(name))}.html">{esc(name)}</a>'

    def resolve(self, node, depth=0):
        while isinstance(node, dict) and "$ref" in node and depth < 20:
            group, name = self.ref_target(node["$ref"])
            node = self.components.get(group, {}).get(name, {})
            depth += 1
        return node

    def type_of(self, schema):
        if not isinstance(schema, dict):
            return ""
        if "$ref" in schema:
            return self.ref_link(schema["$ref"])
        for key in ("oneOf", "anyOf", "allOf"):
            if key in schema:
                joiner = " | " if key != "allOf" else " &amp; "
                return joiner.join(self.type_of(s) for s in schema[key]) or key
        kind = schema.get("type", "")
        if isinstance(kind, list):
            kind = " | ".join(kind)
        if kind == "array":
            return f"array of {self.type_of(schema.get('items', {})) or 'any'}"
        extra = []
        if "enum" in schema:
            extra.append("one of " + ", ".join(f"<code>{esc(v)}</code>" for v in schema["enum"][:30]))
        if "format" in schema:
            extra.append(esc(schema["format"]))
        base = esc(kind) if kind else ("object" if "properties" in schema else "")
        return base + (f" <span class=\"muted\">({'; '.join(extra)})</span>" if extra else "")

    def properties_table(self, schema):
        schema = self.resolve(schema)
        props = schema.get("properties") if isinstance(schema, dict) else None
        if not props:
            return ""
        required = set(schema.get("required", []))
        rows = []
        for name, prop in props.items():
            description = prop.get("description", "") if isinstance(prop, dict) else ""
            rows.append(
                f"<tr><td><code>{esc(name)}</code>{' <span class=\"muted\">required</span>' if name in required else ''}</td>"
                f"<td>{self.type_of(prop)}</td><td>{markdown(description)}</td></tr>"
            )
        return "<table><tr><th>Field</th><th>Type</th><th>Description</th></tr>" + "".join(rows) + "</table>"

    def page(self, name, title, body):
        document = (
            "<!DOCTYPE html><html><head><meta charset=\"utf-8\">"
            f"<title>{esc(title)}</title><link rel=\"stylesheet\" href=\"style.css\"></head>"
            f"<body>{body}<p class=\"muted\">Generated from the published Mint OpenAPI document "
            f"(version {esc(self.spec.get('info', {}).get('version', ''))}). "
            f"<a href=\"{DOCS_URL}\">Online documentation</a>.</p></body></html>"
        )
        self.files[name] = document

    def add(self, name, kind, path):
        name = " ".join(str(name).split())
        if name:
            self.entries.append((name, kind, path))

    def build_operations(self):
        by_tag = {}
        for path, item in self.spec.get("paths", {}).items():
            shared = item.get("parameters", [])
            for method in METHODS:
                op = item.get(method)
                if not op:
                    continue
                op_id = op.get("operationId") or slug(f"{method}-{path}")
                file = f"op-{slug(op_id)}.html"
                summary = op.get("summary") or f"{method.upper()} {path}"
                for tag in op.get("tags", ["Other"]):
                    by_tag.setdefault(tag, []).append((summary, method, path, file))
                params = shared + op.get("parameters", [])
                rows = []
                for param in params:
                    ref = param.get("$ref") if isinstance(param, dict) else None
                    resolved = self.resolve(param)
                    label = esc(resolved.get("name", ""))
                    if ref:
                        label = self.ref_link(ref).replace(f">{esc(self.ref_target(ref)[1])}<", f">{label or esc(self.ref_target(ref)[1])}<")
                    rows.append(
                        f"<tr><td><code>{label}</code>{' <span class=\"muted\">required</span>' if resolved.get('required') else ''}</td>"
                        f"<td>{esc(resolved.get('in', ''))}</td><td>{self.type_of(resolved.get('schema', {}))}</td>"
                        f"<td>{markdown(resolved.get('description', ''))}</td></tr>"
                    )
                body = [f"<h1><span class=\"method\">{esc(method)}</span><code>{esc(path)}</code></h1>",
                        f"<p><strong>{esc(summary)}</strong> <span class=\"muted\">operationId <code>{esc(op_id)}</code></span></p>",
                        markdown(op.get("description", ""))]
                if rows:
                    body.append("<h2>Parameters</h2><table><tr><th>Name</th><th>In</th><th>Type</th><th>Description</th></tr>" + "".join(rows) + "</table>")
                request = op.get("requestBody")
                if request:
                    ref = request.get("$ref")
                    request = self.resolve(request)
                    body.append("<h2>Request body</h2>" + (f"<p>{self.ref_link(ref)}</p>" if ref else "") + markdown(request.get("description", "")))
                    for media, content in request.get("content", {}).items():
                        schema = content.get("schema", {})
                        body.append(f"<h3><code>{esc(media)}</code>: {self.type_of(schema)}</h3>" + self.properties_table(schema))
                responses = op.get("responses", {})
                if responses:
                    body.append("<h2>Responses</h2><table><tr><th>Status</th><th>Description</th><th>Body</th></tr>")
                    for status, response in responses.items():
                        ref = response.get("$ref") if isinstance(response, dict) else None
                        resolved = self.resolve(response)
                        kinds = ", ".join(
                            f"<code>{esc(m)}</code>: {self.type_of(c.get('schema', {}))}" for m, c in resolved.get("content", {}).items()
                        )
                        desc = markdown(resolved.get("description", "")) + (f"<p>{self.ref_link(ref)}</p>" if ref else "")
                        body.append(f"<tr><td><code>{esc(status)}</code></td><td>{desc}</td><td>{kinds}</td></tr>")
                    body.append("</table>")
                security = op.get("security", self.spec.get("security"))
                if security is not None:
                    names = sorted({name for requirement in security for name in requirement})
                    body.append("<h2>Authentication</h2><p>" + (", ".join(
                        f'<a href="securitySchemes-{esc(slug(n))}.html">{esc(n)}</a>' for n in names) or "None") + "</p>")
                self.page(file, summary, "\n".join(body))
                self.add(f"{method.upper()} {path}", "Method", file)
                self.add(op_id, "Function", file)
                self.add(summary, "Method", file)
        return by_tag

    def build_components(self):
        for group, kind in COMPONENT_TYPES.items():
            for name, item in self.components.get(group, {}).items():
                file = f"{group}-{slug(name)}.html"
                resolved = self.resolve(item)
                body = [f"<h1>{esc(name)}</h1><p class=\"muted\">{esc(group)}</p>", markdown(resolved.get("description", ""))]
                if group == "schemas":
                    body.append(f"<p>Type: {self.type_of(item)}</p>" + self.properties_table(item))
                elif group == "responses":
                    for media, content in resolved.get("content", {}).items():
                        body.append(f"<h3><code>{esc(media)}</code>: {self.type_of(content.get('schema', {}))}</h3>" + self.properties_table(content.get("schema", {})))
                elif group in ("parameters", "headers"):
                    body.append(f"<p>In: <code>{esc(resolved.get('in', 'header'))}</code>. Type: {self.type_of(resolved.get('schema', {}))}.</p>")
                elif group == "securitySchemes":
                    fields = {k: v for k, v in resolved.items() if k in ("type", "scheme", "bearerFormat", "in", "name", "openIdConnectUrl")}
                    body.append("<pre><code>" + esc(json.dumps(fields, indent=2)) + "</code></pre>")
                    flows = resolved.get("flows")
                    if flows:
                        body.append("<pre><code>" + esc(json.dumps(flows, indent=2)) + "</code></pre>")
                self.page(file, name, "\n".join(body))
                self.add(resolved.get("name", name) if group == "parameters" else name, kind, file)

    def build_index(self, by_tag):
        info = self.spec.get("info", {})
        tags = {t.get("name"): t for t in self.spec.get("tags", [])}
        schemes = self.components.get("securitySchemes", {})
        body = [f"<h1>{esc(info.get('title', 'Mint API'))}</h1>",
                f"<p class=\"muted\">Version {esc(info.get('version', ''))} · Base URL <code>{PRODUCTION_SERVER}</code></p>",
                markdown(info.get("description", "")),
                "<h2>Authentication</h2><ul>" + "".join(
                    f'<li><a href="securitySchemes-{esc(slug(n))}.html">{esc(n)}</a></li>' for n in schemes) + "</ul>"]
        for tag in sorted(by_tag, key=lambda t: list(tags).index(t) if t in tags else 999):
            anchor = slug(tag)
            body.append(f'<h2 id="{esc(anchor)}">{esc(tag)}</h2>' + markdown(tags.get(tag, {}).get("description", "")) + "<ul>" + "".join(
                f'<li><a href="{file}"><span class="method">{esc(m)}</span><code>{esc(p)}</code></a> {esc(s)}</li>'
                for s, m, p, file in by_tag[tag]) + "</ul>")
            self.add(tag, "Category", f"index.html#{anchor}")
        self.page("index.html", info.get("title", "Mint API"), "\n".join(body))
        self.add(info.get("title", "Mint API"), "Guide", "index.html")


def write_docset(spec, builder):
    if DOCSET.exists():
        shutil.rmtree(DOCSET)
    documents = DOCSET / "Contents" / "Resources" / "Documents"
    documents.mkdir(parents=True)
    for name, content in builder.files.items():
        (documents / name).write_text(content, encoding="utf-8")
    (documents / "style.css").write_text(STYLE.strip() + "\n", encoding="utf-8")
    (documents / "openapi.json").write_text(json.dumps(spec, indent=2), encoding="utf-8")
    (DOCSET / "Contents" / "Info.plist").write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleIdentifier</key><string>gg.mint.api</string>
  <key>CFBundleName</key><string>Mint API</string>
  <key>DocSetPlatformFamily</key><string>mint</string>
  <key>isDashDocset</key><true/>
  <key>dashIndexFilePath</key><string>index.html</string>
  <key>isJavaScriptEnabled</key><false/>
</dict>
</plist>
""",
        encoding="utf-8",
    )
    database = sqlite3.connect(DOCSET / "Contents" / "Resources" / "docSet.dsidx")
    database.execute("CREATE TABLE searchIndex(id INTEGER PRIMARY KEY, name TEXT, type TEXT, path TEXT)")
    database.execute("CREATE UNIQUE INDEX anchor ON searchIndex(name, type, path)")
    database.executemany("INSERT OR IGNORE INTO searchIndex(name, type, path) VALUES (?, ?, ?)", builder.entries)
    database.commit()
    count = database.execute("SELECT COUNT(*) FROM searchIndex").fetchone()[0]
    database.close()
    for icon in ("icon.png", "icon@2x.png"):
        if (HERE / icon).exists():
            shutil.copy(HERE / icon, DOCSET / icon)
    return count


def check(spec):
    documents = DOCSET / "Contents" / "Resources" / "Documents"
    problems = []
    blob = "\n".join(p.read_text(encoding="utf-8") for p in documents.glob("*"))
    if NON_PRODUCTION.search(blob):
        problems.append("non-production URL in output")
    if re.search(r"<(?:script|img|iframe)\b|<link[^>]+href=\"https?:", blob, re.I):
        problems.append("remote or active content in output")
    database = sqlite3.connect(DOCSET / "Contents" / "Resources" / "docSet.dsidx")
    for name, path in database.execute("SELECT name, path FROM searchIndex"):
        if not name.strip() or "\n" in name:
            problems.append(f"bad index name {name!r}")
        if not (documents / path.split("#")[0]).exists():
            problems.append(f"missing page {path}")
    if database.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        problems.append("sqlite integrity check failed")
    database.close()
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--spec", help="path to a saved openapi.json")
    args = parser.parse_args()
    spec = production_only(load_spec(args.spec))
    builder = Builder(spec)
    by_tag = builder.build_operations()
    builder.build_components()
    builder.build_index(by_tag)
    count = write_docset(spec, builder)
    problems = check(spec)
    if problems:
        print("\n".join(problems[:20]), file=sys.stderr)
        return 1
    digest = hashlib.sha256(json.dumps(spec, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:12]
    version = f"{spec.get('info', {}).get('version', '0')}/{digest}"
    meta_path = HERE / "docset.json"
    meta = json.loads(meta_path.read_text()) if meta_path.exists() else {"name": "Mint API", "archive": "Mint_API.tgz"}
    meta["version"] = version
    meta_path.write_text(json.dumps(meta, indent=4) + "\n")
    pages = len(builder.files)
    print(f"Built {DOCSET.name}: {pages} pages, {count} index entries, version {version}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
