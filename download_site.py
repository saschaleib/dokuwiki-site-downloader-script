#!/usr/bin/env python3

# download_site.py

# Mirrors a set of pages from a (DokuWiki-based) website to static files.
# Author: Sascha Leib / Claude Code
# License: GPL3

from __future__ import annotations

import os
import re
import sys
import html
import posixpath
from urllib.parse import urljoin
from urllib.parse import urlsplit
from dataclasses import dataclass, field

try:
    import yaml
except ImportError:
    sys.exit(
        "Missing dependency 'PyYAML'. Install it with:\n"
        "    pip install pyyaml"
    )

try:
    import requests
except ImportError:
    sys.exit(
        "Missing dependency 'requests'. Install it with:\n"
        "    pip install requests"
    )


# --------------------------------------------------------------------------
# Config loading
# --------------------------------------------------------------------------

@dataclass
class AlternativeSpec:
    name: str
    pattern: str
    file_ext: str | None = None
    legacy_suffix: str | None = None


@dataclass
class TextReplacement:
    search: str
    replace: str
    regex: bool = False
    applies_to: list[str] | None = None


@dataclass
class Config:
    list_path: str
    list_is_url: bool
    alternatives: list[AlternativeSpec]
    target: str
    base: str
    add_file_ext: bool
    default_file_ext: str
    text_replacements: list[TextReplacement] = field(default_factory=list)
    # (username, password) for HTTP Basic Auth, or None for anonymous access.
    auth: tuple[str, str] | None = None


def load_config(config_path: str) -> Config:
    if not os.path.isfile(config_path):
        sys.exit(f"ERROR: config file not found: {config_path}")

    with open(config_path, "r", encoding="utf-8") as f:
        try:
            raw = yaml.safe_load(f)
        except yaml.YAMLError as exc:
            sys.exit(f"ERROR: could not parse config file {config_path}: {exc}")

    if not isinstance(raw, dict):
        sys.exit(f"ERROR: config file {config_path} does not contain a YAML mapping")

    config_dir = os.path.dirname(os.path.abspath(config_path))

    def required(key):
        if key not in raw:
            sys.exit(f"ERROR: config is missing required key '{key}'")
        return raw[key]

    list_value = required("list")
    list_is_url = list_value.startswith("http://") or list_value.startswith("https://")
    if list_is_url:
        list_path = list_value
    else:
        list_path = list_value
        if not os.path.isabs(list_path):
            list_path = os.path.join(config_dir, list_path)

    base = required("base")
    if not base.endswith("/"):
        base += "/"

    target = required("target")

    alternatives_raw = raw.get("alternatives", [""])
    if not isinstance(alternatives_raw, list) or not alternatives_raw:
        sys.exit("ERROR: 'alternatives' must be a non-empty list")

    alternatives: list[AlternativeSpec] = []
    seen_alt_names: set[str] = set()
    for i, item in enumerate(alternatives_raw):
        if isinstance(item, str):
            spec = AlternativeSpec(
                name=item,
                pattern="{base}{slug}" + item,
                file_ext=None,
                legacy_suffix=item,
            )
        elif isinstance(item, dict):
            missing = [k for k in ("name", "pattern", "fileExt") if k not in item]
            if missing:
                sys.exit(
                    f"ERROR: alternatives[{i}] is missing {missing} "
                    f"(needs 'name', 'pattern', and 'fileExt', or use a "
                    f"plain string for the legacy \"\"/\".md\"-style form)"
                )
            pattern = str(item["pattern"])
            if "{slug}" not in pattern:
                sys.exit(f"ERROR: alternatives[{i}] pattern {pattern!r} must contain '{{slug}}'")
            spec = AlternativeSpec(
                name=str(item["name"]),
                pattern=pattern,
                file_ext=str(item["fileExt"]),
            )
        else:
            sys.exit(f"ERROR: alternatives[{i}] must be a string or a mapping")

        if spec.name in seen_alt_names:
            print(
                f"WARNING: duplicate alternatives name {spec.name!r} "
                f"(appliesTo will match all entries sharing that name)"
            )
        seen_alt_names.add(spec.name)
        alternatives.append(spec)

    username = raw.get("username")
    password = raw.get("password")
    auth = None
    if username is not None and password is not None:
        auth = (str(username), str(password))
        if base.lower().startswith("http://"):
            print(
                "WARNING: username/password are set but 'base' uses plain "
                "http:// - HTTP Basic Auth sends the password unencrypted"
            )
    elif username is not None or password is not None:
        print(
            "WARNING: only one of 'username' and 'password' is set in the "
            "config; both are needed for HTTP Basic Auth, so requests will "
            "be sent without credentials"
        )

    options = raw.get("options", {}) or {}
    add_file_ext = bool(options.get("addFileExt", False))
    default_file_ext = options.get("defaultFileExt", ".html")

    replacements_raw = raw.get("textReplacements", []) or []
    replacements: list[TextReplacement] = []
    for i, item in enumerate(replacements_raw):
        if "search" not in item or "replace" not in item:
            sys.exit(f"ERROR: textReplacements[{i}] needs 'search' and 'replace'")

        applies_to_raw = item.get("appliesTo")
        if applies_to_raw is None:
            applies_to = None
        elif isinstance(applies_to_raw, str):
            applies_to = [applies_to_raw]
        elif isinstance(applies_to_raw, list):
            applies_to = [str(a) for a in applies_to_raw]
        else:
            sys.exit(
                f"ERROR: textReplacements[{i}] 'appliesTo' must be a string "
                f"or a list of strings"
            )
        if applies_to is not None:
            for a in applies_to:
                if a not in seen_alt_names:
                    print(
                        f"WARNING: textReplacements[{i}] appliesTo value {a!r} "
                        f"is not among configured alternatives {sorted(seen_alt_names)!r}"
                    )

        replacements.append(
            TextReplacement(
                search=item["search"],
                replace=item["replace"],
                regex=bool(item.get("regex", False)),
                applies_to=applies_to,
            )
        )
        if replacements[-1].regex:
            try:
                re.compile(replacements[-1].search)
            except re.error as exc:
                sys.exit(f"ERROR: invalid regex in textReplacements[{i}]: {exc}")

    return Config(
        list_path=list_path,
        list_is_url=list_is_url,
        alternatives=alternatives,
        target=target,
        base=base,
        add_file_ext=add_file_ext,
        default_file_ext=default_file_ext,
        text_replacements=replacements,
        auth=auth,
    )


