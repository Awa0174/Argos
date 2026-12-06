from __future__ import annotations

import json
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import UTC, date, datetime, time as wall_time, timedelta
from decimal import Decimal
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import uuid4

from .common import db_time, json_bytes, sha256, utc_now, utc_time, validate_record, wire_time
from .intelligence import classify, verify
from .storage import Database, one

FED_HOST = "www.federalreserve.gov"
FED_RSS = f"https://{FED_HOST}/feeds/press_monetary.xml"
FRED_OBSERVATIONS = "https://api.stlouisfed.org/fred/series/observations"
FED_PATH = re.compile(r"/newsevents/pressreleases/monetary\d{8}[a-z]\.htm", re.IGNORECASE)
SERIES_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
XML_DECLARATION = re.compile(rb"<!\s*(DOCTYPE|ENTITY)", re.IGNORECASE)
STATEMENT = re.compile(r"\bFOMC statement\b|\bfederal open market committee statement\b", re.IGNORECASE)
MAX_RESPONSE = 12 * 1024 * 1024
SOURCES = {
    "fed": ("Federal Reserve", "rss", FED_RSS, "Offizielle geldpolitische Pressemitteilungen."),
    "fred": ("FRED / ALFRED", "macro", FRED_OBSERVATIONS, "Datennutzung je Originalserie prüfen."),
}


class SourceError(ValueError):
    pass


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


@dataclass(frozen=True)
class Capture:
    url: str
    content: bytes | None
    captured_at: datetime
    error: str | None = None


def fetch(url: str, *, public_url: str | None = None) -> Capture:
    """Fetch one fixed provider endpoint. Public provenance omits credentials."""
    origin = public_url or url
    opener = build_opener(_NoRedirect())
    request = Request(url, headers={"User-Agent": "Oracle-Research/1.0", "Accept-Encoding": "identity"})
    reason = "Abruf fehlgeschlagen."
    for attempt in range(3):
        try:
            with opener.open(request, timeout=16) as response:
                body = response.read(MAX_RESPONSE + 1)
            if len(body) > MAX_RESPONSE:
                return Capture(origin, None, utc_now(), "Quellantwort ist zu groß.")
            if not body:
                return Capture(origin, None, utc_now(), "Die Quellantwort ist leer.")
            return Capture(origin, body, utc_now())
        except HTTPError as error:
            reason = f"Anbieter meldet HTTP {error.code}."
            error.close()
            if error.code not in {408, 429, 500, 502, 503, 504}:
                break
        except (URLError, TimeoutError, OSError):
            reason = "Netzwerkverbindung zur Quelle fehlgeschlagen."
        if attempt < 2:
            time.sleep(2**attempt)
    return Capture(origin, None, utc_now(), reason)


def official_release(link: str) -> str | None:
    try:
        url = urlsplit(link.strip())
    except ValueError:
        return None
    if url.scheme == "https" and url.netloc.lower() == FED_HOST and FED_PATH.fullmatch(url.path):
        return f"https://{FED_HOST}{url.path.lower()}"
    return None


class _Text(HTMLParser):
    def __init__(self, *, article_only: bool):
        super().__init__(convert_charrefs=True)
        self.article_only = article_only
        self.article_depth = 0
        self.in_paragraph = False
        self.ignored = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.ignored += 1
        if tag == "div":
            if self.article_depth or dict(attrs).get("id") == "article":
                self.article_depth += 1
        if tag == "p":
            self.in_paragraph = True
        if tag in {"p", "br", "li"}:
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag == "div" and self.article_depth:
            self.article_depth -= 1
        if tag == "p":
            self.in_paragraph = False
            self.parts.append(" ")
        if tag in {"script", "style"} and self.ignored:
            self.ignored -= 1

    def handle_data(self, data):
        if not self.ignored and (not self.article_only or (self.article_depth and self.in_paragraph)):
            self.parts.append(data)


def text_content(markup: str, *, article_only: bool = False) -> str:
    parser = _Text(article_only=article_only)
    parser.feed(markup)
    parser.close()
    return " ".join("".join(parser.parts).split())


def rss_items(payload: bytes) -> list[dict]:
    # The official feed is UTF-8. Reject alternative encodings and XML entities.
    decoded = payload.decode("utf-8-sig")
    if XML_DECLARATION.search(decoded.encode("utf-8")):
        raise SourceError("RSS mit DTD oder Entity-Deklaration wird abgewiesen.")
    root = ET.fromstring(decoded)
    channel = root.find("channel")
    if root.tag != "rss" or channel is None:
        raise SourceError("Die erwartete RSS-Struktur fehlt.")
    items = []
    seen = set()
    for index, item in enumerate(channel.findall("item"), 1):
        link = official_release(item.findtext("link", ""))
        title = text_content(item.findtext("title", ""))
        if not link or not title or link in seen:
            continue
        seen.add(link)
        published = None
        try:
            published = utc_time(parsedate_to_datetime(item.findtext("pubDate", "")))
        except (ValueError, TypeError, OverflowError):
            pass
        items.append({
            "url": link, "title": title[:1000], "body": text_content(item.findtext("description", "")),
            "published": published, "locator": f"/rss/channel/item[{index}]", "statement": bool(STATEMENT.search(title)),
        })
    return items


