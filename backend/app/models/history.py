"""Earlier wording of claims and bill text.

Written by database triggers, not application code, so no writer can skip it: the nightly summarizer, manual
scripts and cascading deletes all pass through. Rows have no foreign keys because they must outlive what they
copy. Internal only: nothing serves them.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DDL, BigInteger, DateTime, String, Text, event, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class ClaimHistory(Base):
    __tablename__ = "claim_history"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    claim_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    bill_entity_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    claim_type: Mapped[str] = mapped_column(String(50), nullable=False)
    claim_text: Mapped[str] = mapped_column(Text, nullable=False)
    generated_by: Mapped[str] = mapped_column(String(100), nullable=False)
    operation: Mapped[str] = mapped_column(String(10), nullable=False)
    replaced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class BillTextHistory(Base):
    __tablename__ = "bill_text_history"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    bill_entity_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    full_text: Mapped[str] = mapped_column(Text, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    replaced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


TRIGGERS = """
CREATE OR REPLACE FUNCTION keep_claim_history() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'UPDATE' AND OLD.claim_text IS NOT DISTINCT FROM NEW.claim_text THEN
    RETURN NEW;
  END IF;
  INSERT INTO claim_history (claim_id, bill_entity_id, claim_type, claim_text, generated_by, operation)
  VALUES (OLD.id, OLD.bill_entity_id, OLD.claim_type, OLD.claim_text, OLD.generated_by, lower(TG_OP));
  RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
END $$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION keep_bill_text_history() RETURNS trigger AS $$
DECLARE digest text;
BEGIN
  IF OLD.full_text IS NULL OR OLD.full_text = '' THEN
    RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
  END IF;
  IF TG_OP = 'UPDATE' AND OLD.full_text IS NOT DISTINCT FROM NEW.full_text THEN
    RETURN NEW;
  END IF;
  digest := encode(sha256(convert_to(OLD.full_text, 'UTF8')), 'hex');
  INSERT INTO bill_text_history (bill_entity_id, full_text, sha256)
  SELECT OLD.entity_id, OLD.full_text, digest
  WHERE NOT EXISTS (SELECT 1 FROM bill_text_history h WHERE h.bill_entity_id = OLD.entity_id AND h.sha256 = digest);
  RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
END $$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS claims_keep_history ON claims;
CREATE TRIGGER claims_keep_history BEFORE UPDATE OR DELETE ON claims
  FOR EACH ROW EXECUTE FUNCTION keep_claim_history();
DROP TRIGGER IF EXISTS bills_keep_text_history ON bills;
CREATE TRIGGER bills_keep_text_history BEFORE UPDATE OF full_text OR DELETE ON bills
  FOR EACH ROW EXECUTE FUNCTION keep_bill_text_history();
"""

# Tests build the schema with create_all; production gets the same SQL from the migration.
event.listen(Base.metadata, "after_create", DDL(TRIGGERS))
