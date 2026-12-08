from datetime import UTC, datetime
from pathlib import Path
from textwrap import wrap

import httpx
import pymupdf
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from src.contracts.document import DocumentRecord
from src.contracts.enums import DocType, RelationKind
from src.contracts.errors import DocIntelError
from src.ingestion.config import IngestionSettings
from src.ingestion.feed import FeedItem, parse_item, poll_with_raw
from src.ingestion.fetch import find_pdf_url, get_with_retry, make_client
from src.ingestion.models import Base, DeadLetterRow, DocumentRow, IngestionRunRow
from src.ingestion.queue import claim, enqueue
from src.ingestion.relation import resolve
from src.ingestion.store import has_sha256, put_object, save_record
from src.ingestion.validate import applied_validation_gates, sha256, validate_pdf
from src.ingestion.watcher import _extract_pdf_text_and_title, ingest_manual_pdf, run_once

SAMPLE_RSS = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>Reserve Bank of India - Notifications</title>
    <item>
      <title>Pre-payment Charges on Loans - Directions</title>
      <link>https://rbi.org.in/Scripts/NotificationUser.aspx?Id=12800&amp;Mode=0</link>
      <description></description>
      <pubDate>Fri, 28 Nov 2025 10:00:00 GMT</pubDate>
    </item>
    <item>
      <title>Pre-payment Charges on Loans - Directions</title>
      <link>https://rbi.org.in/Scripts/NotificationUser.aspx?Id=12799&amp;Mode=0</link>
      <description>
        &lt;p&gt;RBI/DOR/2025-26/170&lt;/p&gt;
        &lt;p&gt;DOR.MCS.REC.No.89/01-01-032/2025-26&lt;/p&gt;
        &lt;p&gt;In supersession of RBI/2023-24/100, banks shall not levy
        pre-payment charges.&lt;/p&gt;
      </description>
      <pubDate>Thu, 27 Nov 2025 09:00:00 GMT</pubDate>
    </item>
  </channel>