def _series_observations(payload: bytes) -> tuple[list[dict], int]:
    envelope = json.loads(payload)
    if not isinstance(envelope, dict) or type(envelope.get("count")) is not int or envelope["count"] < 0:
        raise SourceError("Ungültige FRED-Antwort.")
    observations = envelope.get("observations")
    if not isinstance(observations, list):
        raise SourceError("FRED-Beobachtungen fehlen.")
    parsed = []
    for index, observation in enumerate(observations):
        try:
            start = date.fromisoformat(observation["date"])
            vintage = date.fromisoformat(observation["realtime_start"])
            end = date.fromisoformat(observation["realtime_end"])
            value = observation["value"]
            if not isinstance(value, str) or (value != "." and not Decimal(value).is_finite()) or end < vintage:
                raise ValueError
            # With a date-only publisher timestamp, use the start of D+2 UTC.
            usable = datetime.combine(vintage + timedelta(days=2), wall_time(0), UTC)
        except (AttributeError, ArithmeticError, KeyError, TypeError, ValueError):
            raise SourceError(f"Unbrauchbare FRED-Beobachtung an Position {index}.") from None
        parsed.append({
            "period_start": start, "vintage_date": vintage, "provider_end_date": end if end != date.max else None,
            "value": None if value == "." else value, "available_at": usable, "locator": f"/observations/{index}",
        })
    return parsed, envelope["count"]


