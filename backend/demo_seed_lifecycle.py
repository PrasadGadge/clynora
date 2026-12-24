#!/usr/bin/env python3
"""
ClinBridge — isolated synthetic demo lifecycle seeder (Phase 1E).

Creates a FRESH, isolated SQLite database containing:
  - the standard Pune directory + demo user accounts (via db.init_db), and
  - a deterministic set of synthetic referrals positioned at different
    points of the referral lifecycle, all marked is_demo=1.

This script NEVER touches backend/clinbridge.db (the development database)
unless you explicitly pass --allow-dev-db. It is safe to re-run: it removes
only is_demo referrals owned by the demo accounts before reseeding, so it
cannot accumulate duplicates or touch real records.

Usage (from backend/):
    .venv/Scripts/python demo_seed_lifecycle.py --db demo_lifecycle.db
    .venv/Scripts/python demo_seed_lifecycle.py --db demo_lifecycle.db --reset

Then start the backend against the same database:
    $env:DATABASE_URL = "sqlite:///./demo_lifecycle.db"
    .venv/Scripts/python -m uvicorn app.main:app --port 8000

All patients, clinicians, and facilities are fictional seed data.
No external AI provider is called — scenarios come from the deterministic
catalog in app/services/demo_scenarios.py.
"""

import argparse
import os
import sys
from datetime import datetime, timedelta, timezone

# Resolve the target DB BEFORE importing app modules so every db.* call
# lands in the isolated file. db._db_path() reads DATABASE_URL lazily, but
# setting it here keeps the intent explicit and survives any future caching.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def _parse_args():
    parser = argparse.ArgumentParser(description="Seed an isolated ClinBridge demo database.")
    parser.add_argument("--db", required=True, help="Path to the demo SQLite file to create/seed (e.g. demo_lifecycle.db).")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Drop and recreate the target database file before seeding.",
    )
    parser.add_argument(
        "--allow-dev-db",
        action="store_true",
        help="Permit targeting backend/clinbridge.db. NOT recommended — the demo "
             "lifecycle referrals are synthetic but this is the real dev database.",
    )
    return parser.parse_args()


