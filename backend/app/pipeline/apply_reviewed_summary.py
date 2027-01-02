"""Replace a bill's "What it does" with text a person approved, and log the
correction publicly.

    python -m app.pipeline.apply_reviewed_summary --bill-id <uuid> --text-file new.txt \
        --explanation "why it changed" --decided-by <name>            # preview
    ... --apply                                                        # write

The claim is marked generated_by="manual_review", which the nightly pipeline
leaves alone. Flags on the claim stay attached: it is edited in place.
"""

from __future__ import annotations

import argparse
import uuid
from pathlib import Path

from sqlalchemy import select

from app.api.flags import record_correction
from app.db import SessionLocal
from app.models import Claim
from app.pipeline.summarize import REVIEWED_GENERATED_BY
from app.schemas.flag import CorrectionFields


def apply_reviewed_summary(db, *, bill_entity_id, text: str, explanation: str, decided_by: str, apply: bool) -> str:
    """Returns the text being replaced. Writes only when `apply` is true."""
    claim = db.execute(
        select(Claim).where(Claim.bill_entity_id == bill_entity_id, Claim.claim_type == "what_it_does")
    ).scalars().first()
    if claim is None:
        raise ValueError(f"No 'what it does' summary for bill {bill_entity_id}")
    before = claim.claim_text
    if not apply or before == text:
        return before

    record_correction(
        db, bill_entity_id=bill_entity_id, object_type="claim", object_id=claim.id,
        fields=CorrectionFields(
            change_type="correction", severity="material", explanation=explanation,
            prior_text=before, current_text=text, origin="sunshine_ledger_ai",
            was_reviewed=claim.generated_by == REVIEWED_GENERATED_BY,
        ),
        trigger="internal_review", flag_id=None, admin=decided_by,
    )
    claim.claim_text = text
    claim.generated_by = REVIEWED_GENERATED_BY
    claim.input_hash = None
    db.commit()
    return before


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--bill-id", required=True, type=uuid.UUID)
    parser.add_argument("--text-file", required=True, type=Path, help="'-' reads stdin")
    parser.add_argument("--explanation", required=True)
    parser.add_argument("--decided-by", required=True)
    parser.add_argument("--apply", action="store_true", help="write; without it, only preview")
    args = parser.parse_args()

    raw = open(0).read() if str(args.text_file) == "-" else args.text_file.read_text()
    text = raw.strip()
    if not text:
        parser.error("the replacement text is empty")
    with SessionLocal() as db:
        before = apply_reviewed_summary(
            db, bill_entity_id=args.bill_id, text=text, explanation=args.explanation,
            decided_by=args.decided_by, apply=args.apply,
        )
    print(f"BEFORE:\n{before}\n\nAFTER:\n{text}\n")
    print("Written, and listed on /corrections." if args.apply else "Preview only. Add --apply to write.")


if __name__ == "__main__":
    main()
