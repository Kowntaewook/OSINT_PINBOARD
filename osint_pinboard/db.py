from __future__ import annotations

import hashlib
import json
import math
import os
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import urlsplit

from PIL import Image, ImageOps

from .subjects import normalize
from .solar import capture_instant, compare_shadow


MAX_CASE_NOTES = 20000
DB_SCHEMA_VERSION = 2


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def new_id() -> str:
    return uuid.uuid4().hex


def decode(row: sqlite3.Row | None, *json_fields: str) -> dict[str, Any] | None:
    if row is None:
        return None
    item = dict(row)
    for name in json_fields:
        item[name] = json.loads(item[name] or "{}")
    return item


def decode_location(db: sqlite3.Connection, row: sqlite3.Row | None) -> dict[str, Any] | None:
    location = decode(row, "evidence")
    if location:
        clue_id = location["evidence"].get("visual_clue_id")
        if isinstance(clue_id, str):
            source = db.execute("SELECT review_status FROM visual_clues WHERE id=? AND photo_id=?",
                                (clue_id, location["photo_id"])).fetchone()
            location["source_visual_clue_review_status"] = source["review_status"] if source else "missing"
        search_location_id = location["evidence"].get("search_location_id")
        if location["method"] == "street_reference" and isinstance(search_location_id, str):
            source = db.execute("SELECT review_status FROM locations WHERE id=? AND photo_id=?",
                                (search_location_id, location["photo_id"])).fetchone()
            location["source_location_review_status"] = source["review_status"] if source else "missing"
    return location


