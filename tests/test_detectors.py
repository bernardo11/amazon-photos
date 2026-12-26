"""Unit tests for core auth and dedup module detectors (MD5, pHash + sharpness, videos)."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from amazon_photos_toolkit.core.auth import (
    AuthError,
    normalize_cookies,
    parse_curl_cookies,
    validate_cookies,
)
from amazon_photos_toolkit.modules.dedup.detectors import enrich_groups
from amazon_photos_toolkit.modules.dedup.detectors.exact import find_exact_duplicates
from amazon_photos_toolkit.modules.dedup.detectors.videos import find_video_duplicates
from amazon_photos_toolkit.modules.dedup.detectors.visual import (
    compute_sharpness,
    find_visual_duplicates,
)


def _make_patterned_image(path: Path, shift: int = 0, blur_radius: float = 0.0) -> Path:
    img = Image.new("RGB", (256, 256), color=(240, 240, 240))
    draw = ImageDraw.Draw(img)
    for x in range(0, 256, 32):
        for y in range(0, 256, 32):
            if ((x // 32) + (y // 32)) % 2 == 0:
                draw.rectangle([x + shift, y, x + 28 + shift, y + 28], fill=(20, 40, 120))
    draw.ellipse([60, 60, 196, 196], outline=(220, 40, 40), width=6)
    if blur_radius > 0:
        img = img.filter(ImageFilter.GaussianBlur(radius=blur_radius))
    img.save(path, format="JPEG", quality=92)
    return path


def _make_distinct_image(path: Path) -> Path:
    img = Image.new("RGB", (256, 256), color=(10, 10, 10))
    draw = ImageDraw.Draw(img)
    draw.polygon([(128, 10), (240, 240), (16, 240)], fill=(250, 230, 30))
    img.save(path, format="JPEG", quality=92)
    return path


def test_auth_cookie_normalization_and_curl(tmp_path: Path, monkeypatch) -> None:
    from amazon_photos_toolkit.core.auth import load_cookies

    norm = normalize_cookies(
        {"session-id": "123", "ubid-main": "u1", "at-main": "a1"}
    )
    validated = validate_cookies(norm)
    assert validated["ubid-main"] == "u1"
    assert validated["ubid_main"] == "u1"
    assert validated["at-main"] == "a1"
    assert validated["at_main"] == "a1"

    curl = "curl 'https://www.amazon.es/photos' -H 'cookie: session-id=999; ubid-acbes=ub; at-acbes=at; other=x'"
    parsed = parse_curl_cookies(curl)
    assert parsed["session-id"] == "999"
    assert parsed["ubid-acbes"] == "ub"
    assert parsed["at-acbes"] == "at"
    assert "other" not in parsed

    # 12-Factor: os.environ works without a .env file and overrides .env entries
    monkeypatch.setenv("session-id", "env-sess")
    monkeypatch.setenv("ubid-main", "env-ubid")
    monkeypatch.setenv("at-main", "env-at")
    env_cookies = load_cookies(tmp_path / "nonexistent.env")
    assert env_cookies["session-id"] == "env-sess"
    assert env_cookies["ubid_main"] == "env-ubid"

    # CRLF / null-byte injection rejected
    try:
        normalize_cookies({"session-id": "123\r\nX-Evil: 1", "ubid-main": "u1", "at-main": "a1"})
        assert False, "Expected AuthError on CRLF cookie"
    except AuthError:
        pass

    try:
        validate_cookies({"session-id": "123"})
        assert False, "Expected AuthError"
    except AuthError:
        pass


def test_exact_md5_detection() -> None:
    nodes = [
        {"node_id": "n1", "name": "IMG_001.JPG", "media_type": "photo", "md5": "abc123", "size": 5000, "created_date": "2026-01-01", "capture_day": "2026-01-01"},
        {"node_id": "n2", "name": "IMG_001_copy.JPG", "media_type": "photo", "md5": "abc123", "size": 5000, "created_date": "2026-01-02", "capture_day": "2026-01-01"},
        {"node_id": "n3", "name": "COLLISION_DIFF_SIZE.JPG", "media_type": "photo", "md5": "abc123", "size": 9999, "created_date": "2026-01-03", "capture_day": "2026-01-01"},
        {"node_id": "n4", "name": "UNIQUE.JPG", "media_type": "photo", "md5": "zzz999", "size": 3000, "created_date": "2026-01-01", "capture_day": "2026-01-01"},
    ]
    groups, exact_ids = find_exact_duplicates(nodes)
    assert len(groups) == 1
    assert exact_ids == {"n1", "n2"}
    assert groups[0]["items"][0]["node_id"] == "n1"
    assert groups[0]["items"][0]["suggested_remove"] is False
    assert groups[0]["items"][1]["node_id"] == "n2"
    assert groups[0]["items"][1]["suggested_remove"] is True


def test_visual_phash_and_sharpness(tmp_path: Path) -> None:
    thumb_dir = tmp_path / "thumbnails"
    thumb_dir.mkdir()

    sharp_path = _make_patterned_image(thumb_dir / "sharp.jpg", blur_radius=0.0)
    blur_path = _make_patterned_image(thumb_dir / "blurry.jpg", blur_radius=2.5)
    _make_distinct_image(thumb_dir / "other.jpg")

    with Image.open(sharp_path) as s_img, Image.open(blur_path) as b_img:
        assert compute_sharpness(s_img) > compute_sharpness(b_img) * 2.0

    nodes = [
        {"node_id": "sharp", "name": "IMG_A.HEIC", "media_type": "photo", "md5": "m1", "size": 4000, "width": 1000, "height": 1000, "capture_day": "2026-05-10", "capture_date": "2026-05-10 12:00:00"},
        {"node_id": "blurry", "name": "IMG_B.JPG", "media_type": "photo", "md5": "m2", "size": 3000, "width": 1000, "height": 1000, "capture_day": "2026-05-10", "capture_date": "2026-05-10 12:00:01"},
        {"node_id": "other", "name": "IMG_C.JPG", "media_type": "photo", "md5": "m3", "size": 2500, "width": 1000, "height": 1000, "capture_day": "2026-05-10", "capture_date": "2026-05-10 12:05:00"},
    ]

    groups, updates = find_visual_duplicates(nodes, thumb_dir=thumb_dir, phash_threshold=8)
    assert len(updates) == 3
    assert len(groups) == 1
    enriched = enrich_groups(groups)
    items = enriched[0]["items"]
    assert len(items) == 2
    assert items[0]["node_id"] == "sharp"
    assert items[0]["is_sharpest"] is True
    assert items[1]["node_id"] == "blurry"
    assert items[1]["suggested_remove"] is True


def test_video_duplicates() -> None:
    nodes = [
        {"node_id": "v1", "name": "VID_1.MP4", "media_type": "video", "md5": "vmd5", "size": 10_000_000, "duration": 12.0, "capture_day": "2026-06-01", "created_date": "2026-06-01"},
        {"node_id": "v2", "name": "VID_1_copy.MP4", "media_type": "video", "md5": "vmd5", "size": 10_000_000, "duration": 12.0, "capture_day": "2026-06-01", "created_date": "2026-06-02"},
        {"node_id": "v3", "name": "CLIP_A.MOV", "media_type": "video", "md5": "x1", "size": 20_000_000, "duration": 30.0, "width": 1920, "height": 1080, "capture_day": "2026-06-02"},
        {"node_id": "v4", "name": "CLIP_B.MP4", "media_type": "video", "md5": "x2", "size": 19_500_000, "duration": 30.5, "width": 1920, "height": 1080, "capture_day": "2026-06-02"},
    ]
    groups = find_video_duplicates(nodes)
    assert len(groups) == 2
    ids_per_group = [{it["node_id"] for it in g["items"]} for g in groups]
    assert {"v1", "v2"} in ids_per_group
    assert {"v3", "v4"} in ids_per_group
