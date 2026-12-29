# /// script
# requires-python = ">=3.11"
# dependencies = ["lxml>=5", "pillow>=10", "pygments>=2.17", "requests>=2.31"]
# ///
"""Build Dash archives from Pydantic's published Starlight documentation."""

import argparse
import json
import plistlib
import re
import shutil
import sqlite3
import tarfile
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote, unquote, urldefrag, urljoin, urlsplit
from xml.etree import ElementTree

import requests
from lxml import html
from lxml.builder import E
from PIL import Image
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_by_name
from pygments.util import ClassNotFound
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

HERE = Path(__file__).resolve().parent
SITE = "https://pydantic.dev/docs/"
PROJECTS = {
    "Pydantic_Validation": ("validation/latest/", "pydantic", "LICENSE"),
    "HTTPX2": ("httpx2/", "httpx2", "LICENSE.md"),
}
HEADINGS = ("h2", "h3", "h4", "h5", "h6")


def fetch(url):
    with requests.Session() as session:
        session.headers["User-Agent"] = "DashDocsetGenerator/1.0 (https://github.com/tgrecojs)"
        retry = Retry(total=3, backoff_factor=1, status_forcelist=(429, 502, 503, 504))
        session.mount("https://", HTTPAdapter(max_retries=retry))
        response = session.get(url, timeout=45)
        response.raise_for_status()
        return response.content


def read_page(url):
    tree = html.fromstring(fetch(url), parser=html.HTMLParser(encoding="utf-8"))
    title = tree.find('.//h1[@id="_top"]')
    body = tree.find('.//div[@class="sl-markdown-content"]')
    if title is None or body is None or not body.text_content().strip():
        raise ValueError(f"Missing documentation at {url}")
    return title.text_content().strip(), body


def make_static(body):
    # Render each example variant and its notes without the site's JavaScript.
    for panel in body.xpath('.//*[@role="tabpanel"]'):
        tab = body.get_element_by_id(panel.attrib.pop("aria-labelledby"))
        panel.attrib.pop("hidden", None)
        panel.attrib.pop("role")
        panel.addprevious(E.div(tab.text_content().strip(), {"class": "panel-name"}))
    for note in body.xpath(".//*[@popover]"):
        note.attrib.pop("popover")
        note.insert(0, E.strong(f"({note.get('id').split('-')[-1]})"))
    for button in body.xpath(".//button[@popovertarget]"):
        target = button.get("popovertarget")
        button.getparent().replace(button, E.a(f"({target.split('-')[-1]})", href="#" + target))
    for repl in body.xpath(".//*[@data-pyodide-repl]"):
        snippet = E.pre(E.code(repl.findtext("textarea"), {"class": "language-python"}))
        repl.getprevious().text = "To run this example, open the online documentation."
        repl.getparent().replace(repl, snippet)
    for frame in body.iter("iframe"):
        wrapper = frame.getparent()
        wrapper.getparent().replace(wrapper, E.a("Watch video online", href=frame.get("src")))
    for form in body.xpath(".//form"):
        previous = form.getprevious()
        if previous is not None and "newsletter" in previous.text_content():
            previous.drop_tree()
        form.drop_tree()
    for node in body.xpath(
        './/script|.//svg|.//button|.//a[@class="sl-anchor-link"]'
        '|.//*[contains(@class,"tablist-wrapper")]|.//starlight-tabs-restore'
    ):
        node.drop_tree()
    for element in body.iter():
        for key in list(element.attrib):
            if key.startswith(("on", "data-")) or key in ("style", "srcset"):
                del element.attrib[key]
    # Closed disclosure widgets can hide a Dash search target.
    for details in body.iter("details"):
        if details.xpath(".//*[@id]"):
            details.set("open", "")
    for code in body.xpath(".//pre/code[@class]"):
        language = code.get("class").split()[0].removeprefix("language-")
        try:
            lexer = get_lexer_by_name(language, stripnl=False, ensurenl=False)
        except ClassNotFound:
            continue
        markup = highlight(code.text_content(), lexer, HtmlFormatter(nowrap=True))
        code.getparent().replace(code, html.fragment_fromstring(markup, create_parent="code"))


def localize(body, url, paths, documents):
    for image in body.xpath(".//img"):
        src = urljoin(url, image.get("src"))
        # Keep the text of status badges and company links, omit decorative avatars.
        if "/img/" not in src and "upload.wikimedia.org/" not in src:
            image.getparent().replace(image, E.span(image.get("alt", "")))
            continue
        # Wikimedia no longer serves the 480px thumbnail linked by HTTPX2.
        src = src.replace("/480px-Open_proxy_", "/500px-Open_proxy_")
        dest = documents / "images" / Path(urlsplit(src).path).name
        if not dest.exists():
            content = fetch(src)
            Image.open(BytesIO(content)).verify()
            dest.write_bytes(content)
        image.set("src", "images/" + dest.name)
    for link in body.xpath(".//a[@href]"):
        target, fragment = urldefrag(urljoin(url, link.get("href")))
        target = target.replace("https://docs.pydantic.dev/latest/", SITE + "validation/latest/")
        key = target.rstrip("/") + "/"
        if key in paths:
            # Two old fragment names still occur in the published documentation.
            fragment = {
                "asgitransport": "asgi-transport",
                "annotated-validators": "using-the-annotated-pattern",
            }.get(fragment, fragment)
            target = paths[key]
        link.set("href", target + ("#" + fragment if fragment else ""))