def main():
    args = _parse_args()

    db_path = os.path.abspath(args.db)
    dev_db_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "clinbridge.db"))
    if os.path.normcase(db_path) == os.path.normcase(dev_db_path) and not args.allow_dev_db:
        print(
            f"Refusing to seed the development database ({dev_db_path}).\n"
            "Pass a different --db path for an isolated demo database, or "
            "--allow-dev-db if you truly intend to modify clinbridge.db.",
            file=sys.stderr,
        )
        sys.exit(2)

    if args.reset and os.path.exists(db_path):
        os.unlink(db_path)
        print(f"Removed existing demo database: {db_path}")

    os.environ["DATABASE_URL"] = f"sqlite:///{db_path}"
    os.environ.setdefault("CLINBRIDGE_ENVIRONMENT", "test")

    from app import db  # noqa: E402  (imported after DATABASE_URL is set)
    from app.schemas.referral import ReferralRecord  # noqa: E402
    from app.rules.validator import validate_referral  # noqa: E402
    from app.services.demo_scenarios import get_scenario  # noqa: E402
    from app.services.handover import generate_handover  # noqa: E402
    from app.services.provenance import generate_evidence_v2  # noqa: E402
    from app.services.sbar_anchor import build_sbar_evidence  # noqa: E402
    from app.services.privacy import sanitize_referral_text  # noqa: E402
    from app.services.extraction_providers import build_run_telemetry  # noqa: E402

    db.init_db()

    # Controlled cleanup: only is_demo referrals owned by the four demo
    # accounts are removed, so re-runs are idempotent and real data is safe.
    demo_authors = ["admin", "dr.deshmukh", "dr.rao", "coordinator1"]
    removed = 0
    for author in demo_authors:
        removed += db.reset_demo_referrals(author)
    print(f"Cleared {removed} existing demo referral(s) owned by demo accounts.")

    base = datetime.now(timezone.utc) - timedelta(hours=6)

    # Each entry: (scenario_id, target status, assigned clinician/clinic or None,
    #             created_by, extra kwargs for the referral record)
    PLAN = [
        # 1. Complete referral, awaiting review — the live walkthrough start.
        ("clean-cardio", "created", None, "dr.deshmukh", {}),
        # 2. Missing clinical information — intake/validation findings demo.
        ("missing-info", "created", None, "dr.deshmukh", {}),
        # 3. Medication-allergy inconsistency — clinician-verification demo.
        ("med-allergy", "created", None, "dr.deshmukh", {}),
        # 4. Rejected referral awaiting revision — rejection/reopen path demo.
        ("demographic", "rejected", None, "dr.deshmukh",
         {"rejection_reason": "Conflicting age documentation — please reconcile patient age before resubmission."}),
        # 5. Unstructured/terse referral mid-flight, awaiting acknowledgement.
        ("messy-shorthand", "sent", ("DOC-PUN-08", "CLN-PUN-05"), "dr.deshmukh", {}),
        # 6. Assigned referral awaiting closure — receiving-side demo.
        ("pune-specialist", "acknowledged", ("DOC-PUN-08", "CLN-PUN-05"), "dr.deshmukh", {}),
    ]

    PATH_TO_STATUS = ["created", "reviewed", "approved", "sent", "acknowledged", "closed"]

    def _iso(dt):
        return dt.isoformat()

    seeded = []
    for i, (scenario_id, status, assignment, created_by, extra) in enumerate(PLAN):
        item = get_scenario(scenario_id)
        if item is None:
            raise SystemExit(f"Unknown demo scenario: {scenario_id}")
        scenario, extracted = item
        raw_text = scenario["raw_text"]

        visible = [r for r in db.list_all_referrals()]
        validation = validate_referral(raw_text, extracted, existing_referrals=visible)

        created_at = base + timedelta(minutes=10 * i)
        sanitization = sanitize_referral_text(raw_text)
        source_evidence = generate_evidence_v2(
            sanitization.sanitized_text,
            extracted,
            extraction_method="demo_scenario",
            raw_text_for_mask_check=raw_text,
        )
        sbar_text = generate_handover(extracted, validation)
        record = ReferralRecord(
            referral_id=f"DEMO-LC{i + 1:02d}-{scenario_id.upper()[:12]}",
            raw_text=raw_text,
            extracted=extracted,
            validation=validation,
            source_evidence=source_evidence,
            evidence_source_text=sanitization.sanitized_text,
            sbar=sbar_text,
            sbar_evidence=build_sbar_evidence(
                extracted, source_evidence, sbar_text, extraction_method="demo_scenario"
            ),
            status="created",
            created_at=_iso(created_at),
            created_by=created_by,
            intake_source="demo",
            ai_extraction_status="not_used",
            extraction_telemetry=build_run_telemetry(
                run_id=f"demo-seed-{scenario_id}",
                extraction_method="demo_scenario",
                provider=None,
                model=None,
                attempts=0,
                duration_ms=0.0,
                outcome="not_used",
            ),
            is_demo=True,
            clinic_id=assignment[1] if assignment else None,
            assigned_to=assignment[0] if assignment else None,
            rejection_reason=extra.get("rejection_reason"),
        )

        # Walk the record forward through the legal state machine, stamping
        # timestamps, so persisted data is indistinguishable from referrals
        # that reached this state through real workflow actions.
        events = [("referral_created", None, "created", "Deterministic synthetic demo intake")]
        if status == "rejected":
            events.append(("referral_rejected", "created", "rejected", record.rejection_reason))
        else:
            # Legal forward path up to and including the target status.
            path = PATH_TO_STATUS[1 : PATH_TO_STATUS.index(status) + 1]
            cursor = created_at
            previous = "created"
            for target in path:
                cursor += timedelta(minutes=5)
                if target == "sent":
                    record.sent_at = _iso(cursor)
                elif target == "acknowledged":
                    record.acknowledged_at = _iso(cursor)
                    record.acknowledged_by = "dr.rao"
                elif target == "closed":
                    record.closed_at = _iso(cursor)
                    record.closed_by = "dr.rao"
                events.append((f"referral_{target}", previous, target, None))
                previous = target

            # Assignment is recorded as its own audit event, positioned
            # before 'sent' in the trail (coordination precedes handover).
            if assignment:
                sent_idx = next((j for j, e in enumerate(events) if e[2] == "sent"), len(events))
                events.insert(sent_idx, ("assignment_changed", None, None, f"Assigned to {assignment[0]}"))

        record.status = status

        with db.get_connection() as conn:
            db.save_referral(record, connection=conn, sync_initial_assignment=False)
            db.save_referral_version(
                record.referral_id, record,
                actor_username=created_by,
                change_summary=f"Deterministic synthetic demo seed: {scenario_id}",
                connection=conn,
            )
            for event_type, old_status, new_status, summary in events:
                db.record_referral_event(
                    referral_id=record.referral_id,
                    event_type=event_type,
                    actor_username=created_by,
                    actor_role="referring_clinician",
                    old_status=old_status,
                    new_status=new_status,
                    change_summary=summary,
                    connection=conn,
                )
            if assignment:
                db.insert_referral_assignment(
                    record.referral_id,
                    target_clinic_id=assignment[1],
                    assigned_clinician_id=assignment[0],
                    assigned_by_user_id="coordinator1",
                    notes="Seeded demo assignment",
                    connection=conn,
                )

        seeded.append((record.referral_id, scenario["label"], status))

    print(f"\nSeeded {len(seeded)} synthetic lifecycle referrals into {db_path}:")
    for rid, label, status in seeded:
        print(f"  {rid:28s} {status:14s} {label}")
    print(
        "\nDemo accounts (password = CLINBRIDGE_DEMO_PASSWORD): "
        "admin / dr.deshmukh / dr.rao / coordinator1"
    )
    print("Start the backend with DATABASE_URL=sqlite:///" + os.path.basename(db_path))


if __name__ == "__main__":
    main()