</rss>
"""

FIXTURE_KVB = Path("tests/fixtures/track_a/pdfs/kvb_msme_policy.pdf")
FIXTURE_RBI = Path("tests/fixtures/track_a/pdfs/rbi_prepayment_charges.pdf")


def _make_pdf_bytes(size: int = 3072) -> bytes:
    header = b"%PDF-1.4\n1 0 obj <<>> endobj\n"
    return header + (b"0" * max(0, size - len(header)))


def _make_db(tmp_path: Path) -> Session:
    engine = create_engine(f"sqlite:///{tmp_path / 'ingestion.db'}")
    Base.metadata.create_all(engine)
    return Session(engine)


def test_parse_item_offline_extracts_circular_dept_id_and_empty_quirk() -> None:
    items, raw = poll_with_raw(xml_bytes=SAMPLE_RSS)
    assert raw == SAMPLE_RSS
    assert len(items) == 2

    newest, second = items[0], items[1]
    assert newest.empty_description_quirk is True
    assert newest.notification_id == "12800"
    assert second.empty_description_quirk is False
    assert second.circular_no == "RBI/DOR/2025-26/170"
    assert second.dept_code == "DOR"
    assert second.notification_id == "12799"
    assert parse_item({"title": "", "link": ""}) is None


def test_validate_pdf_gates_magic_bytes_size_and_untrusted_content_type() -> None:
    # 1. HTML error page saved with application/pdf header must still fail on magic bytes.
    with pytest.raises(DocIntelError) as exc_html:
        validate_pdf(b"<html><body>403 Incapsula</body></html>", content_type="application/pdf")
    assert exc_html.value.stage == "validate"

    # 2. Too small (< 2048 bytes) fails even if %PDF header is present.
    with pytest.raises(DocIntelError) as exc_small:
        validate_pdf(b"%PDF-1.4\nsmall", content_type="application/pdf")
    assert exc_small.value.stage == "validate"

    # 3. Valid %PDF >= 2048 bytes passes even with wrong content-type.
    valid_bytes = _make_pdf_bytes(2500)
    validate_pdf(valid_bytes, content_type="application/octet-stream")
    assert len(sha256(valid_bytes)) == 64


def test_find_pdf_url_and_retry_with_mock_transport() -> None:
    attempts = {"html": 0}
    pdf_payload = _make_pdf_bytes(4096)

    def _handler(request: httpx.Request) -> httpx.Response:
        if "NotificationUser.aspx" in str(request.url):
            attempts["html"] += 1
            if attempts["html"] == 1:
                return httpx.Response(503, text="temporary busy")
            html = (
                "<html><body>"
                "<a href='/upload/NotificationUser/PDFs/CIR170.PDF'>Download PDF</a>"
                "</body></html>"
            )
            return httpx.Response(200, text=html)
        if str(request.url).endswith("CIR170.PDF"):
            return httpx.Response(200, content=pdf_payload, headers={"content-type": "text/html"})
        return httpx.Response(404)

    transport = httpx.MockTransport(_handler)
    with make_client(user_agent="JatayuTest/1.0", delay_seconds=0.0, transport=transport) as client:
        pdf_url = find_pdf_url(
            client,
            "https://rbi.org.in/Scripts/NotificationUser.aspx?Id=12799&Mode=0",
            sleep_fn=lambda _s: None,
        )
        assert pdf_url == "https://rbi.org.in/upload/NotificationUser/PDFs/CIR170.PDF"
        resp = get_with_retry(client, pdf_url, sleep_fn=lambda _s: None)
        validate_pdf(resp.content, resp.headers.get("content-type", ""))


def test_relation_resolution_detects_superseding_amended_and_new() -> None:
    known = [
        DocumentRecord(
            document_id="RBI/2023-24/100",
            doc_type=DocType.CIRCULAR,
            circular_no="RBI/2023-24/100",
            dept_code="DOR",
            title="Prior Master Circular",
            issue_date=None,
            effective_date=None,
            source_url=None,
            pdf_sha256="aaa",
            storage_path="storage/old.pdf",
            relation=RelationKind.NEW,
            relates_to=[],
            page_count=10,
            ocr_page_count=0,
            is_scanned_doc=False,
            ingested_at=datetime.now(UTC),
        )
    ]

    sup_item = FeedItem(
        title="Directions 2025",
        link="https://rbi.org.in/n?Id=1",
        description_html="<p>Issued in supersession of RBI/2023-24/100.</p>",
        pub_date=None,
        circular_no="RBI/DOR/2025-26/170",
        dept_code="DOR",
        notification_id="1",
    )
    rel, targets = resolve(sup_item, known)
    assert rel is RelationKind.SUPERSEDING
    assert targets == ["RBI/2023-24/100"]

    amd_item = FeedItem(
        title="Amendment to Master Circular",
        link="https://rbi.org.in/n?Id=2",
        description_html="<p>This amends RBI/2023-24/100 paragraph 4.</p>",
        pub_date=None,
        circular_no="RBI/2025-26/171",
        dept_code="DOR",
        notification_id="2",
    )
    rel2, targets2 = resolve(amd_item, known)
    assert rel2 is RelationKind.AMENDED
    assert targets2 == ["RBI/2023-24/100"]

    new_item = FeedItem(
        title="Fresh Guidance",
        link="https://rbi.org.in/n?Id=3",
        description_html="<p>Standalone notification.</p>",
        pub_date=None,
        circular_no="RBI/2025-26/172",
        dept_code="DOR",
        notification_id="3",
    )
    rel3, targets3 = resolve(new_item, known)
    assert rel3 is RelationKind.NEW
    assert targets3 == []


def test_watcher_run_once_offline_dedups_stores_snapshots_and_dead_letters(tmp_path: Path) -> None:
    pdf_bytes = FIXTURE_KVB.read_bytes()

    def _handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("notifications_rss.xml"):
            return httpx.Response(200, content=SAMPLE_RSS)
        if "Id=12800" in url:
            # First item fails permanently -> retries then dead-letters without aborting run.
            return httpx.Response(500, text="server error")
        if "Id=12799" in url:
            return httpx.Response(
                200,
                text="<html><a href='/pdfs/170.pdf'>PDF</a></html>",
            )
        if url.endswith("/pdfs/170.pdf"):
            return httpx.Response(
                200, content=pdf_bytes, headers={"content-type": "application/pdf"}
            )
        return httpx.Response(404)

    settings = IngestionSettings(
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        storage_dir=tmp_path / "storage",
        request_delay_seconds=0.0,
    )
    transport = httpx.MockTransport(_handler)

    with _make_db(tmp_path) as session:
        summary = run_once(
            session=session,
            settings=settings,
            transport=transport,
            sleep_fn=lambda _s: None,
        )
        assert summary.found == 2
        assert summary.new == 1
        assert summary.failed == 1
        assert summary.status == "completed_with_errors"

        docs = session.scalars(select(DocumentRow)).all()
        assert len(docs) == 1
        assert docs[0].pdf_sha256 == sha256(pdf_bytes)
        assert Path(docs[0].rss_snapshot_path).is_file()
        assert Path(docs[0].page_html_path).is_file()
        assert Path(docs[0].storage_path).is_file()
        assert has_sha256(session, sha256(pdf_bytes)) is True

        dead = session.scalars(select(DeadLetterRow)).all()
        assert len(dead) == 1
        assert dead[0].attempts == settings.max_retries

        job = claim(session)
        assert job is not None
        assert job.document_id == docs[0].document_id
        assert claim(session) is None  # already claimed

        runs = session.scalars(select(IngestionRunRow)).all()
        assert len(runs) == 1
        assert runs[0].watermark_pubdate is not None


def test_manual_upload_works_offline_and_skips_duplicate_sha256(tmp_path: Path) -> None:
    storage_dir = tmp_path / "storage"
    with _make_db(tmp_path) as session:
        rec = ingest_manual_pdf(
            FIXTURE_RBI,
            DocType.CIRCULAR,
            session=session,
            storage_dir=storage_dir,
        )
        assert rec.pdf_sha256 == sha256(FIXTURE_RBI.read_bytes())
        assert Path(rec.storage_path).is_file()

        # Re-uploading identical bytes skips duplicate without creating a second job.
        rec_dup = ingest_manual_pdf(
            FIXTURE_RBI,
            DocType.CIRCULAR,
            session=session,
            storage_dir=storage_dir,
        )
        assert rec_dup.pdf_sha256 == rec.pdf_sha256
        docs = session.scalars(select(DocumentRow)).all()
        assert len(docs) == 1

        # Store put_object & enqueue helper sanity check.
        saved_path = put_object(storage_dir, "extra/test.bin", b"hello")
        assert saved_path.read_bytes() == b"hello"
        save_record(session, rec.model_copy(update={"document_id": "COPY-1", "pdf_sha256": "zzz"}))
        enq = enqueue(session, "COPY-1", str(saved_path), DocType.POLICY)
        assert enq.status == "pending"


def _write_pdf(path: Path, lines: list[str]) -> Path:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    y = 60
    for line in lines:
        for seg in wrap(line, width=75) or [""]:
            page.insert_text((50, y), seg, fontsize=11)
            y += 16
    # Add second page with harmless filler prose so realistic PDF size exceeds 2048-byte Gate 2.
    p2 = doc.new_page(width=595, height=842)
    for row in range(15):
        p2.insert_text(
            (50, 60 + row * 18),
            f"Paragraph {row + 1}: General compliance guidance and branch record keeping note.",
            fontsize=10,
        )
    doc.save(path)
    doc.close()
    return path


def test_relation_resolution_distinguishes_context_citations_and_unknown_empty_store() -> None:
    known = [
        DocumentRecord(
            document_id="MD-MSME-1234abcd",
            doc_type=DocType.CIRCULAR,
            circular_no="RBI/FIDD/2017-2018/56",
            dept_code="FIDD",
            title="Master Direction - Lending to Micro, Small & Medium Enterprises (MSME) Sector",
            issue_date=None,
            effective_date=None,
            source_url=None,
            pdf_sha256="abc",
            storage_path="storage/md.pdf",
            relation=RelationKind.NEW,
            relates_to=[],
            page_count=15,
            ocr_page_count=0,
            is_scanned_doc=False,
            ingested_at=datetime.now(UTC),
        )
    ]

    # Pure contextual "Please refer to ..." citation without amending language is not AMENDED.
    ctx_rel, ctx_targets = resolve(
        None,
        known,
        body_text=(
            "Policy Guidelines.\n"
            "As per RBI/FIDD/2017-2018/56 and please refer to our internal risk policy "
            "for background limits."
        ),
    )
    assert ctx_rel is RelationKind.NEW
    assert ctx_targets == []

    amend_body = (
        "Lending to Micro, Small & Medium Enterprises (MSME) Sector (Amendment) Directions, 2026\n"
        "Please refer to the Master Direction - Lending to Micro, Small & Medium Enterprises "
        "(MSME) Sector (Updated as on July 23, 2025) "
        "(hereinafter referred to as 'the Directions').\n"
        "2. The Amendment Directions modify the Directions as below:\n"
        "Paragraph 4.1 shall be substituted.\n"
    )
    # Against empty store -> must be UNKNOWN, never NEW.
    empty_rel, empty_targets = resolve(None, [], body_text=amend_body)
    assert empty_rel is RelationKind.UNKNOWN
    assert empty_targets == []

    # Against persisted store holding Master Direction -> resolves by title to AMENDED.
    hit_rel, hit_targets = resolve(None, known, body_text=amend_body)
    assert hit_rel is RelationKind.AMENDED
    assert hit_targets == ["MD-MSME-1234abcd"]


def test_ingest_multi_document_resolves_against_persisted_store_and_empty_store(
    tmp_path: Path,
) -> None:
    md_pdf = _write_pdf(
        tmp_path / "parent_md.pdf",
        [
            "RESERVE BANK OF INDIA",
            "RBI/FIDD/2017-2018/56",
            "Master Direction - Lending to Micro, Small & Medium Enterprises (MSME) Sector",
            "These Directions consolidate MSME credit instructions.",
        ],
    )
    amend_pdf = _write_pdf(
        tmp_path / "msme_amend.pdf",
        [
            "RESERVE BANK OF INDIA",
            "RBI/2025-26/206",
            "Lending to MSME Sector (Amendment) Directions, 2026",
            (
                "Please refer to the Master Direction - Lending to Micro, Small & Medium "
                "Enterprises (MSME) Sector (Updated as on July 23, 2025) "
                "(hereinafter referred to as 'the Directions')."
            ),
            "2. The Amendment Directions modify the Directions as below:",
        ],
    )
    policy_pdf = _write_pdf(
        tmp_path / "bank_policy.pdf",
        [
            "Bank MSME Credit Policy 2026",
            "This standalone internal policy sets branch turnaround standards.",
        ],
    )

    # Empty store run on amendment must yield UNKNOWN, not NEW.
    empty_engine = create_engine(f"sqlite:///{tmp_path / 'empty.db'}")
    Base.metadata.create_all(empty_engine)
    try:
        with Session(empty_engine) as s_empty:
            rec_empty = ingest_manual_pdf(
                amend_pdf,
                DocType.CIRCULAR,
                session=s_empty,
                storage_dir=tmp_path / "st_empty",
            )
            assert rec_empty.relation is RelationKind.UNKNOWN
            assert rec_empty.relates_to == []
    finally:
        empty_engine.dispose()

    # Multi-document sequential run must not return NEW for every document.
    multi_engine = create_engine(f"sqlite:///{tmp_path / 'multi.db'}")
    Base.metadata.create_all(multi_engine)
    try:
        with Session(multi_engine) as s_multi:
            r_policy = ingest_manual_pdf(
                policy_pdf,
                DocType.POLICY,
                session=s_multi,
                storage_dir=tmp_path / "st_multi",
            )
            r_md = ingest_manual_pdf(
                md_pdf,
                DocType.CIRCULAR,
                session=s_multi,
                storage_dir=tmp_path / "st_multi",
            )
            r_amd = ingest_manual_pdf(
                amend_pdf,
                DocType.CIRCULAR,
                session=s_multi,
                storage_dir=tmp_path / "st_multi",
            )
            multi_records = [r_policy, r_md, r_amd]
            assert any(r.relation is not RelationKind.NEW for r in multi_records)
            assert r_amd.relation is RelationKind.AMENDED
            assert r_amd.relates_to == [r_md.document_id]
    finally:
        multi_engine.dispose()


def test_a4_relation_resolver_never_matches_self_or_sibling_and_master_direction_is_new() -> None:
    md_doc = DocumentRecord(
        document_id="MD-PARENT-1111",
        doc_type=DocType.CIRCULAR,
        circular_no="RBI/FIDD/2017-2018/56",
        dept_code="FIDD",
        dept_ref="FIDD.MSME & NFS.12/06.02.31/2017-18",
        title="Master Direction - Lending to Micro, Small & Medium Enterprises (MSME) Sector",
        issue_date=None,
        effective_date=None,
        source_url=None,
        pdf_sha256="mdhash",
        storage_path="storage/md.pdf",
        relation=RelationKind.NEW,
        relates_to=[],
        page_count=15,
        ocr_page_count=0,
        is_scanned_doc=False,
        ingested_at=datetime.now(UTC),
    )
    sibling_scanned = DocumentRecord(
        document_id="AMD-SCANNED-9999",
        doc_type=DocType.CIRCULAR,
        circular_no="RBI/2025-26/206",
        dept_code="FIDD",
        dept_ref="FIDD.MSME & NFS.BC.No.12/06.02.31/2025-26",
        title=(
            "Lending to Micro, Small & Medium Enterprises (MSME) Sector "
            "(Amendment) Directions, 2026"
        ),
        issue_date=None,
        effective_date=None,
        source_url=None,
        pdf_sha256="scanhash",
        storage_path="storage/scan.pdf",
        relation=RelationKind.AMENDED,
        relates_to=["MD-PARENT-1111"],
        page_count=2,
        ocr_page_count=2,
        is_scanned_doc=True,
        ingested_at=datetime.now(UTC),
    )

    # 1. Amending document must never match another artifact carrying the same circular identifiers.
    amd_body = (
        "RESERVE BANK OF INDIA\n"
        "RBI/2025-26/206 FIDD.MSME & NFS.BC.No.12/06.02.31/2025-26 February 09, 2026\n"
        "Lending to Micro, Small & Medium Enterprises (MSME) Sector (Amendment) Directions, 2026\n"
        "Please refer to the Master Direction - Lending to Micro, Small & Medium Enterprises "
        "(MSME) Sector (Updated as on July 23, 2025) "
        "(hereinafter referred to as 'the Directions').\n"
        "2. The Amendment Directions modify the Directions as below:"
    )
    rel_both, targets_both = resolve(None, [sibling_scanned, md_doc], body_text=amd_body)
    assert rel_both is RelationKind.AMENDED
    assert targets_both == ["MD-PARENT-1111"]
    assert "AMD-SCANNED-9999" not in targets_both

    # Without MD in store, sibling scanned copy alone must not become the parent.
    rel_no_parent, targets_no_parent = resolve(None, [sibling_scanned], body_text=amd_body)
    assert rel_no_parent is RelationKind.UNKNOWN
    assert targets_no_parent == []

    # 2. Root Master Direction with self IDs, Updated banners, and context citations -> NEW.
    md_body = (
        "RESERVE BANK OF INDIA www.rbi.org.in RBI/FIDD/2017-2018/56 "
        "Master Direction FIDD.MSME & NFS.12/06.02.31/2017-18 July 24, 2017 "
        "(Updated as on February 09, 2026) "
        "Master Direction - Lending to Micro, Small & Medium Enterprises (MSME) Sector "
        "1.3 'Priority Sector' means the sectors specified in the "
        "Master Directions - Reserve Bank of India (Priority Sector Lending) Directions, 2025."
    )
    rel_md, targets_md = resolve(None, [md_doc], body_text=md_body, subject_record=md_doc)
    assert rel_md is RelationKind.NEW
    assert targets_md == []


def test_b3_validation_gates_distinguish_http_vs_local_manual_upload(
    caplog: pytest.LogCaptureFixture,
) -> None:
    payload = _make_pdf_bytes(2500)
    assert applied_validation_gates(has_http_content_type=False) == [
        "magic_bytes(%PDF)",
        "min_bytes(>=2048)",
        "sha256_unique",
    ]
    assert applied_validation_gates(has_http_content_type=True) == [
        "magic_bytes(%PDF)",
        "min_bytes(>=2048)",
        "content_type_logged",
        "sha256_unique",
    ]
    with caplog.at_level("INFO"):
        validate_pdf(payload, content_type=None)
    assert any("no HTTP Content-Type" in rec.message for rec in caplog.records)


def test_b4_layer1_extract_strips_running_headers_before_relation_resolution() -> None:
    body_text, title = _extract_pdf_text_and_title(FIXTURE_KVB.read_bytes())
    assert "Classification | PUBLIC" not in body_text
    assert "Page 1 of 25" not in body_text
    assert title == "MSME Credit and Framework for Revival & Rehabilitation of MSMEs Policy"