class Store:
    """SQLite persistence shared by CLI and API. All writes are serialized."""

    def __init__(self, root: Path):
        self.root = Path(root).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.root.chmod(0o700)
        self.uploads = self.root / "uploads"
        self.uploads.mkdir(exist_ok=True, mode=0o700)
        self.uploads.chmod(0o700)
        self.lock = threading.RLock()
        database = self.root / "pinboard.sqlite3"
        self.conn = sqlite3.connect(database, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        with self.lock:
            self.conn.execute("PRAGMA foreign_keys=ON")
            schema_version = self.conn.execute("PRAGMA user_version").fetchone()[0]
            if schema_version > DB_SCHEMA_VERSION:
                self.conn.close()
                raise RuntimeError(f"Database schema {schema_version} is newer than this application ({DB_SCHEMA_VERSION})")
            self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS cases (
                    id TEXT PRIMARY KEY, title TEXT NOT NULL, notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS entities (
                    id TEXT PRIMARY KEY, case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
                    type TEXT NOT NULL, value TEXT NOT NULL, normalized_value TEXT NOT NULL,
                    label TEXT NOT NULL, attributes TEXT NOT NULL DEFAULT '{}',
                    review_status TEXT NOT NULL DEFAULT 'unreviewed', created_at TEXT NOT NULL,
                    UNIQUE(case_id, type, normalized_value)
                );
                CREATE INDEX IF NOT EXISTS entities_case ON entities(case_id);
                CREATE TABLE IF NOT EXISTS observations (
                    id TEXT PRIMARY KEY, case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
                    entity_id TEXT NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
                    source TEXT NOT NULL, source_url TEXT, claim TEXT NOT NULL,
                    data TEXT NOT NULL DEFAULT '{}', captured_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS observations_entity ON observations(entity_id);
                CREATE TABLE IF NOT EXISTS links (
                    id TEXT PRIMARY KEY, case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
                    source_id TEXT NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
                    target_id TEXT NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
                    relation TEXT NOT NULL, created_at TEXT NOT NULL,
                    UNIQUE(case_id, source_id, target_id, relation)
                );
                CREATE TABLE IF NOT EXISTS photos (
                    id TEXT PRIMARY KEY, case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
                    entity_id TEXT NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
                    original_name TEXT NOT NULL, stored_name TEXT NOT NULL, mime TEXT NOT NULL,
                    size INTEGER NOT NULL, sha256 TEXT NOT NULL, metadata TEXT NOT NULL DEFAULT '{}',
                    ocr_text TEXT NOT NULL DEFAULT '', ocr_status TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL, UNIQUE(case_id, sha256)
                );
                CREATE TABLE IF NOT EXISTS videos (
                    id TEXT PRIMARY KEY, case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
                    entity_id TEXT NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
                    original_name TEXT NOT NULL, stored_name TEXT NOT NULL, mime TEXT NOT NULL,
                    size INTEGER NOT NULL, sha256 TEXT NOT NULL, metadata TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL, UNIQUE(case_id, sha256)
                );
                CREATE TABLE IF NOT EXISTS video_frames (
                    video_id TEXT NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
                    photo_id TEXT NOT NULL REFERENCES photos(id) ON DELETE CASCADE,
                    ordinal INTEGER NOT NULL, offset_seconds REAL NOT NULL,
                    PRIMARY KEY(video_id, ordinal)
                );
                CREATE INDEX IF NOT EXISTS video_frames_photo ON video_frames(photo_id);
                CREATE TABLE IF NOT EXISTS locations (
                    id TEXT PRIMARY KEY, photo_id TEXT NOT NULL REFERENCES photos(id) ON DELETE CASCADE,
                    latitude REAL NOT NULL, longitude REAL NOT NULL, label TEXT NOT NULL DEFAULT '',
                    method TEXT NOT NULL, score REAL, evidence TEXT NOT NULL DEFAULT '{}',
                    review_status TEXT NOT NULL DEFAULT 'unreviewed', created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS locations_photo ON locations(photo_id);
                CREATE TABLE IF NOT EXISTS visual_clues (
                    id TEXT PRIMARY KEY, photo_id TEXT NOT NULL REFERENCES photos(id) ON DELETE CASCADE,
                    kind TEXT NOT NULL, label TEXT NOT NULL, bbox TEXT NOT NULL,
                    evidence TEXT NOT NULL DEFAULT '{}', fingerprint TEXT NOT NULL,
                    review_status TEXT NOT NULL DEFAULT 'unreviewed', created_at TEXT NOT NULL,
                    UNIQUE(photo_id, fingerprint)
                );
                CREATE INDEX IF NOT EXISTS visual_clues_photo ON visual_clues(photo_id);
                CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY, case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
                    subject_id TEXT REFERENCES entities(id) ON DELETE SET NULL,
                    provider TEXT NOT NULL, status TEXT NOT NULL, message TEXT NOT NULL,
                    started_at TEXT NOT NULL, finished_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS runs_case ON runs(case_id);
                CREATE TABLE IF NOT EXISTS account_checks (
                    id TEXT PRIMARY KEY, case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
                    subject_id TEXT NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
                    batch_id TEXT NOT NULL, handle TEXT NOT NULL, site TEXT NOT NULL,
                    status TEXT NOT NULL, profile_url TEXT, http_status INTEGER,
                    reason TEXT NOT NULL, checked_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS account_checks_case ON account_checks(case_id, checked_at);
                CREATE TABLE IF NOT EXISTS person_records (
                    id TEXT PRIMARY KEY, case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
                    display_name TEXT NOT NULL, normalized_name TEXT NOT NULL,
                    distinguishing_details TEXT NOT NULL, notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS person_records_case ON person_records(case_id);
                CREATE TABLE IF NOT EXISTS profile_matches (
                    id TEXT PRIMARY KEY,
                    person_id TEXT NOT NULL REFERENCES person_records(id) ON DELETE CASCADE,
                    profile_id TEXT NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
                    review_status TEXT NOT NULL DEFAULT 'unreviewed',
                    evidence TEXT NOT NULL, source_url TEXT,
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                    UNIQUE(person_id, profile_id)
                );
                CREATE INDEX IF NOT EXISTS profile_matches_person ON profile_matches(person_id);
                CREATE TABLE IF NOT EXISTS relationship_claims (
                    id TEXT PRIMARY KEY, case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
                    source_person_id TEXT NOT NULL REFERENCES person_records(id) ON DELETE CASCADE,
                    target_person_id TEXT REFERENCES person_records(id) ON DELETE CASCADE,
                    target_entity_id TEXT REFERENCES entities(id) ON DELETE CASCADE,
                    relation TEXT NOT NULL, source_excerpt TEXT NOT NULL, source_url TEXT NOT NULL,
                    source_date TEXT, review_status TEXT NOT NULL DEFAULT 'unreviewed',
                    captured_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                    source_suggestion_id TEXT REFERENCES social_suggestions(id) ON DELETE SET NULL,
                    source_account_did TEXT, source_account_handle TEXT,
                    account_identity_evidence TEXT,
                    CHECK ((target_person_id IS NULL) != (target_entity_id IS NULL))
                );
                CREATE INDEX IF NOT EXISTS relationship_claims_case ON relationship_claims(case_id);
                CREATE TABLE IF NOT EXISTS social_suggestions (
                    id TEXT PRIMARY KEY, case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
                    provider TEXT NOT NULL, account_handle TEXT NOT NULL, account_did TEXT NOT NULL,
                    post_uri TEXT NOT NULL, post_url TEXT NOT NULL, query_term TEXT NOT NULL,
                    excerpt TEXT NOT NULL, language_hint TEXT NOT NULL,
                    published_at TEXT, captured_at TEXT NOT NULL,
                    review_status TEXT NOT NULL DEFAULT 'unreviewed',
                    UNIQUE(case_id, post_uri, query_term)
                );
                CREATE INDEX IF NOT EXISTS social_suggestions_case ON social_suggestions(case_id);
                CREATE TABLE IF NOT EXISTS solar_checks (
                    id TEXT PRIMARY KEY, photo_id TEXT NOT NULL REFERENCES photos(id) ON DELETE CASCADE,
                    captured_at TEXT NOT NULL, capture_time_source TEXT NOT NULL,
                    time_uncertainty_minutes INTEGER NOT NULL,
                    object_height REAL NOT NULL, shadow_length REAL NOT NULL,
                    shadow_azimuth_deg REAL, direction_source TEXT,
                    tolerance_deg REAL NOT NULL, results TEXT NOT NULL,
                    created_at TEXT NOT NULL, annotation TEXT NOT NULL DEFAULT '{}'
                );
                CREATE INDEX IF NOT EXISTS solar_checks_photo ON solar_checks(photo_id);
                """
            )
            photo_columns = {row["name"] for row in self.conn.execute("PRAGMA table_info(photos)")}
            if "display_name" not in photo_columns:
                self.conn.execute("ALTER TABLE photos ADD COLUMN display_name TEXT NOT NULL DEFAULT ''")
            if "notes" not in photo_columns:
                self.conn.execute("ALTER TABLE photos ADD COLUMN notes TEXT NOT NULL DEFAULT ''")
            solar_columns = {row["name"] for row in self.conn.execute("PRAGMA table_info(solar_checks)")}
            if "annotation" not in solar_columns:
                self.conn.execute("ALTER TABLE solar_checks ADD COLUMN annotation TEXT NOT NULL DEFAULT '{}'")
            claim_columns = {row["name"] for row in self.conn.execute("PRAGMA table_info(relationship_claims)")}
            for column, definition in (
                ("source_suggestion_id", "TEXT REFERENCES social_suggestions(id) ON DELETE SET NULL"),
                ("source_account_did", "TEXT"), ("source_account_handle", "TEXT"),
                ("account_identity_evidence", "TEXT"),
            ):
                if column not in claim_columns:
                    self.conn.execute(f"ALTER TABLE relationship_claims ADD COLUMN {column} {definition}")
            self.conn.execute(f"PRAGMA user_version={DB_SCHEMA_VERSION}")
            self.conn.commit()
            for path in (database, Path(f"{database}-wal"), Path(f"{database}-shm")):
                if path.exists():
                    os.chmod(path, 0o600)

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self.lock:
            try:
                yield self.conn
                self.conn.commit()
            except BaseException:
                self.conn.rollback()
                raise

    def close(self) -> None:
        with self.lock:
            self.conn.close()

    def create_case(self, title: str, notes: str = "") -> dict[str, Any]:
        title = title.strip()
        if not title or len(title) > 160:
            raise ValueError("Case title must be 1–160 characters")
        if len(notes) > MAX_CASE_NOTES:
            raise ValueError(f"Case notes must be at most {MAX_CASE_NOTES} characters")
        case_id, timestamp = new_id(), now()
        with self.transaction() as db:
            db.execute("INSERT INTO cases VALUES (?,?,?,?,?)", (case_id, title, notes, timestamp, timestamp))
        return self.get_case(case_id)  # type: ignore[return-value]

    def list_cases(self) -> list[dict[str, Any]]:
        with self.lock:
            rows = self.conn.execute("SELECT * FROM cases ORDER BY updated_at DESC").fetchall()
        return [dict(row) for row in rows]

    def get_case(self, case_id: str) -> dict[str, Any] | None:
        with self.lock:
            row = self.conn.execute("SELECT * FROM cases WHERE id=?", (case_id,)).fetchone()
        return dict(row) if row else None

    def require_case(self, case_id: str) -> dict[str, Any]:
        case = self.get_case(case_id)
        if case is None:
            raise KeyError("Case not found")
        return case

    def update_case(self, case_id: str, title: str | None = None, notes: str | None = None) -> dict[str, Any]:
        self.require_case(case_id)
        if title is not None and (not title.strip() or len(title.strip()) > 160):
            raise ValueError("Case title must be 1–160 characters")
        if notes is not None and len(notes) > MAX_CASE_NOTES:
            raise ValueError(f"Case notes must be at most {MAX_CASE_NOTES} characters")
        with self.transaction() as db:
            if title is not None:
                db.execute("UPDATE cases SET title=? WHERE id=?", (title.strip(), case_id))
            if notes is not None:
                db.execute("UPDATE cases SET notes=? WHERE id=?", (notes, case_id))
            db.execute("UPDATE cases SET updated_at=? WHERE id=?", (now(), case_id))
        return self.get_case(case_id)  # type: ignore[return-value]

    def delete_case(self, case_id: str) -> list[str]:
        self.require_case(case_id)
        with self.transaction() as db:
            names = [row[0] for row in db.execute("SELECT stored_name FROM photos WHERE case_id=?", (case_id,))]
            names.extend(row[0] for row in db.execute("SELECT stored_name FROM videos WHERE case_id=?", (case_id,)))
            db.execute("DELETE FROM cases WHERE id=?", (case_id,))
        return names

    def touch(self, case_id: str) -> None:
        with self.transaction() as db:
            db.execute("UPDATE cases SET updated_at=? WHERE id=?", (now(), case_id))

    def upsert_entity(self, case_id: str, type: str, value: str, normalized: str,
                      label: str | None = None, attributes: dict[str, Any] | None = None) -> dict[str, Any]:
        self.require_case(case_id)
        entity_id = new_id()
        with self.transaction() as db:
            db.execute(
                "INSERT OR IGNORE INTO entities(id,case_id,type,value,normalized_value,label,attributes,created_at) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (entity_id, case_id, type, value, normalized, label or value,
                 json.dumps(attributes or {}, ensure_ascii=False), now()),
            )
            row = db.execute("SELECT * FROM entities WHERE case_id=? AND type=? AND normalized_value=?",
                             (case_id, type, normalized)).fetchone()
        self.touch(case_id)
        return decode(row, "attributes")  # type: ignore[return-value]

    def get_entity(self, entity_id: str) -> dict[str, Any] | None:
        with self.lock:
            row = self.conn.execute("SELECT * FROM entities WHERE id=?", (entity_id,)).fetchone()
        return decode(row, "attributes")

    def set_entity_review(self, entity_id: str, status: str) -> dict[str, Any]:
        if status not in {"unreviewed", "confirmed", "rejected"}:
            raise ValueError("Invalid review status")
        entity = self.get_entity(entity_id)
        if not entity:
            raise KeyError("Entity not found")
        with self.transaction() as db:
            db.execute("UPDATE entities SET review_status=? WHERE id=?", (status, entity_id))
        self.touch(entity["case_id"])
        return self.get_entity(entity_id)  # type: ignore[return-value]

    def delete_entity(self, entity_id: str) -> None:
        entity = self.get_entity(entity_id)
        if not entity:
            raise KeyError("Entity not found")
        if entity["type"] in {"photo", "video"}:
            raise ValueError(f"Delete the {entity['type']} using its media endpoint")
        with self.transaction() as db:
            db.execute("DELETE FROM entities WHERE id=?", (entity_id,))
        self.touch(entity["case_id"])

    def add_observation(self, case_id: str, entity_id: str, source: str, claim: str,
                        source_url: str | None = None, data: dict[str, Any] | None = None) -> dict[str, Any]:
        entity = self.get_entity(entity_id)
        if not entity or entity["case_id"] != case_id:
            raise KeyError("Entity not found in case")
        observation_id = new_id()
        with self.transaction() as db:
            db.execute("INSERT INTO observations VALUES (?,?,?,?,?,?,?,?)",
                       (observation_id, case_id, entity_id, source, source_url, claim,
                        json.dumps(data or {}, ensure_ascii=False), now()))
            row = db.execute("SELECT * FROM observations WHERE id=?", (observation_id,)).fetchone()
        self.touch(case_id)
        return decode(row, "data")  # type: ignore[return-value]

    def add_account_check(self, case_id: str, subject_id: str, batch_id: str,
                          check: dict[str, Any]) -> dict[str, Any]:
        subject = self.get_entity(subject_id)
        if not subject or subject["case_id"] != case_id or subject["type"] != "person":
            raise KeyError("Name-search subject not found in case")
        if check["status"] not in {"found", "not_found", "blocked", "unknown"}:
            raise ValueError("Invalid account check status")
        check_id, timestamp = new_id(), now()
        with self.transaction() as db:
            db.execute("INSERT INTO account_checks VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                       (check_id, case_id, subject_id, batch_id, check["handle"], check["site"],
                        check["status"], check.get("profile_url"), check.get("http_status"),
                        check["reason"], timestamp))
            row = db.execute("SELECT * FROM account_checks WHERE id=?", (check_id,)).fetchone()
        self.touch(case_id)
        return dict(row)

    def add_link(self, case_id: str, source_id: str, target_id: str, relation: str) -> dict[str, Any]:
        if source_id == target_id:
            raise ValueError("An entity cannot link to itself")
        if not relation.strip() or len(relation) > 120:
            raise ValueError("Relation must be 1–120 characters")
        for entity_id in (source_id, target_id):
            entity = self.get_entity(entity_id)
            if not entity or entity["case_id"] != case_id:
                raise KeyError("Entity not found in case")
        link_id = new_id()
        with self.transaction() as db:
            db.execute("INSERT OR IGNORE INTO links VALUES (?,?,?,?,?,?)",
                       (link_id, case_id, source_id, target_id, relation.strip(), now()))
            row = db.execute("SELECT * FROM links WHERE case_id=? AND source_id=? AND target_id=? AND relation=?",
                             (case_id, source_id, target_id, relation.strip())).fetchone()
        self.touch(case_id)
        return dict(row)

    def delete_link(self, link_id: str) -> None:
        with self.transaction() as db:
            row = db.execute("SELECT case_id FROM links WHERE id=?", (link_id,)).fetchone()
            if not row:
                raise KeyError("Link not found")
            db.execute("DELETE FROM links WHERE id=?", (link_id,))
        self.touch(row["case_id"])

    def create_person_record(self, case_id: str, display_name: str,
                             distinguishing_details: str, notes: str = "") -> dict[str, Any]:
        self.require_case(case_id)
        name, normalized = normalize("person", display_name)
        details = distinguishing_details.strip()
        if not details or len(details) > 500:
            raise ValueError("Distinguishing details must be 1–500 characters")
        if len(notes) > MAX_CASE_NOTES:
            raise ValueError(f"Person notes must be at most {MAX_CASE_NOTES} characters")
        person_id, timestamp = new_id(), now()
        with self.transaction() as db:
            db.execute("INSERT INTO person_records VALUES (?,?,?,?,?,?,?,?)",
                       (person_id, case_id, name, normalized, details, notes, timestamp, timestamp))
        self.touch(case_id)
        return self.get_person_record(person_id)  # type: ignore[return-value]

    def get_person_record(self, person_id: str) -> dict[str, Any] | None:
        with self.lock:
            row = self.conn.execute("SELECT * FROM person_records WHERE id=?", (person_id,)).fetchone()
        return dict(row) if row else None

    def update_person_record(self, person_id: str, display_name: str | None = None,
                             distinguishing_details: str | None = None,
                             notes: str | None = None) -> dict[str, Any]:
        person = self.get_person_record(person_id)
        if not person:
            raise KeyError("Person record not found")
        name, normalized = normalize("person", display_name) if display_name is not None else (
            person["display_name"], person["normalized_name"])
        details = distinguishing_details.strip() if distinguishing_details is not None else person["distinguishing_details"]
        if not details or len(details) > 500:
            raise ValueError("Distinguishing details must be 1–500 characters")
        updated_notes = notes if notes is not None else person["notes"]
        if len(updated_notes) > MAX_CASE_NOTES:
            raise ValueError(f"Person notes must be at most {MAX_CASE_NOTES} characters")
        with self.transaction() as db:
            timestamp = now()
            db.execute("UPDATE person_records SET display_name=?,normalized_name=?,distinguishing_details=?,"
                       "notes=?,updated_at=? WHERE id=?",
                       (name, normalized, details, updated_notes, timestamp, person_id))
            if (name, details) != (person["display_name"], person["distinguishing_details"]):
                db.execute("UPDATE relationship_claims SET review_status='unreviewed',updated_at=? "
                           "WHERE source_person_id=? OR target_person_id=?",
                           (timestamp, person_id, person_id))
                db.execute("UPDATE profile_matches SET review_status='unreviewed',updated_at=? "
                           "WHERE person_id=?", (timestamp, person_id))
        self.touch(person["case_id"])
        return self.get_person_record(person_id)  # type: ignore[return-value]

    def delete_person_record(self, person_id: str) -> None:
        person = self.get_person_record(person_id)
        if not person:
            raise KeyError("Person record not found")
        with self.transaction() as db:
            db.execute("DELETE FROM person_records WHERE id=?", (person_id,))
        self.touch(person["case_id"])

    def get_profile_match(self, match_id: str) -> dict[str, Any] | None:
        with self.lock:
            row = self.conn.execute("SELECT * FROM profile_matches WHERE id=?", (match_id,)).fetchone()
        return dict(row) if row else None

    def add_profile_match(self, person_id: str, profile_id: str, evidence: str,
                          source_url: str | None = None) -> dict[str, Any]:
        person = self.get_person_record(person_id)
        if not person:
            raise KeyError("Person record not found")
        profile = self.get_entity(profile_id)
        if not profile or profile["case_id"] != person["case_id"]:
            raise KeyError("Profile not found in person record's case")
        if profile["type"] != "profile":
            raise ValueError("Match target must be a public profile")
        evidence = evidence.strip()
        if not evidence or len(evidence) > 2000:
            raise ValueError("Match evidence must be 1–2000 characters")
        source_url = self._match_source_url(source_url)
        match_id, timestamp = new_id(), now()
        with self.transaction() as db:
            existing = db.execute("SELECT id FROM profile_matches WHERE person_id=? AND profile_id=?",
                                  (person_id, profile_id)).fetchone()
            if existing:
                raise ValueError("Profile already linked to this person; edit the existing link")
            db.execute("INSERT INTO profile_matches VALUES (?,?,?,?,?,?,?,?)",
                       (match_id, person_id, profile_id, "unreviewed", evidence, source_url,
                        timestamp, timestamp))
            row = db.execute("SELECT * FROM profile_matches WHERE person_id=? AND profile_id=?",
                             (person_id, profile_id)).fetchone()
        self.touch(person["case_id"])
        return dict(row)

    @staticmethod
    def _match_source_url(value: str | None) -> str | None:
        value = value.strip() if value else None
        if value and (urlsplit(value).scheme not in {"http", "https"} or not urlsplit(value).hostname):
            raise ValueError("Match source must be an HTTP(S) URL")
        return value

    def update_profile_match(self, match_id: str, review_status: str | None = None,
                             evidence: str | None = None, source_url: str | None = None) -> dict[str, Any]:
        match = self.get_profile_match(match_id)
        if not match:
            raise KeyError("Profile match not found")
        if review_status is not None and review_status not in {"unreviewed", "confirmed", "rejected"}:
            raise ValueError("Invalid review status")
        updated_evidence = evidence.strip() if evidence is not None else match["evidence"]
        if not updated_evidence or len(updated_evidence) > 2000:
            raise ValueError("Match evidence must be 1–2000 characters")
        updated_source = self._match_source_url(source_url) if source_url is not None else match["source_url"]
        changed_evidence = updated_evidence != match["evidence"] or updated_source != match["source_url"]
        if changed_evidence and review_status in {"confirmed", "rejected"}:
            raise ValueError("Review the updated profile evidence in a separate action")
        next_review = review_status if review_status is not None else (
            "unreviewed" if changed_evidence else match["review_status"])
        with self.transaction() as db:
            db.execute("UPDATE profile_matches SET review_status=?,evidence=?,source_url=?,updated_at=? WHERE id=?",
                       (next_review, updated_evidence,
                        updated_source, now(), match_id))
        person = self.get_person_record(match["person_id"])
        if person:
            self.touch(person["case_id"])
        return self.get_profile_match(match_id)  # type: ignore[return-value]

    def delete_profile_match(self, match_id: str) -> None:
        match = self.get_profile_match(match_id)
        if not match:
            raise KeyError("Profile match not found")
        person = self.get_person_record(match["person_id"])
        with self.transaction() as db:
            db.execute("DELETE FROM profile_matches WHERE id=?", (match_id,))
        if person:
            self.touch(person["case_id"])

    @staticmethod
    def _source_date(value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        try:
            return date.fromisoformat(value.strip()).isoformat()
        except ValueError as exc:
            raise ValueError("Source date must be YYYY-MM-DD") from exc

    def get_relationship_claim(self, claim_id: str) -> dict[str, Any] | None:
        with self.lock:
            row = self.conn.execute("SELECT * FROM relationship_claims WHERE id=?", (claim_id,)).fetchone()
        return dict(row) if row else None

    def add_relationship_claim(self, source_person_id: str, relation: str,
                               source_excerpt: str, source_url: str,
                               target_person_id: str | None = None,
                               target_entity_id: str | None = None,
                               source_date: str | None = None,
                               source_suggestion_id: str | None = None,
                               account_identity_evidence: str | None = None) -> dict[str, Any]:
        person = self.get_person_record(source_person_id)
        if not person:
            raise KeyError("Person record not found")
        if (target_person_id is None) == (target_entity_id is None):
            raise ValueError("Select exactly one person or place target")
        if relation not in {"friend_of", "works_at", "mentioned_with"}:
            raise ValueError("Unsupported relationship type")
        if target_person_id:
            target = self.get_person_record(target_person_id)
            if not target or target["case_id"] != person["case_id"]:
                raise KeyError("Target person not found in this case")
            if target_person_id == source_person_id:
                raise ValueError("A person cannot be related to their own record")
            if relation == "works_at":
                raise ValueError("Employment target must be a place")
        else:
            target = self.get_entity(target_entity_id)  # type: ignore[arg-type]
            if not target or target["case_id"] != person["case_id"]:
                raise KeyError("Target place not found in this case")
            if target["type"] != "place":
                raise ValueError("Relationship target must be a place entity")
            if relation == "friend_of":
                raise ValueError("Friend target must be a person record")
        excerpt = source_excerpt.strip()
        if not excerpt or len(excerpt) > 2000:
            raise ValueError("Source excerpt must be 1–2000 characters")
        url = self._match_source_url(source_url)
        if not url:
            raise ValueError("A public source URL is required")
        suggestion = None
        identity_basis = None
        if source_suggestion_id:
            suggestion = self.get_social_suggestion(source_suggestion_id)
            if not suggestion or suggestion["case_id"] != person["case_id"]:
                raise KeyError("Social source suggestion not found in this case")
            if suggestion["post_url"] != url or excerpt not in suggestion["excerpt"]:
                raise ValueError("Claim excerpt and URL must come from the selected public post")
            identity_basis = (account_identity_evidence or "").strip()
            if not 10 <= len(identity_basis) <= 1000:
                raise ValueError("Explain the evidence connecting the post account to this person (10–1000 characters)")
        elif account_identity_evidence:
            raise ValueError("Account identity evidence requires a selected social source suggestion")
        published = self._source_date(source_date)
        claim_id, timestamp = new_id(), now()
        with self.transaction() as db:
            existing = db.execute("SELECT id FROM relationship_claims WHERE source_person_id=? "
                                  "AND target_person_id IS ? AND target_entity_id IS ? AND relation=? AND source_url=?",
                                  (source_person_id, target_person_id, target_entity_id, relation, url)).fetchone()
            if existing:
                raise ValueError("This source is already linked to that relationship; edit the existing claim")
            db.execute("INSERT INTO relationship_claims (id,case_id,source_person_id,target_person_id,target_entity_id,relation,source_excerpt,source_url,source_date,review_status,captured_at,updated_at,source_suggestion_id,source_account_did,source_account_handle,account_identity_evidence) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (claim_id, person["case_id"], source_person_id, target_person_id, target_entity_id,
                        relation, excerpt, url, published, "unreviewed", timestamp, timestamp,
                        source_suggestion_id, suggestion["account_did"] if suggestion else None,
                        suggestion["account_handle"] if suggestion else None, identity_basis))
        self.touch(person["case_id"])
        return self.get_relationship_claim(claim_id)  # type: ignore[return-value]

    def update_relationship_claim(self, claim_id: str, review_status: str | None = None,
                                  source_excerpt: str | None = None, source_url: str | None = None,
                                  source_date: str | None = None) -> dict[str, Any]:
        claim = self.get_relationship_claim(claim_id)
        if not claim:
            raise KeyError("Relationship claim not found")
        if review_status is not None and review_status not in {"unreviewed", "confirmed", "rejected"}:
            raise ValueError("Invalid review status")
        excerpt = source_excerpt.strip() if source_excerpt is not None else claim["source_excerpt"]
        if not excerpt or len(excerpt) > 2000:
            raise ValueError("Source excerpt must be 1–2000 characters")
        url = self._match_source_url(source_url) if source_url is not None else claim["source_url"]
        if not url:
            raise ValueError("A public source URL is required")
        if claim.get("source_suggestion_id"):
            suggestion = self.get_social_suggestion(claim["source_suggestion_id"])
            if suggestion and (url != suggestion["post_url"] or excerpt not in suggestion["excerpt"]):
                raise ValueError("A social claim must retain an exact excerpt and its original post URL")
        published = self._source_date(source_date) if source_date is not None else claim["source_date"]
        evidence_changed = (excerpt, url, published) != (
            claim["source_excerpt"], claim["source_url"], claim["source_date"])
        if evidence_changed and review_status not in {None, "unreviewed"}:
            raise ValueError("Review revised evidence in a separate step")
        status = "unreviewed" if evidence_changed else (review_status or claim["review_status"])
        with self.transaction() as db:
            duplicate = db.execute("SELECT id FROM relationship_claims WHERE source_person_id=? "
                                   "AND target_person_id IS ? AND target_entity_id IS ? AND relation=? "
                                   "AND source_url=? AND id<>?",
                                   (claim["source_person_id"], claim["target_person_id"],
                                    claim["target_entity_id"], claim["relation"], url, claim_id)).fetchone()
            if duplicate:
                raise ValueError("This source is already linked to that relationship; edit the existing claim")
            db.execute("UPDATE relationship_claims SET source_excerpt=?,source_url=?,source_date=?,"
                       "review_status=?,updated_at=? WHERE id=?",
                       (excerpt, url, published, status, now(), claim_id))
        self.touch(claim["case_id"])
        return self.get_relationship_claim(claim_id)  # type: ignore[return-value]

    def delete_relationship_claim(self, claim_id: str) -> None:
        claim = self.get_relationship_claim(claim_id)
        if not claim:
            raise KeyError("Relationship claim not found")
        with self.transaction() as db:
            db.execute("DELETE FROM relationship_claims WHERE id=?", (claim_id,))
        self.touch(claim["case_id"])

    def add_social_suggestion(self, case_id: str, suggestion: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        self.require_case(case_id)
        excerpt = suggestion["excerpt"].strip()
        query_term = suggestion["query_term"].strip()
        if not excerpt or len(excerpt) > 2000 or not 2 <= len(query_term) <= 120:
            raise ValueError("Social suggestion needs a short query and source excerpt")
        url = self._match_source_url(suggestion["post_url"])
        if not url or urlsplit(url).hostname != "bsky.app":
            raise ValueError("Social suggestion must link to a public Bluesky post")
        suggestion_id, timestamp = new_id(), now()
        with self.transaction() as db:
            inserted = db.execute("INSERT OR IGNORE INTO social_suggestions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (suggestion_id, case_id, "bluesky", suggestion["account_handle"],
                        suggestion["account_did"], suggestion["post_uri"], url, query_term,
                        excerpt, suggestion["language_hint"], suggestion.get("published_at"),
                        timestamp, "unreviewed"))
            row = db.execute("SELECT * FROM social_suggestions WHERE case_id=? AND post_uri=? AND query_term=?",
                             (case_id, suggestion["post_uri"], query_term)).fetchone()
        if inserted.rowcount:
            self.touch(case_id)
        return dict(row), bool(inserted.rowcount)

    def get_social_suggestion(self, suggestion_id: str) -> dict[str, Any] | None:
        with self.lock:
            row = self.conn.execute("SELECT * FROM social_suggestions WHERE id=?", (suggestion_id,)).fetchone()
        return dict(row) if row else None

    def set_social_suggestion_review(self, suggestion_id: str, status: str) -> dict[str, Any]:
        if status not in {"unreviewed", "dismissed"}:
            raise ValueError("Social suggestion can be unreviewed or dismissed")
        suggestion = self.get_social_suggestion(suggestion_id)
        if not suggestion:
            raise KeyError("Social suggestion not found")
        with self.transaction() as db:
            db.execute("UPDATE social_suggestions SET review_status=? WHERE id=?", (status, suggestion_id))
        self.touch(suggestion["case_id"])
        return self.get_social_suggestion(suggestion_id)  # type: ignore[return-value]

    def get_solar_check(self, check_id: str) -> dict[str, Any] | None:
        with self.lock:
            row = self.conn.execute("SELECT * FROM solar_checks WHERE id=?", (check_id,)).fetchone()
        return decode(row, "results", "annotation")

    def add_solar_check(self, photo_id: str, captured_at: str, capture_time_source: str,
                        object_height: float, shadow_length: float,
                        time_uncertainty_minutes: int = 0, shadow_azimuth_deg: float | None = None,
                        direction_source: str | None = None, tolerance_deg: float = 10,
                        annotation: dict[str, Any] | None = None) -> dict[str, Any]:
        photo = self.get_photo(photo_id)
        if not photo:
            raise KeyError("Photo not found")
        instant = capture_instant(captured_at)
        source = capture_time_source.strip()
        if not source or len(source) > 500:
            raise ValueError("Explain how the photo capture time was established (1–500 characters)")
        if type(time_uncertainty_minutes) is not int or not 0 <= time_uncertainty_minutes <= 180:
            raise ValueError("Time uncertainty must be 0–180 minutes")
        if not all(math.isfinite(value) and 0 < value <= 1_000_000 for value in (object_height, shadow_length)):
            raise ValueError("Object height and shadow length must be positive finite measurements")
        if not math.isfinite(tolerance_deg) or not 1 <= tolerance_deg <= 30:
            raise ValueError("Angular tolerance must be 1–30 degrees")
        if shadow_azimuth_deg is not None:
            if not math.isfinite(shadow_azimuth_deg) or not 0 <= shadow_azimuth_deg < 360:
                raise ValueError("Shadow azimuth must be 0–359.999 degrees clockwise from true north")
            if not direction_source or not direction_source.strip():
                raise ValueError("Explain the true-north reference for shadow azimuth")
        direction_source = direction_source.strip() if direction_source else None
        if direction_source and len(direction_source) > 500:
            raise ValueError("Direction source must be at most 500 characters")
        saved_annotation: dict[str, Any] = {}
        if annotation:
            points = annotation.get("points") if isinstance(annotation, dict) else None
            if not isinstance(points, dict) or set(points) != {"top", "base", "tip"}:
                raise ValueError("Mark the object top, object base, and shadow tip")
            normalized = {}
            for name in ("top", "base", "tip"):
                point = points[name]
                if not isinstance(point, dict) or set(point) != {"x", "y"}:
                    raise ValueError("Each shadow point needs x and y coordinates")
                x, y = point["x"], point["y"]
                if any(type(value) not in (float, int) or not math.isfinite(value) or not 0 <= value <= 1 for value in (x, y)):
                    raise ValueError("Shadow points must be normalized image coordinates between 0 and 1")
                normalized[name] = {"x": float(x), "y": float(y)}
            with Image.open(self.uploads / photo["stored_name"]) as original:
                oriented = ImageOps.exif_transpose(original)
                width, height = oriented.size
            pixel_distance = lambda first, second: round(math.hypot(
                (normalized[first]["x"] - normalized[second]["x"]) * width,
                (normalized[first]["y"] - normalized[second]["y"]) * height), 2)
            height_px = pixel_distance("top", "base")
            shadow_px = pixel_distance("base", "tip")
            if height_px < 1 or shadow_px < 1:
                raise ValueError("Object and shadow marks must each be at least one pixel apart")
            saved_annotation = {"coordinate_system": "exif_transposed_normalized", "image_width": width,
                                "image_height": height, "points": normalized,
                                "object_height_px": height_px, "shadow_length_px": shadow_px}
        with self.lock:
            rows = self.conn.execute("SELECT id, latitude, longitude FROM locations WHERE photo_id=? ORDER BY created_at, id",
                                     (photo_id,)).fetchall()
        if not rows:
            raise ValueError("Add at least one location candidate before comparing a shadow")
        check = {"captured_at": instant.isoformat(), "time_uncertainty_minutes": time_uncertainty_minutes,
                 "object_height": object_height, "shadow_length": shadow_length,
                 "shadow_azimuth_deg": shadow_azimuth_deg, "tolerance_deg": tolerance_deg}
        results = [compare_shadow(check, dict(row)) for row in rows]
        check_id, timestamp = new_id(), now()
        with self.transaction() as db:
            db.execute("INSERT INTO solar_checks (id,photo_id,captured_at,capture_time_source,time_uncertainty_minutes,object_height,shadow_length,shadow_azimuth_deg,direction_source,tolerance_deg,results,created_at,annotation) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (check_id, photo_id, instant.isoformat(), source, time_uncertainty_minutes,
                        object_height, shadow_length, shadow_azimuth_deg, direction_source,
                        tolerance_deg, json.dumps(results), timestamp, json.dumps(saved_annotation)))
        self.touch(photo["case_id"])
        return self.get_solar_check(check_id)  # type: ignore[return-value]

    def delete_solar_check(self, check_id: str) -> None:
        check = self.get_solar_check(check_id)
        if not check:
            raise KeyError("Solar check not found")
        photo = self.get_photo(check["photo_id"])
        with self.transaction() as db:
            db.execute("DELETE FROM solar_checks WHERE id=?", (check_id,))
        if photo:
            self.touch(photo["case_id"])

    def add_photo(self, case_id: str, entity_id: str, original_name: str, stored_name: str,
                  mime: str, size: int, sha256: str, metadata: dict[str, Any],
                  ocr_text: str, ocr_status: str) -> dict[str, Any]:
        photo_id = new_id()
        with self.transaction() as db:
            db.execute("INSERT INTO photos(id,case_id,entity_id,original_name,stored_name,mime,size,sha256,metadata,ocr_text,ocr_status,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                       (photo_id, case_id, entity_id, original_name, stored_name, mime,
                        size, sha256, json.dumps(metadata, ensure_ascii=False),
                        ocr_text, ocr_status, now()))
            row = db.execute("SELECT * FROM photos WHERE id=?", (photo_id,)).fetchone()
        self.touch(case_id)
        return decode(row, "metadata")  # type: ignore[return-value]

    def add_video(self, case_id: str, entity_id: str, original_name: str, stored_name: str,
                  mime: str, size: int, sha256: str, metadata: dict[str, Any]) -> dict[str, Any]:
        video_id = new_id()
        with self.transaction() as db:
            db.execute("INSERT INTO videos VALUES (?,?,?,?,?,?,?,?,?,?)",
                       (video_id, case_id, entity_id, original_name, stored_name, mime,
                        size, sha256, json.dumps(metadata, ensure_ascii=False), now()))
            row = db.execute("SELECT * FROM videos WHERE id=?", (video_id,)).fetchone()
        self.touch(case_id)
        return decode(row, "metadata")  # type: ignore[return-value]

    def find_video(self, case_id: str, sha256: str) -> dict[str, Any] | None:
        with self.lock:
            row = self.conn.execute("SELECT * FROM videos WHERE case_id=? AND sha256=?", (case_id, sha256)).fetchone()
        return decode(row, "metadata")

    def get_video(self, video_id: str) -> dict[str, Any] | None:
        with self.lock:
            row = self.conn.execute("SELECT * FROM videos WHERE id=?", (video_id,)).fetchone()
        return decode(row, "metadata")

    def add_video_frame(self, video_id: str, photo_id: str, ordinal: int,
                        offset_seconds: float) -> None:
        with self.transaction() as db:
            db.execute("INSERT INTO video_frames VALUES (?,?,?,?)",
                       (video_id, photo_id, ordinal, offset_seconds))

    def delete_video(self, video_id: str) -> str:
        video = self.get_video(video_id)
        if not video:
            raise KeyError("Video not found")
        with self.transaction() as db:
            db.execute("DELETE FROM entities WHERE id=?", (video["entity_id"],))
        self.touch(video["case_id"])
        return video["stored_name"]

    def find_photo(self, case_id: str, sha256: str) -> dict[str, Any] | None:
        with self.lock:
            row = self.conn.execute("SELECT * FROM photos WHERE case_id=? AND sha256=?", (case_id, sha256)).fetchone()
        return decode(row, "metadata")

    def get_photo(self, photo_id: str) -> dict[str, Any] | None:
        with self.lock:
            row = self.conn.execute("SELECT * FROM photos WHERE id=?", (photo_id,)).fetchone()
        return decode(row, "metadata")

    def update_photo(self, photo_id: str, display_name: str | None = None,
                     notes: str | None = None) -> dict[str, Any]:
        photo = self.get_photo(photo_id)
        if not photo:
            raise KeyError("Photo not found")
        if display_name is not None and (not display_name.strip() or len(display_name.strip()) > 255):
            raise ValueError("Photo display name must be 1–255 characters")
        if notes is not None and len(notes) > MAX_CASE_NOTES:
            raise ValueError(f"Photo notes must be at most {MAX_CASE_NOTES} characters")
        with self.transaction() as db:
            if display_name is not None:
                name = display_name.strip()
                db.execute("UPDATE photos SET display_name=? WHERE id=?", (name, photo_id))
                db.execute("UPDATE entities SET label=? WHERE id=?", (name, photo["entity_id"]))
            if notes is not None:
                db.execute("UPDATE photos SET notes=? WHERE id=?", (notes, photo_id))
        self.touch(photo["case_id"])
        return self.get_photo(photo_id)  # type: ignore[return-value]

    def update_photo_analysis(self, photo_id: str, metadata: dict[str, Any],
                              ocr_text: str, ocr_status: str) -> dict[str, Any]:
        photo = self.get_photo(photo_id)
        if not photo:
            raise KeyError("Photo not found")
        with self.transaction() as db:
            db.execute("UPDATE photos SET metadata=?, ocr_text=?, ocr_status=? WHERE id=?",
                       (json.dumps(metadata, ensure_ascii=False), ocr_text, ocr_status, photo_id))
        self.touch(photo["case_id"])
        return self.get_photo(photo_id)  # type: ignore[return-value]

    def delete_photo(self, photo_id: str) -> str:
        photo = self.get_photo(photo_id)
        if not photo:
            raise KeyError("Photo not found")
        with self.transaction() as db:
            db.execute("DELETE FROM entities WHERE id=?", (photo["entity_id"],))
        self.touch(photo["case_id"])
        return photo["stored_name"]

    def add_location(self, photo_id: str, latitude: float, longitude: float, method: str,
                     label: str = "", score: float | None = None,
                     evidence: dict[str, Any] | None = None) -> dict[str, Any]:
        photo = self.get_photo(photo_id)
        if not photo:
            raise KeyError("Photo not found")
        if not (math.isfinite(latitude) and math.isfinite(longitude) and
                -90 <= latitude <= 90 and -180 <= longitude <= 180):
            raise ValueError("Coordinates out of range")
        if score is not None and not (math.isfinite(score) and 0 <= score <= 1):
            raise ValueError("Score must be between 0 and 1")
        if method not in {"exif", "geoclip", "plonk", "ocr_wikipedia", "visual_wikipedia",
                          "ocr_osm", "visual_osm", "street_reference", "manual"}:
            raise ValueError("Invalid location method")
        location_id = new_id()
        with self.transaction() as db:
            db.execute("INSERT INTO locations VALUES (?,?,?,?,?,?,?,?,?,?)",
                       (location_id, photo_id, latitude, longitude, label[:240], method,
                        score, json.dumps(evidence or {}, ensure_ascii=False), "unreviewed", now()))
            row = db.execute("SELECT * FROM locations WHERE id=?", (location_id,)).fetchone()
            location = decode_location(db, row)
        self.touch(photo["case_id"])
        return location  # type: ignore[return-value]

    def get_location(self, location_id: str) -> dict[str, Any] | None:
        with self.lock:
            row = self.conn.execute("SELECT * FROM locations WHERE id=?", (location_id,)).fetchone()
            return decode_location(self.conn, row)

    def update_location_evidence(self, location_id: str, evidence: dict[str, Any]) -> dict[str, Any]:
        location = self.get_location(location_id)
        if not location:
            raise KeyError("Location not found")
        with self.transaction() as db:
            changed = db.execute("UPDATE locations SET evidence=? WHERE id=? AND review_status='unreviewed'",
                                 (json.dumps(evidence, ensure_ascii=False), location_id)).rowcount
        if changed:
            photo = self.get_photo(location["photo_id"])
            if photo:
                self.touch(photo["case_id"])
        return self.get_location(location_id)  # type: ignore[return-value]

    def set_location_review(self, location_id: str, status: str) -> dict[str, Any]:
        if status not in {"unreviewed", "confirmed", "rejected"}:
            raise ValueError("Invalid review status")
        location = self.get_location(location_id)
        if not location:
            raise KeyError("Location not found")
        with self.transaction() as db:
            db.execute("UPDATE locations SET review_status=? WHERE id=?", (status, location_id))
        photo = self.get_photo(location["photo_id"])
        if photo:
            self.touch(photo["case_id"])
        return self.get_location(location_id)  # type: ignore[return-value]

    def add_visual_clue(self, photo_id: str, kind: str, label: str,
                        bbox: list[int] | None, evidence: dict[str, Any]) -> dict[str, Any]:
        photo = self.get_photo(photo_id)
        if not photo:
            raise KeyError("Photo not found")
        if kind not in {"scene", "text", "sign_text", "road_sign", "storefront_sign",
                        "building", "landmark", "sign"}:
            raise ValueError("Invalid visual clue kind")
        if not label.strip() or len(label) > 1000:
            raise ValueError("Visual clue label must be 1–1000 characters")
        if bbox is not None and (len(bbox) != 4 or any(type(value) is not int or value < 0 for value in bbox)
                                 or bbox[2] <= bbox[0] or bbox[3] <= bbox[1]):
            raise ValueError("Invalid visual clue box")
        fingerprint = hashlib.sha256(json.dumps(
            [kind, label.strip(), bbox, evidence.get("model"), evidence.get("revision"), evidence.get("task")],
            ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()
        clue_id = new_id()
        with self.transaction() as db:
            db.execute("INSERT OR IGNORE INTO visual_clues VALUES (?,?,?,?,?,?,?,?,?)",
                       (clue_id, photo_id, kind, label.strip(), json.dumps(bbox),
                        json.dumps(evidence, ensure_ascii=False), fingerprint, "unreviewed", now()))
            row = db.execute("SELECT * FROM visual_clues WHERE photo_id=? AND fingerprint=?",
                             (photo_id, fingerprint)).fetchone()
        self.touch(photo["case_id"])
        return decode(row, "bbox", "evidence")  # type: ignore[return-value]

    def get_visual_clue(self, clue_id: str) -> dict[str, Any] | None:
        with self.lock:
            row = self.conn.execute("SELECT * FROM visual_clues WHERE id=?", (clue_id,)).fetchone()
        return decode(row, "bbox", "evidence")

    def list_visual_clues(self, photo_id: str) -> list[dict[str, Any]]:
        if not self.get_photo(photo_id):
            raise KeyError("Photo not found")
        with self.lock:
            rows = self.conn.execute("SELECT * FROM visual_clues WHERE photo_id=? ORDER BY created_at, id",
                                     (photo_id,)).fetchall()
        return [decode(row, "bbox", "evidence") for row in rows]  # type: ignore[misc]

    def set_visual_clue_review(self, clue_id: str, status: str) -> dict[str, Any]:
        if status not in {"unreviewed", "confirmed", "rejected"}:
            raise ValueError("Invalid review status")
        clue = self.get_visual_clue(clue_id)
        if not clue:
            raise KeyError("Visual clue not found")
        with self.transaction() as db:
            db.execute("UPDATE visual_clues SET review_status=? WHERE id=?", (status, clue_id))
        photo = self.get_photo(clue["photo_id"])
        if photo:
            self.touch(photo["case_id"])
        return self.get_visual_clue(clue_id)  # type: ignore[return-value]

    def add_run(self, case_id: str, subject_id: str | None, provider: str, status: str,
                message: str, started_at: str) -> dict[str, Any]:
        run_id = new_id()
        with self.transaction() as db:
            db.execute("INSERT INTO runs VALUES (?,?,?,?,?,?,?,?)",
                       (run_id, case_id, subject_id, provider, status, message[:2000], started_at, now()))
            row = db.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
        self.touch(case_id)
        return dict(row)

    def snapshot(self, case_id: str) -> dict[str, Any]:
        case = self.require_case(case_id)
        queries = {
            "entities": ("SELECT * FROM entities WHERE case_id=? ORDER BY created_at, id", (case_id,), ("attributes",)),
            "observations": ("SELECT * FROM observations WHERE case_id=? ORDER BY captured_at, id", (case_id,), ("data",)),
            "links": ("SELECT * FROM links WHERE case_id=? ORDER BY created_at, id", (case_id,), ()),
            "photos": ("SELECT * FROM photos WHERE case_id=? ORDER BY created_at, id", (case_id,), ("metadata",)),
            "videos": ("SELECT * FROM videos WHERE case_id=? ORDER BY created_at, id", (case_id,), ("metadata",)),
            "video_frames": ("SELECT vf.* FROM video_frames vf JOIN videos v ON v.id=vf.video_id "
                             "WHERE v.case_id=? ORDER BY v.created_at, vf.ordinal", (case_id,), ()),
            "runs": ("SELECT * FROM runs WHERE case_id=? ORDER BY started_at, id", (case_id,), ()),
            "account_checks": ("SELECT * FROM account_checks WHERE case_id=? ORDER BY checked_at, id", (case_id,), ()),
            "person_records": ("SELECT * FROM person_records WHERE case_id=? ORDER BY created_at, id", (case_id,), ()),
            "profile_matches": ("SELECT m.* FROM profile_matches m JOIN person_records p ON p.id=m.person_id "
                                "WHERE p.case_id=? ORDER BY m.created_at, m.id", (case_id,), ()),
            "relationship_claims": ("SELECT * FROM relationship_claims WHERE case_id=? ORDER BY captured_at, id", (case_id,), ()),
            "social_suggestions": ("SELECT * FROM social_suggestions WHERE case_id=? ORDER BY captured_at, id", (case_id,), ()),
            "solar_checks": ("SELECT s.* FROM solar_checks s JOIN photos p ON p.id=s.photo_id "
                             "WHERE p.case_id=? ORDER BY s.created_at, s.id", (case_id,), ("results", "annotation")),
        }
        result: dict[str, Any] = {"case": case}
        with self.lock:
            for key, (sql, params, json_fields) in queries.items():
                result[key] = [decode(row, *json_fields) for row in self.conn.execute(sql, params)]
            result["locations"] = [decode(row, "evidence") for row in self.conn.execute(
                "SELECT l.* FROM locations l JOIN photos p ON p.id=l.photo_id WHERE p.case_id=? "
                "ORDER BY l.created_at, l.id", (case_id,))]
            result["visual_clues"] = [decode(row, "bbox", "evidence") for row in self.conn.execute(
                "SELECT v.* FROM visual_clues v JOIN photos p ON p.id=v.photo_id WHERE p.case_id=? "
                "ORDER BY v.created_at, v.id", (case_id,))]
            source_reviews = {clue["id"]: (clue["photo_id"], clue["review_status"])
                              for clue in result["visual_clues"]}
            location_reviews = {location["id"]: (location["photo_id"], location["review_status"])
                                for location in result["locations"]}
            for location in result["locations"]:
                clue_id = location["evidence"].get("visual_clue_id")
                if isinstance(clue_id, str):
                    source = source_reviews.get(clue_id)
                    location["source_visual_clue_review_status"] = (
                        source[1] if source and source[0] == location["photo_id"] else "missing")
                search_location_id = location["evidence"].get("search_location_id")
                if location["method"] == "street_reference" and isinstance(search_location_id, str):
                    source = location_reviews.get(search_location_id)
                    location["source_location_review_status"] = (
                        source[1] if source and source[0] == location["photo_id"] else "missing")
        return result