def load_url_list(list_path: str) -> list[str]:
    if not os.path.isfile(list_path):
        sys.exit(f"ERROR: URL list file not found: {list_path}")

    urls = []
    with open(list_path, "r", encoding="utf-8") as f:
        for line_no, raw_line in enumerate(f, start=1):
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            urls.append(line)
    return urls


# --------------------------------------------------------------------------
# URL / path handling
# --------------------------------------------------------------------------

def slug_for(url: str, base: str) -> str | None:
    """
    Strip `base` off an input URL to get its slug (e.g. "logic/index").
    Returns None if the URL doesn't start with `base`, or if the
    remainder is empty (bare root URL - not expected per project
    assumptions).
    """
    if not url.startswith(base):
        return None
    remainder = url[len(base):]
    if remainder == "":
        return None
    return remainder


def build_relative_path(slug: str, alt: AlternativeSpec, add_file_ext: bool, default_ext: str) -> str:
    """
    Build the target-relative local file path for one (slug, alternative)
    combination.
    """
    if alt.file_ext is not None:
        return slug + alt.file_ext

    combined = slug + (alt.legacy_suffix or "")
    last_segment = posixpath.basename(combined)
    has_extension = "." in last_segment
    if add_file_ext and not has_extension:
        combined += default_ext
    return combined


def local_fs_path(target_dir: str, relative_path: str) -> str:
    # Convert the (posix-style) relative URL path into an OS-appropriate path.
    parts = relative_path.split("/")
    return os.path.join(target_dir, *parts)


# --------------------------------------------------------------------------
# Fetching
# --------------------------------------------------------------------------

@dataclass
class FetchResult:
    ok: bool
    content: str | None = None
    warning: str | None = None
    redirect_to: str | None = None


def fetch_url(url: str, timeout: float = 15.0,
              auth: tuple[str, str] | None = None) -> FetchResult:
    try:
        # allow_redirects=False also means the credentials are never
        # forwarded to a different host by a redirect.
        response = requests.get(url, timeout=timeout, allow_redirects=False, auth=auth)
    except requests.exceptions.RequestException as exc:
        return FetchResult(ok=False, warning=f"network error fetching {url}: {exc}")

    if response.is_redirect or response.status_code in (301, 302, 303, 307, 308):
        location = response.headers.get("Location", "")
        warning = f"unexpected redirect for {url} -> {location or '?'} (skipped)"
        if response.status_code == 301 and location:
            # Location may be relative; resolve it against the request URL.
            return FetchResult(
                ok=False,
                warning=warning,
                redirect_to=urljoin(url, location),
            )
        return FetchResult(ok=False, warning=warning)

    if response.status_code != 200:
        hint = ""
        if response.status_code == 401:
            hint = (" - credentials rejected, check username/password"
                    if auth else " - authentication required, set username/password in the config")
        return FetchResult(
            ok=False,
            warning=f"HTTP {response.status_code} fetching {url}{hint} (skipped)",
        )

    # Respect the server-declared encoding where possible, default to utf-8.
    if not response.encoding:
        response.encoding = "utf-8"

    return FetchResult(ok=True, content=response.text)