class Collector:
    def __init__(self, db: Database, transport=fetch):
        self.db = db
        self.transport = transport

    def _receipt(self, cursor, source: str, capture: Capture) -> tuple[str, str, bool]:
        name, kind, base_url, license_note = SOURCES[source]
        now = db_time(capture.captured_at)
        cursor.execute(
            "INSERT INTO sources (source_id,source_version,name,kind,base_url,license_note,recorded_at) "
            "VALUES (%s,1,%s,%s,%s,%s,%s) ON DUPLICATE KEY UPDATE source_id=source_id",
            (source, name, kind, base_url, license_note, now),
        )
        digest = self.db.blobs.put(capture.content) if capture.content is not None else None
        earlier = None
        if digest:
            blob = f"objects/{digest[:2]}/{digest}"
            cursor.execute(
                "INSERT INTO raw_payloads (payload_sha256,blob_path,byte_count) VALUES (%s,%s,%s) "
                "ON DUPLICATE KEY UPDATE payload_sha256=payload_sha256",
                (digest, blob, len(capture.content)),
            )
            if not capture.error:
                earlier = one(
                    cursor, "SELECT fetch_id FROM source_fetches WHERE source_id=%s AND request_url=%s AND payload_sha256=%s "
                    "AND status='ok' ORDER BY fetched_at,fetch_id LIMIT 1", (source, capture.url, digest),
                )
        identifier = "fetch-" + uuid4().hex
        status = "error" if capture.error else "unchanged" if earlier else "ok"
        cursor.execute(
            "INSERT INTO source_fetches (fetch_id,source_id,source_version,request_url,fetched_at,status,payload_sha256) "
            "VALUES (%s,%s,1,%s,%s,%s,%s)", (identifier, source, capture.url, now, status, digest),
        )
        if capture.error:
            cursor.execute(
                "INSERT INTO system_logs (recorded_at,component,level,message,correlation_id) VALUES (%s,%s,'warning',%s,%s)",
                (now, source, capture.error, identifier),
            )
        return identifier, earlier["fetch_id"] if earlier else identifier, status == "unchanged"

    def collect_fed(self) -> dict:
        feed = self.transport(FED_RSS)
        items = []
        if not feed.error:
            try:
                items = rss_items(feed.content)
                if not items:
                    raise SourceError("Der Feed enthält keine offiziellen Meldungen.")
            except (SourceError, ValueError, ET.ParseError, UnicodeError):
                feed = Capture(feed.url, feed.content, feed.captured_at, "Der geldpolitische RSS-Feed konnte nicht gelesen werden.")
        details = {}
        for item in (item for item in items if item["statement"]):
            detail = self.transport(item["url"])
            body = ""
            if not detail.error:
                try:
                    body = text_content(detail.content.decode("utf-8-sig"), article_only=True)
                except (UnicodeError, ValueError):
                    pass
                if not body:
                    detail = Capture(detail.url, detail.content, detail.captured_at, "Der Originaltext der Fed war nicht lesbar.")
            details[item["url"]] = detail, body
        return self.save_fed(feed, items, details)

    def save_fed(self, feed: Capture, items: list[dict], details: dict) -> dict:
        documents = 0
        events = 0
        with self.db.transaction(lock="source-fed") as cursor:
            _, feed_origin, _ = self._receipt(cursor, "fed", feed)
            if feed.error:
                return {"source": "fed", "status": "error", "reason": feed.error, "documents": 0, "events": 0}
            for item in items:
                attachment = None
                primary = feed_origin
                latest_at = feed.captured_at
                locator = item["locator"]
                body = item["body"]
                if item["url"] in details:
                    detail, original_text = details[item["url"]]
                    _, detail_origin, _ = self._receipt(cursor, "fed", detail)
                    if not detail.error:
                        primary, attachment = detail_origin, feed_origin
                        latest_at = max(latest_at, detail.captured_at)
                        locator, body = "html:#article p", original_text
                    elif not classify(item["title"], body):
                        # A missing original does not overwrite a previously collected release.
                        continue
                updated, extracted = self._store_document(cursor, item, body, primary, attachment, latest_at, locator)
                documents += updated
                events += extracted
        partial = any(detail.error for detail, _ in details.values())
        return {"source": "fed", "status": "partial" if partial else "ok", "documents": documents, "events": events}

    def _store_document(self, cursor, item, body, fetch_id, feed_attachment, captured_at, locator) -> tuple[int, int]:
        if len(body) > 250_000:
            raise SourceError("Der normalisierte Meldungstext überschreitet das Größenlimit.")
        title, external_id = item["title"], item["url"]
        published = item["published"]
        content_hash = sha256(json_bytes([title, body, wire_time(published) if published else None]))
        previous = one(
            cursor, "SELECT d.document_version,c.content_sha256 FROM raw_documents AS d JOIN document_contents AS c "
            "ON c.document_id=d.document_id WHERE d.source_id='fed' AND d.external_id_hash=UNHEX(SHA2(%s,256)) "
            "ORDER BY d.document_version DESC LIMIT 1", (external_id,),
        )
        if previous and previous["content_sha256"] == content_hash:
            return 0, 0
        version_num = previous["document_version"] + 1 if previous else 1
        doc_id = "doc-" + sha256(json_bytes([external_id, version_num]))
        available = max(published, captured_at) if published else captured_at
        now = max(utc_now(), captured_at)
        cursor.execute(
            "INSERT INTO raw_documents (document_id,source_id,fetch_id,external_id,document_version,payload_locator,"
            "original_url,publisher,published_at,first_seen_at,available_at,recorded_at,time_basis) "
            "VALUES (%s,'fed',%s,%s,%s,%s,%s,'Federal Reserve',%s,%s,%s,%s,'local_capture')",
            (doc_id, fetch_id, external_id, version_num, locator, external_id, db_time(published) if published else None,
             db_time(captured_at), db_time(available), db_time(now)),
        )
        cursor.execute(
            "INSERT INTO document_contents (document_id,content_sha256,title,body) VALUES (%s,%s,%s,%s)",
            (doc_id, content_hash, title, body),
        )
        if feed_attachment:
            cursor.execute("INSERT INTO document_attachments (document_id,fetch_id) VALUES (%s,%s)", (doc_id, feed_attachment))
        extracted = classify(title, body)
        event_id = "evt-" + sha256(external_id.encode())
        previous_event = one(cursor, "SELECT event_version,event_type FROM events WHERE event_id=%s ORDER BY event_version DESC LIMIT 1", (event_id,))
        if not extracted and not previous_event:
            return 1, 0
        event_version = previous_event["event_version"] + 1 if previous_event else 1
        evidence = {
            "document_id": doc_id, "claim_key": "decision", "stance": "supports" if extracted else "contradicts",
            "origin_group": "federal-reserve", "locator": locator,
        }
        verified = verify([{**evidence, "primary": True, "available_at": wire_time(available)}])
        record = {
            "record_type": "event", "contract_version": 1, "event_id": event_id, "event_version": event_version,
            "event_type": extracted["event_type"] if extracted else previous_event["event_type"],
            "title": extracted["title"] if extracted else title, "taxonomy_version": "fomc-v1",
            "available_at": wire_time(available), "processed_at": wire_time(now), "recorded_at": wire_time(now),
            "status": verified["status"] if extracted else "disputed",
            "attributes": {**(extracted["attributes"] if extracted else {}), "independent_confirmations": verified["independent_confirmations"]},
            "evidence": [evidence],
        }
        validate_record(record, "event")
        cursor.execute(
            "INSERT INTO events (event_id,event_version,taxonomy_version,event_type,title,available_at,"
            "processed_at,recorded_at,status,attributes_json) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (event_id, event_version, record["taxonomy_version"], record["event_type"], record["title"], db_time(available),
             db_time(now), db_time(now), record["status"], json_bytes(record["attributes"]).decode()),
        )
        cursor.execute(
            "INSERT INTO event_evidence (evidence_id,event_id,event_version,document_id,claim_key,stance,origin_group,locator) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
            ("ev-" + uuid4().hex, event_id, event_version, doc_id, evidence["claim_key"], evidence["stance"], evidence["origin_group"], locator),
        )
        return 1, 1

    def save_fred(self, series: str, capture: Capture) -> dict:
        observations = []
        total = 0
        if not capture.error:
            try:
                observations, total = _series_observations(capture.content)
            except (SourceError, ValueError, UnicodeError):
                capture = Capture(capture.url, capture.content, capture.captured_at, "Ungültige FRED-Beobachtungsantwort.")
        with self.db.transaction(lock="source-fred") as cursor:
            _, origin, repeated = self._receipt(cursor, "fred", capture)
            if capture.error:
                return {"status": "error", "series": series, "reason": capture.error, "received": 0, "total": 0}
            if not repeated:
                for row in observations:
                    observation_id = "obs-" + sha256(json_bytes([series, row["period_start"].isoformat()]))
                    cursor.execute(
                        "INSERT INTO economic_observations (observation_id,source_id,source_version,series_key,period_start,unit) "
                        "VALUES (%s,'fred',1,%s,%s,'provider_native') ON DUPLICATE KEY UPDATE observation_id=observation_id",
                        (observation_id, series, row["period_start"]),
                    )
                    cursor.execute(
                        "INSERT INTO data_vintages (vintage_id,observation_id,fetch_id,payload_locator,vintage_date,provider_end_date,"
                        "provider_value,available_at,recorded_at,time_basis) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,'alfred_day_safe')",
                        ("vin-" + uuid4().hex, observation_id, origin, row["locator"], row["vintage_date"], row["provider_end_date"],
                         row["value"], db_time(row["available_at"]), db_time(max(utc_now(), capture.captured_at))),
                    )
        return {"status": "unchanged" if repeated else "ok", "series": series, "received": len(observations), "total": total}

    def collect_fred(self, series: str, key: str, start: date, *, max_pages: int = 20) -> dict:
        if not SERIES_ID.fullmatch(series) or not re.fullmatch(r"[a-z0-9]{32}", key) or max_pages < 1:
            raise SourceError("FRED braucht eine gültige Serie, einen API-Key und mindestens eine Abrufseite.")
        received = 0
        for _ in range(max_pages):
            parameters = {
                "series_id": series, "observation_start": start.isoformat(), "realtime_start": "1776-07-04",
                "realtime_end": "9999-12-31", "output_type": 1, "file_type": "json", "limit": 2000, "offset": received,
            }
            public = FRED_OBSERVATIONS + "?" + urlencode(parameters)
            raw = self.transport(public + "&" + urlencode({"api_key": key}), public_url=public)
            page = self.save_fred(series, raw)
            received += page["received"]
            if page["status"] == "error" or received >= page["total"]:
                return {**page, "received": received}
            if not page["received"]:
                break
        return {"status": "partial", "series": series, "received": received, "reason": "FRED-Paginierung endete vor dem vollständigen Datenstand."}


def vintage_value(db: Database, series: str, period: date, available_at: datetime, recorded_at: datetime) -> dict | None:
    with db.transaction() as cursor:
        values = (series, period, db_time(available_at), db_time(recorded_at))
        constraints = (
            "FROM data_vintages AS d JOIN economic_observations AS o ON o.observation_id=d.observation_id "
            "WHERE o.source_id='fred' AND o.series_key=%s AND o.period_start=%s AND d.available_at<=%s AND d.recorded_at<=%s"
        )
        result = one(
            cursor,
            "SELECT d.provider_value,d.vintage_date,d.available_at,d.recorded_at,d.vintage_id " + constraints
            + " ORDER BY d.vintage_date DESC,d.recorded_at DESC,d.vintage_id DESC LIMIT 1",
            values,
        )
        if result and one(cursor, "SELECT 1 " + constraints
                          + " AND d.vintage_date=%s AND NOT (d.provider_value <=> %s) LIMIT 1",
                          (*values, result["vintage_date"], result["provider_value"])):
            raise SourceError("Die Quelle enthält widersprüchliche Werte für den gewählten Vintage-Tag.")
        return result
