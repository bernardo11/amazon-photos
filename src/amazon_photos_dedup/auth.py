"""Authentication helpers for loading and validating Amazon Photos session cookies."""

from __future__ import annotations

import re
from pathlib import Path

from dotenv import dotenv_values


class AuthError(RuntimeError):
    """Raised when required Amazon Photos session cookies are missing or invalid."""


def normalize_cookies(raw_cookies: dict[str, str]) -> dict[str, str]:
    """
    Clean and normalize session cookies.

    Preserves hyphenated cookies (ubid-main / at-main) AND adds underscore
    variants (ubid_main / at_main) so amazon_photos.determine_tld() works
    automatically across .com and regional (.es, .co.uk, .de, etc.) stores.
    """
    cookies: dict[str, str] = {}
    for k, v in raw_cookies.items():
        if not k or v is None:
            continue
        key = k.strip()
        val = str(v).strip().strip('"').strip("'")
        if not val or val.startswith("COLA_AQUI") or val.startswith("PASTE_HERE"):
            continue
        cookies[key] = val

    # Preserve hyphenated .com cookies and also provide underscore aliases for determine_tld()
    if "ubid-main" in cookies and "ubid_main" not in cookies:
        cookies["ubid_main"] = cookies["ubid-main"]
    if "at-main" in cookies and "at_main" not in cookies:
        cookies["at_main"] = cookies["at-main"]

    return cookies


def validate_cookies(cookies: dict[str, str]) -> dict[str, str]:
    """Validate that session-id, ubid-*, and at-* cookies are present."""
    has_session = "session-id" in cookies
    has_ubid = any(k.startswith("ubid-") or k.startswith("ubid_") for k in cookies)
    has_at = any(k.startswith("at-") or k.startswith("at_") for k in cookies)

    if not (has_session and has_ubid and has_at):
        missing = []
        if not has_session:
            missing.append("session-id")
        if not has_ubid:
            missing.append("ubid-* (ex.: ubid-acbes ou ubid-main)")
        if not has_at:
            missing.append("at-* (ex.: at-acbes ou at-main)")
        raise AuthError(
            "Faltam cookies obrigatórios no ficheiro .env:\n  - " + "\n  - ".join(missing)
        )
    return cookies


def load_cookies(env_path: Path | str = ".env") -> dict[str, str]:
    """Read and validate Amazon Photos cookies from a .env file."""
    path = Path(env_path)
    if not path.exists():
        raise AuthError(
            f"Ficheiro {path.name} não encontrado em {path.parent}. "
            "Copia '.env.example' para '.env' e preenche session-id, ubid-* e at-*."
        )
    raw = dotenv_values(path)
    cleaned = {k: v for k, v in raw.items() if k and v is not None}
    return validate_cookies(normalize_cookies(cleaned))


def parse_curl_cookies(curl_command: str) -> dict[str, str]:
    """
    Extract Amazon Photos cookies from a browser 'Copy as cURL' snippet.

    Supports both `-H 'cookie: ...'` / `--header 'Cookie: ...'` and `-b '...'` / `--cookie '...'`.
    """
    cookie_header = ""
    # Match -H 'cookie: ...' or --header "Cookie: ..."
    header_match = re.search(
        r"(?:-H|--header)\s+['\"]cookie:\s*([^'\"]+)['\"]",
        curl_command,
        flags=re.IGNORECASE,
    )
    if header_match:
        cookie_header = header_match.group(1)
    else:
        b_match = re.search(
            r"(?:-b|--cookie)\s+['\"]([^'\"]+)['\"]",
            curl_command,
            flags=re.IGNORECASE,
        )
        if b_match:
            cookie_header = b_match.group(1)

    if not cookie_header:
        raise AuthError("Não foi encontrado nenhum cabeçalho de cookies no comando cURL.")

    raw: dict[str, str] = {}
    for part in cookie_header.split(";"):
        if "=" not in part:
            continue
        k, v = part.split("=", 1)
        k = k.strip()
        v = v.strip()
        if k == "session-id" or k.startswith(("ubid-", "ubid_", "at-", "at_")):
            raw[k] = v

    return validate_cookies(normalize_cookies(raw))
