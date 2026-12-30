import pytest

from jota.links import LinkError, parse_link


@pytest.mark.parametrize("url,expected", [
    ("https://www.instagram.com/reel/Cabc12345/?igsh=zzz", ("instagram", "Cabc12345")),
    ("instagram.com/someone/reel/Cabc12345", ("instagram", "Cabc12345")),
    ("https://www.instagram.com/p/Cabc12345/", ("instagram", "Cabc12345")),
    ("https://youtu.be/dQw4w9WgXcQ?t=3", ("youtube", "dQw4w9WgXcQ")),
    ("https://www.youtube.com/shorts/dQw4w9WgXcQ", ("youtube", "dQw4w9WgXcQ")),
    ("https://m.youtube.com/watch?v=dQw4w9WgXcQ&feature=share", ("youtube", "dQw4w9WgXcQ")),
])
def test_accepts_and_collapses_alternates(url, expected):
    r = parse_link(url)
    assert (r.platform, r.content_id) == expected


@pytest.mark.parametrize("url", [
    "https://evil.com/reel/Cabc12345",
    "https://instagram.com.evil.com/reel/Cabc12345",
    "https://evil.com/?u=https://instagram.com/reel/Cabc12345",
    "https://user@instagram.com/reel/Cabc12345",
    "https://youtube.com/watch?v=short",
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ%0A",
    "https://www.instagram.com/reel/bad id/",
    "javascript:alert(1)",
    "ftp://youtube.com/watch?v=dQw4w9WgXcQ",
    "",
    "https://www.instagram.com/",
])
def test_rejects_wrong_hosts_and_malformed_ids(url):
    with pytest.raises(LinkError):
        parse_link(url)


def test_canonical_url_is_built_not_echoed():
    r = parse_link("https://www.instagram.com/reel/Cabc12345/?utm=<script>")
    assert r.canonical_url == "https://www.instagram.com/reel/Cabc12345/"
