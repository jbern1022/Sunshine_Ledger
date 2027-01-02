"""Store a source once. Nightly jobs used to add a row for every fetch of an unchanged
document; now a row is reused when what it is and what was fetched are the same.

`retrieved_at` stays the first fetch of that content; `last_seen_at` is the latest one.
Writers put a digest of the fetched content in `metadata_json["content_sha256"]`, so a
document that changes at the same address is a new source.
"""

from __future__ import annotations

import hashlib
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Source


def text_digest(value) -> str:
    """SHA-256 of a text, or of any JSON-able record with its keys in a fixed order."""
    text = value if isinstance(value, str) else json.dumps(value, sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def content_hash(source: Source) -> str:
    return text_digest([source.source_type, source.url, source.document_reference, source.publisher,
                        source.metadata_json or {}])


def add_or_reuse_source(db: Session, source: Source) -> Source:
    """Return the stored row for `source`, adding it only if nothing identical exists.
    Rows written before hashes existed have none and are never matched."""
    digest = content_hash(source)
    existing = db.execute(
        select(Source).where(Source.content_hash == digest).order_by(Source.retrieved_at).limit(1)
    ).scalars().first()
    if existing is not None:
        existing.last_seen_at = source.retrieved_at
        db.flush()
        return existing
    source.content_hash = digest
    db.add(source)
    db.flush()
    return source