def load_url_list_from_web(list_url: str, base: str,
                           auth: tuple[str, str] | None = None) -> list[str]:
    """
    Download an (X)HTML page (e.g. a DokuWiki sitemap export) and extract
    the page URLs to mirror from its <a href="..."> links. Only links that
    start with `base` are kept, in order of first appearance, deduplicated.
    A failure to download the list itself is fatal (there is nothing to do
    without it), unlike per-page fetch failures later on.
    """
    result = fetch_url(list_url, auth=auth)
    if not result.ok:
        sys.exit(f"ERROR: could not download URL list from {list_url}: {result.warning}")

    hrefs = re.findall(r'<a\b[^>]*\bhref="([^"]+)"', result.content, re.IGNORECASE)

    urls = []
    seen = set()
    for raw_href in hrefs:
        href = html.unescape(raw_href)
        if href.startswith("/"):
            href = urljoin(base, href)
        if href.startswith(base) and href not in seen:
            seen.add(href)
            urls.append(href)

    if not urls:
        print(f"WARNING: no links starting with {base!r} found in {list_url}")

    return urls


# --------------------------------------------------------------------------
# Content transformation
# --------------------------------------------------------------------------

def build_redirect_page(target_url: str) -> str:

    """Minimal static HTML page that forwards the visitor to `target_url`."""

    safe = html.escape(target_url, quote=True)
    return (
        "<!DOCTYPE html>\n"
        '<html>\n<head>\n<meta charset="utf-8">\n'
        f'<meta http-equiv="Refresh" content="0; URL={safe}">\n'
        f'<link rel="canonical" href="{safe}">\n'
        "<title>Redirecting&hellip;</title>\n"
        "</head>\n<body>\n"
        f'<p>This page has moved to <a href="{safe}">{safe}</a>.</p>\n'
        "</body>\n</html>\n"
    )


def apply_text_replacements(content: str, replacements: list[TextReplacement], alt: str) -> str:
    for r in replacements:
        if r.applies_to is not None and alt not in r.applies_to:
            continue
        if r.regex:
            content = re.sub(r.search, r.replace, content)
        else:
            content = content.replace(r.search, r.replace)
    return content


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

def main():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    config_path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(script_dir, "config.yaml")

    config = load_config(config_path)
    if config.list_is_url:
        urls = load_url_list_from_web(config.list_path, config.base, config.auth)
    else:
        urls = load_url_list(config.list_path)

    target_path = os.path.normpath(config.target)
    if os.path.islink(target_path):
        real_target = os.path.realpath(target_path)
        if not os.path.isdir(real_target):
            os.makedirs(real_target, exist_ok=True)
    elif not os.path.isdir(target_path):
        os.makedirs(target_path, exist_ok=True)

    total_attempted = 0
    total_ok = 0
    warnings: list[str] = []

    for url in urls:
        slug = slug_for(url, config.base)
        if slug is None:
            msg = f"URL does not match configured base, or is a bare root URL: {url} (skipped)"
            warnings.append(msg)
            print(f"WARNING: {msg}")
            continue

        for alt in config.alternatives:
            fetch_target = alt.pattern.format(base=config.base, slug=slug)
            total_attempted += 1

            result = fetch_url(fetch_target, auth=config.auth)
            rel_path = build_relative_path(slug, alt, config.add_file_ext, config.default_file_ext)

            if result.redirect_to:
                # Permanent redirect: leave a small HTML stub behind instead.
                if not rel_path.lower().endswith((".html", ".htm")):
                    msg = (f"{result.warning}; not writing a redirect stub for "
                           f"non-HTML file {rel_path}")
                    warnings.append(msg)
                    print(f"WARNING: {msg}")
                    continue
                content = build_redirect_page(result.redirect_to)
                note = f"REDIRECT -> {result.redirect_to}"
                warnings.append(f"redirect stub written for {fetch_target} -> {result.redirect_to}")
            elif not result.ok:
                warnings.append(result.warning)
                print(f"WARNING: {result.warning}")
                continue
            else:
                content = result.content
                note = None

            content = apply_text_replacements(content, config.text_replacements, alt.name)

            out_path = local_fs_path(config.target, rel_path)
            os.makedirs(os.path.dirname(out_path), exist_ok=True)
            with open(out_path, "w", encoding="utf-8") as f:
                f.write(content)

            total_ok += 1
            print(f"OK: {fetch_target} -> {out_path}" + (f" [{note}]" if note else ""))

    print()
    print(f"Done. {total_ok}/{total_attempted} files downloaded successfully, "
          f"{len(warnings)} warning(s).")
    if warnings:
        print("Warnings summary:")
        for w in warnings:
            print(f"  - {w}")


if __name__ == "__main__":
    main()