def symbols(body, page):
    """Yield (target, name, Dash type) for API headings and selected guide sections."""
    for heading in body.iter(*HEADINGS):
        anchor = heading.get("id", "")
        label = " ".join(heading.text_content().split())
        if not anchor or not label:
            continue
        if re.match(r"^(pydantic\w*|httpx2|httpcore2)\.", anchor):
            parts = anchor.split(".")
            member = parts[-2].lstrip("_")[:1].isupper()
            name = ".".join(parts[-2:]) if member else parts[-1]
            if parts[0] == "httpcore2":
                name = "httpcore2." + name
            following = heading.getparent().getnext()
            while following is not None and following.text_content().startswith("@"):
                following = following.getnext()
            signature = following.text_content().strip() if following is not None else ""
            if page == "api/exceptions/" or name.endswith(("Error", "Exception")):
                kind = "Exception"
            elif re.match(r"(async )?def ", signature):
                kind = "Method" if member else "Function"
            elif member:
                kind = "Attribute"
            elif name in ("MAX_EMAIL_LENGTH", "DEFAULT_REF_TEMPLATE", "__version__"):
                kind = "Constant"
            elif re.fullmatch(r"UUID\d", name):
                kind = "Type"
            else:
                kind = "Class"
            yield heading, name, kind
        elif page in ("errors/validation_errors/", "errors/usage_errors/") and heading.tag == "h2":
            yield heading, anchor, "Error"
        elif page == "api/api/" and label in (
            "Response",
            "Request",
            "URL",
            "Origin",
            "Headers",
            "Cookies",
            "Proxy",
        ):
            # The HTTPX2 API documents these classes as lists, without member IDs.
            yield heading, label, "Class"
            items = heading.getparent().xpath("following-sibling::ul[1]/li")
            for item in items:
                match = re.match(r"(def \.?|\.)(\w+)", item.text_content().strip())
                if match:
                    name = label + "." + match[2]
                    item.set("id", "httpx2." + name)
                    yield item, name, "Attribute" if match[1] == "." else "Method"
        elif page == "api/environment_variables/" and label.isupper():
            for variable in label.split(", "):
                yield heading, variable, "Environment"
        elif (
            heading.tag == "h2"
            and not page.startswith(("api/", "get-started/changelog/"))
            and not label.startswith("httpcore2.")
            and label not in ("Introduction", "Example", "Examples", "Usage", "Installation")
        ):
            yield heading, label, "Section"
    if page == "httpcore2/exceptions/":
        for code in body.xpath(".//li/code"):
            name = code.text_content()
            code.set("id", name)
            yield code, name, "Exception"


def save_page(file, title, name, url, body):
    page_title = "Getting started" if title == name else title
    if file.name == "index.html":
        page_title = "All topics"
    tree = E.html(
        E.head(
            E.meta(charset="utf-8"),
            E.meta(name="viewport", content="width=device-width"),
            E.title(page_title),
            E.link(rel="stylesheet", href="dash.css"),
        ),
        E.body(
            E.nav(E.a("All topics", href="index.html"), E.a("View online ↗", href=url)),
            E.main(E.h1(title, id="_top"), body),
            E.footer(E.a("All topics", href="index.html"), E.a("License", href="license.txt")),
        ),
        lang="en",
    )
    file.write_bytes(html.tostring(tree, encoding="utf-8", doctype="<!DOCTYPE html>"))


def verify(documents, rows):
    """Check every local reference against the serialized files before packaging."""
    targets = {}
    references = [(path, "searchIndex") for _, _, path in rows]
    for page in documents.glob("*.html"):
        tree = html.parse(str(page), parser=html.HTMLParser(encoding="utf-8"))
        targets[page.name] = set(tree.xpath("//@id"))
        for link in tree.xpath("//a/@href"):
            if not urlsplit(link).scheme:
                references.append((link, page.name))
        for asset in tree.xpath("//@src|//link/@href"):
            if not (documents / asset).is_file():
                raise ValueError(f"{page.name}: missing offline resource {asset}")
    for ref, origin in references:
        file, fragment = urldefrag(ref)
        file = file or origin
        if not (documents / file).is_file() or (fragment and unquote(fragment) not in targets[file]):
            raise ValueError(f"{origin}: broken reference {ref}")
    if any(not name.strip() or len(name.splitlines()) != 1 for name, _, _ in rows):
        raise ValueError("Empty or multiline search entry")


