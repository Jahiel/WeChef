from http.client import HTTPMessage
from urllib.request import Request

import pytest

from wechef.images import (
    ImageError,
    WebImages,
    _PublicRedirects,
    check_public_url,
)
from wechef.media import check_image_bytes

PUBLIC = "https://8.8.8.8/photo.jpg"  # an IP literal resolves without the network
LIVE_IMAGE = (
    "https://upload.wikimedia.org/wikipedia/commons/4/47/PNG_transparency_demonstration_1.png"
)


def test_public_https_url_is_accepted():
    assert check_public_url(f"  {PUBLIC} ") == PUBLIC


@pytest.mark.parametrize(
    "url",
    [
        "http://8.8.8.8/photo.jpg",
        "file:///etc/passwd",
        "https://127.0.0.1/x.jpg",
        "https://localhost/x.jpg",
        "https://10.0.0.1/x.jpg",
        "https://192.168.0.1/x.jpg",
        "https://169.254.169.254/latest/meta-data/",
        "https://0.0.0.0/x.jpg",
        "https://[::1]/x.jpg",
        "https://[::ffff:127.0.0.1]/x.jpg",
        "https://8.8.8.8:8443/x.jpg",
        "https://user@8.8.8.8/x.jpg",
        "https://8.8.8.8\\@127.0.0.1/x.jpg",
        "https://",
        "https://[::1/x.jpg",
        "https://8.8.8.8/" + "a" * 2000,
    ],
)
def test_urls_the_server_must_not_fetch_are_refused(url):
    with pytest.raises(ImageError):
        check_public_url(url)


def test_redirect_to_a_private_address_is_refused():
    handler = _PublicRedirects()
    with pytest.raises(ImageError):
        handler.redirect_request(
            Request(PUBLIC), None, 302, "Found", HTTPMessage(), "https://127.0.0.1/x.jpg"
        )
    followed = handler.redirect_request(
        Request(PUBLIC), None, 302, "Found", HTTPMessage(), "https://8.8.4.4/y.jpg"
    )
    assert followed is not None and followed.full_url == "https://8.8.4.4/y.jpg"


@pytest.mark.live
def test_download_by_link():
    data = WebImages().download(LIVE_IMAGE, 10 * 2**20)
    assert check_image_bytes(data) in {"jpeg", "png", "webp"}
