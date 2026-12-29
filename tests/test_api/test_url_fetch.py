"""Defensive SSRF and PDF validation tests for src.api.url_fetch."""

from __future__ import annotations

import socket

import httpx
import pytest

from src.api import url_fetch


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://example.com/a.pdf",
        "file:///etc/passwd",
        "ftp://example.com/a.pdf",
        "https://user:pass@example.com/a.pdf",
        "https://localhost/a.pdf",
        "https://metadata.google.internal/computeMetadata/v1/",
    ],
)
def test_refuses_bad_scheme_credentials_or_local_host(bad_url: str):
    with pytest.raises(url_fetch.UrlFetchError):
        url_fetch.fetch_public_pdf(bad_url)


@pytest.mark.parametrize(
    "ip",
    ["127.0.0.1", "10.0.0.5", "172.16.1.1", "192.168.1.10", "169.254.169.254", "::1"],
)
def test_refuses_dns_resolving_to_non_public_ip(monkeypatch, ip: str):
    family = socket.AF_INET6 if ":" in ip else socket.AF_INET
    monkeypatch.setattr(
        url_fetch.socket,
        "getaddrinfo",
        lambda *_a, **_kw: [(family, socket.SOCK_STREAM, 6, "", (ip, 443))],
    )
    with pytest.raises(url_fetch.UrlFetchError, match="non-public"):
        url_fetch.fetch_public_pdf("https://public-looking.example/doc.pdf")


def test_rejects_non_pdf_even_with_pdf_content_type(monkeypatch):
    monkeypatch.setattr(
        url_fetch.socket,
        "getaddrinfo",
        lambda *_a, **_kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))],
    )
    transport = httpx.MockTransport(
        lambda _req: httpx.Response(
            200, headers={"content-type": "application/pdf"}, content=b"NOT A PDF AT ALL"
        )
    )
    with httpx.Client(transport=transport, follow_redirects=False) as client:
        with pytest.raises(url_fetch.UrlFetchError, match="not a valid PDF"):
            url_fetch.fetch_public_pdf("https://example.com/fake.pdf", client=client)


def test_rejects_oversized_pdf(monkeypatch):
    monkeypatch.setattr(
        url_fetch.socket,
        "getaddrinfo",
        lambda *_a, **_kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))],
    )
    transport = httpx.MockTransport(
        lambda _req: httpx.Response(
            200, headers={"content-type": "application/pdf"}, content=b"%PDF-" + b"x" * 1024
        )
    )
    with httpx.Client(transport=transport, follow_redirects=False) as client:
        with pytest.raises(url_fetch.UrlFetchError, match="limit"):
            url_fetch.fetch_public_pdf("https://example.com/big.pdf", max_bytes=100, client=client)


def test_follows_html_page_to_pdf_link(monkeypatch):
    monkeypatch.setattr(
        url_fetch.socket,
        "getaddrinfo",
        lambda *_a, **_kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))],
    )

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith(".aspx"):
            return httpx.Response(
                200,
                headers={"content-type": "text/html"},
                content=b'<html><body><a href="https://docs.example.com/PDFs/circ.pdf">PDF</a></body></html>',
            )
        return httpx.Response(
            200, headers={"content-type": "application/pdf"}, content=b"%PDF-1.4\nhello"
        )

    with httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False) as client:
        got = url_fetch.fetch_public_pdf("https://example.com/page.aspx", client=client)
        assert got.data.startswith(b"%PDF-")
        assert got.source_page_url == "https://example.com/page.aspx"
        assert got.final_url == "https://docs.example.com/PDFs/circ.pdf"
        assert got.filename == "circ.pdf"


def test_rewrites_github_blob_pdf_url_to_raw(monkeypatch):
    monkeypatch.setattr(
        url_fetch.socket,
        "getaddrinfo",
        lambda *_a, **_kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("185.199.108.133", 443))],
    )
    seen: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(str(req.url))
        return httpx.Response(
            200, headers={"content-type": "application/pdf"}, content=b"%PDF-1.4\ncircular"
        )

    blob = "https://github.com/org/repo/blob/main/circulars/test.pdf?raw=1"
    with httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False) as client:
        got = url_fetch.fetch_public_pdf(blob, client=client)
    assert seen == ["https://raw.githubusercontent.com/org/repo/main/circulars/test.pdf"]
    assert got.final_url == seen[0]
    assert got.filename == "test.pdf"
    assert got.data.startswith(b"%PDF-")


@pytest.mark.parametrize(
    "url",
    [
        "http://github.com/org/repo/blob/main/a.pdf",
        "https://github.com/org/repo/blob/main/README.md",
        "https://user:pass@github.com/org/repo/blob/main/a.pdf",
        "https://example.com/org/repo/blob/main/a.pdf",
        "https://raw.githubusercontent.com/org/repo/main/a.pdf",
    ],
)
def test_non_github_blob_pdf_urls_not_rewritten(url: str):
    assert url_fetch._rewrite_github_blob_url(url) == url