def build(folder, root, urls):
    section, package, license_file = PROJECTS[folder]
    source = HERE.parent / folder
    metadata = json.loads((source / "docset.json").read_text())
    name, version = metadata["name"], metadata["version"]
    current = json.loads(fetch(f"https://pypi.org/pypi/{package}/json"))["info"]["version"]
    if current != version:
        raise ValueError(f"Review the latest {package} release ({current}) and update docset.json")
    base = SITE + section
    ordered = sorted(urls, key=lambda u: (not u.startswith(base + "get-started/"), u))
    paths = {
        u: u[len(base) :].strip("/").replace("/", "-") + ".html" for u in ordered if u.startswith(base)
    }
    if base + "get-started/" not in paths or len(paths) != len(set(paths.values())):
        raise ValueError(f"Missing start page or conflicting paths for {name}")
    bundle = root / (folder + ".docset")
    resources = bundle / "Contents/Resources"
    documents = resources / "Documents"
    (documents / "images").mkdir(parents=True)
    shutil.copy(HERE / "dash.css", documents)
    license_url = f"https://raw.githubusercontent.com/pydantic/{package}/v{version}/{license_file}"
    licenses = [fetch(license_url)]
    if package == "pydantic":
        licenses.append(fetch(license_url.replace("/LICENSE", "/pydantic-core/LICENSE")))
        for repo in ("pydantic-settings", "pydantic-extra-types"):
            licenses.append(fetch(f"https://raw.githubusercontent.com/pydantic/{repo}/main/LICENSE"))
    (documents / "license.txt").write_bytes(b"\n\n".join(licenses))
    icon = Image.open(BytesIO(fetch(SITE + "favicon.png"))).convert("RGBA")
    for filename, size in (("icon.png", 16), ("icon@2x.png", 32)):
        icon.resize((size, size), Image.Resampling.LANCZOS).save(bundle / filename)
    info = {
        "CFBundleIdentifier": package,
        "CFBundleName": name,
        "DocSetPlatformFamily": package,
        "isDashDocset": True,
        "DashDocSetFamily": "dashtoc",
        "dashIndexFilePath": "index.html",
    }
    (bundle / "Contents/Info.plist").write_bytes(plistlib.dumps(info))

    topics = E.div()
    rows = [(name, "Package", "index.html")]
    group = None
    with ThreadPoolExecutor(max_workers=4) as pool:
        for url, (title, body) in zip(paths, pool.map(read_page, paths)):
            page = url[len(base) :]
            if (
                package == "pydantic"
                and page == "get-started/"
                and f"v{version}" not in body.text_content()
            ):
                raise ValueError(f"Published documentation does not match {version}")
            make_static(body)
            localize(body, url, paths, documents)
            category = page.split("/")[0]
            if group != category:
                group = category
                topics.append(
                    E.h2(
                        {"api": "API", "httpcore2": "HTTPCore 2"}.get(
                            group, group.replace("-", " ").capitalize()
                        )
                    )
                )
                links = E.ul()
                topics.append(links)
            label = "Getting started" if title == name else title
            if group == "httpcore2" and page != "httpcore2/":
                label = "httpcore2 · " + label
            links.append(E.li(E.a(label, href=paths[url])))
            entries = list(symbols(body, page))
            if not any(symbol == label for _, symbol, _ in entries):
                rows.append((label, "Guide", paths[url]))
            for node, symbol, kind in entries:
                rows.append((symbol, kind, paths[url] + "#" + node.get("id")))
                anchor = E.a(
                    {"class": "dashAnchor", "name": f"//apple_ref/cpp/{kind}/{quote(symbol, safe='')}"}
                )
                if node.tag == "li":
                    node.insert(0, anchor)
                else:
                    node.addprevious(anchor)
            for heading in body.xpath('.//h2[not(preceding-sibling::a[@class="dashAnchor"])]'):
                section_name = quote(heading.text_content().strip(), safe="")
                heading.addprevious(
                    E.a({"class": "dashAnchor", "name": f"//apple_ref/cpp/Section/{section_name}"})
                )
            save_page(documents / paths[url], title, name, url, body)
    save_page(documents / "index.html", name + " · " + version, name, base + "get-started/", topics)
    verify(documents, rows)
    db = sqlite3.connect(resources / "docSet.dsidx")
    with db:
        db.execute("CREATE TABLE searchIndex(id INTEGER PRIMARY KEY, name TEXT, type TEXT, path TEXT)")
        db.execute("CREATE UNIQUE INDEX anchor ON searchIndex(name, type, path)")
        db.executemany("INSERT OR IGNORE INTO searchIndex(name,type,path) VALUES (?,?,?)", rows)
    db.close()

    archive = root / metadata["archive"]
    with tarfile.open(archive, "w:gz") as tar:
        tar.add(bundle, arcname=bundle.name)
    for file in [archive, bundle / "icon.png", bundle / "icon@2x.png"]:
        shutil.copy(file, source)
    print(f"{archive.name}: {len(paths)} documentation pages, {len(rows)} entries")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", choices=[*PROJECTS, "both"], default="both", nargs="?")
    args = parser.parse_args()
    sitemap = ElementTree.fromstring(fetch(SITE + "sitemap.xml"))
    urls = [loc.text for loc in sitemap.findall(".//{*}loc")]
    with TemporaryDirectory() as directory:
        for project in PROJECTS if args.project == "both" else [args.project]:
            build(project, Path(directory), urls)
