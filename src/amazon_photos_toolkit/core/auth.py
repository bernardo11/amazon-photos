"""Authentication helpers for loading and validating Amazon Photos session cookies (12-Factor)."""

from __future__ import annotations

import logging
import os
import re
import stat
from pathlib import Path

from dotenv import dotenv_values

logger = logging.getLogger(__name__)
_HEADER_INJECTION_RE = re.compile(r"[\r\n\x00]")


class AuthError(RuntimeError):
    """Raised when required Amazon Photos session cookies are missing or invalid."""


def normalize_cookies(raw_cookies: dict[str, str]) -> dict[str, str]:
    """
    Clean and normalize session cookies.

    - Rejects keys or values containing CR/LF or null bytes (prevents HTTP header injection).
    - Preserves hyphenated cookies (ubid-main / at-main) AND adds underscore
      variants (ubid_main / at_main) so amazon_photos.determine_tld() works
      automatically across .com and regional (.es, .co.uk, .de, etc.) stores.
    """
    cookies: dict[str, str] = {}
    for k, v in raw_cookies.items():
        if not k or v is None:
            continue
        if _HEADER_INJECTION_RE.search(str(k)) or _HEADER_INJECTION_RE.search(str(v)):
            raise AuthError("Invalid control characters detected in cookie name or value.")
        key = k.strip()
        val = str(v).strip().strip('"').strip("'")
        if not val or val.startswith("COLA_AQUI") or val.startswith("PASTE_HERE"):
            continue
        cookies[key] = val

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
            missing.append("ubid-* (e.g. ubid-main or ubid-acbes)")
        if not has_at:
            missing.append("at-* (e.g. at-main or at-acbes)")
        raise AuthError(
            "Missing required cookies in environment / .env:\n  - " + "\n  - ".join(missing)
        )
    return cookies


def _warn_if_env_permissive(path: Path) -> None:
    """Warn on POSIX systems if .env is readable by group or others."""
    if os.name != "posix":
        return
    try:
        mode = path.stat().st_mode
        if mode & (stat.S_IRWXG | stat.S_IRWXO):
            logger.warning(
                "File %s has permissive permissions (%o); recommend `chmod 600 %s`.",
                path,
                stat.S_IMODE(mode),
                path,
            )
    except OSError:
        pass


def load_cookies(env_path: Path | str = ".env") -> dict[str, str]:
    """
    Load Amazon Photos cookies from process environment variables with `.env` fallback.

    OS environment variables always take precedence over `.env` entries (12-Factor Factor III).
    """
    path = Path(env_path)
    merged: dict[str, str] = {}

    if path.exists():
        _warn_if_env_permissive(path)
        raw = dotenv_values(path)
        merged.update({k: v for k, v in raw.items() if k and v is not None})

    for k, v in os.environ.items():
        kl = k.lower()
        if kl == "session-id" or kl.startswith(("ubid-", "ubid_", "at-", "at_")):
            merged[kl] = v

    if not merged:
        raise AuthError(
            f"No Amazon Photos cookies found in environment variables or {path.name}. "
            "Copy '.env.example' to '.env' or set session-id, ubid-*, and at-* in your environment."
        )

    return validate_cookies(normalize_cookies(merged))


def parse_curl_cookies(curl_command: str) -> dict[str, str]:
    """
    Extract Amazon Photos cookies from a browser 'Copy as cURL' snippet.

    Supports both `-H 'cookie: ...'` / `--header 'Cookie: ...'` and `-b '...'` / `--cookie '...'`.
    """
    cookie_header = ""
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
        raise AuthError("No cookie header found in the cURL snippet.")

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
