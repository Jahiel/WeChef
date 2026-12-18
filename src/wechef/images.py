import http.client
import ipaddress
import logging
import socket
import urllib.request
from typing import IO
from urllib.parse import urlsplit

logger = logging.getLogger(__name__)

USER_AGENT = "WeChef/1.0"
TIMEOUT_S = 15
MAX_URL_LENGTH = 2000


class ImageError(Exception):
    pass


def check_public_url(url: str) -> str:
    """Return the URL if it is https on a host that resolves to public addresses only.

    The server fetches it: a private address would reach the LAN or the VM itself.
    """
    url = url.strip()
    if len(url) > MAX_URL_LENGTH or not url.isprintable() or any(c in url for c in "\\ "):
        raise ImageError("lien invalide")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        raise ImageError("lien invalide") from None
    if parts.scheme != "https" or not parts.hostname or "@" in parts.netloc or port is not None:
        raise ImageError("lien https attendu (https://…)")
    try:
        infos = socket.getaddrinfo(parts.hostname, 443, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        raise ImageError("site introuvable") from None
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if not ip.is_global:
            raise ImageError("adresse non publique refusée")
    return url


class _PublicRedirects(urllib.request.HTTPRedirectHandler):
    """Follow a redirect only to a URL that passes `check_public_url`."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: http.client.HTTPMessage,
        newurl: str,
    ) -> urllib.request.Request | None:
        return super().redirect_request(req, fp, code, msg, headers, check_public_url(newurl))


class WebImages:
    """Image download by link, from public https hosts only."""

    def __init__(self) -> None:
        self._opener = urllib.request.build_opener(_PublicRedirects)

    def _get(self, url: str, max_bytes: int) -> bytes:
        # Callers pass a check_public_url result: https only.
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})  # noqa: S310
        # shortcut: TIMEOUT_S bounds each socket read, not the whole transfer; add a deadline
        # if slow hosts ever hold a worker thread too long.
        with self._opener.open(request, timeout=TIMEOUT_S) as response:
            return response.read(max_bytes + 1)

    def download(self, url: str, max_bytes: int) -> bytes:
        """The bytes at `url`; raise ImageError when unreachable or over `max_bytes`."""
        # shortcut: the host is resolved twice (check, then connect), so a DNS-rebinding host
        # could swap in a private address in between; pin the checked address if the app
        # ever has users who are not trusted (today: one owner behind basic auth).
        checked = check_public_url(url)
        try:
            data = self._get(checked, max_bytes)
        except (OSError, http.client.HTTPException, ValueError) as error:
            logger.info("image download failed: %s", type(error).__name__)
            raise ImageError("image injoignable, essayez un autre lien") from None
        if len(data) > max_bytes:
            raise ImageError(f"image trop lourde ({max_bytes // 2**20} Mo max)")
        return data
