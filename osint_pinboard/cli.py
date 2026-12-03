from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from zipfile import BadZipFile
from typing import Any

from .atomic import atomic_text
from .backups import backup_workspace, restore_workspace
from .photos import MAX_PHOTO_BYTES
from .videos import MAX_VIDEO_BYTES
from .providers import PROVIDERS
from .service import Pinboard


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="pinboard", description="Local OSINT case and photo evidence backend")
    p.add_argument("--data-dir", type=Path, help="Data directory (default: OSINT_PINBOARD_DATA or ~/.local/share/osint-pinboard)")
    commands = p.add_subparsers(dest="command", required=True)
    commands.add_parser("capabilities", help="Show local photo-analysis capabilities")
    commands.add_parser("sources", help="List external lookup sources")
    commands.add_parser("token", help="Print the local REST API token")

    case = commands.add_parser("case", help="Manage investigation cases").add_subparsers(dest="action", required=True)
    case.add_parser("list")
    create = case.add_parser("create")
    create.add_argument("title")
    create.add_argument("--notes", default="")
    show = case.add_parser("show")
    show.add_argument("case_id")
    update = case.add_parser("update")
    update.add_argument("case_id")
    update.add_argument("--title")
    update.add_argument("--notes")
    delete = case.add_parser("delete")
    delete.add_argument("case_id")

    lookup = commands.add_parser("lookup", help="Run selected public-source lookups")
    lookup.add_argument("case_id")
    lookup.add_argument("value")
    lookup.add_argument("--type", choices=["domain", "ip", "email", "username", "person"])
    lookup.add_argument("--source", action="append", dest="sources")

    accounts = commands.add_parser("accounts", help="Preview and check public usernames or import a profile")
    account_actions = accounts.add_subparsers(dest="action", required=True)
    preview = account_actions.add_parser("preview")
    preview.add_argument("name")
    check = account_actions.add_parser("check")
    check.add_argument("case_id")
    check.add_argument("name")
    check.add_argument("--handle", action="append", dest="handles", required=True)
    check.add_argument("--site", action="append", dest="sites", required=True,
                       choices=["GitHub", "GitLab", "Reddit", "Instagram", "Facebook"])
    import_profile = account_actions.add_parser("import")
    import_profile.add_argument("case_id")
    import_profile.add_argument("name")
    import_profile.add_argument("profile_url")
    import_profile.add_argument("--source-url", required=True)
    import_profile.add_argument("--note", required=True)

    entity = commands.add_parser("entity", help="Record or review evidence entities").add_subparsers(dest="action", required=True)
    add = entity.add_parser("add")
    add.add_argument("case_id")
    add.add_argument("type")
    add.add_argument("value")
    add.add_argument("--label")
    add.add_argument("--source-url")
    review = entity.add_parser("review")
    review.add_argument("entity_id")
    review.add_argument("status", choices=["unreviewed", "confirmed", "rejected"])
    delete = entity.add_parser("delete")
    delete.add_argument("entity_id")

    person = commands.add_parser("person", help="Manage distinct person records within a case").add_subparsers(dest="action", required=True)
    create = person.add_parser("create")
    create.add_argument("case_id")
    create.add_argument("display_name")
    create.add_argument("distinguishing_details")
    create.add_argument("--notes", default="")
    update = person.add_parser("update")
    update.add_argument("person_id")
    update.add_argument("--name")
    update.add_argument("--details")
    update.add_argument("--notes")
    show = person.add_parser("show")
    show.add_argument("person_id")
    delete = person.add_parser("delete")
    delete.add_argument("person_id")

    match = commands.add_parser("profile-match", help="Review a profile for one person record").add_subparsers(dest="action", required=True)
    add = match.add_parser("add")
    add.add_argument("person_id")
    add.add_argument("profile_id")
    add.add_argument("--evidence", required=True)
    add.add_argument("--source-url")
    review = match.add_parser("review")
    review.add_argument("match_id")
    review.add_argument("status", choices=["unreviewed", "confirmed", "rejected"])
    review.add_argument("--evidence")
    review.add_argument("--source-url")
    delete = match.add_parser("delete")
    delete.add_argument("match_id")

    claim = commands.add_parser("relationship-claim", help="Record sourced relationships for distinct people").add_subparsers(dest="action", required=True)
    add = claim.add_parser("add")
    add.add_argument("person_id")
    add.add_argument("relation", choices=["friend_of", "works_at", "mentioned_with"])
    target = add.add_mutually_exclusive_group(required=True)
    target.add_argument("--target-person")
    target.add_argument("--target-place")
    add.add_argument("--excerpt", required=True)
    add.add_argument("--source-url", required=True)
    add.add_argument("--source-date")
    review = claim.add_parser("review")
    review.add_argument("claim_id")
    review.add_argument("status", choices=["unreviewed", "confirmed", "rejected"])
    edit = claim.add_parser("edit")
    edit.add_argument("claim_id")
    edit.add_argument("--excerpt")
    edit.add_argument("--source-url")
    edit.add_argument("--source-date")
    delete = claim.add_parser("delete")
    delete.add_argument("claim_id")

    social = commands.add_parser("social", help="Scan bounded public posts for source suggestions").add_subparsers(dest="action", required=True)
    scan = social.add_parser("scan")
    scan.add_argument("case_id")
    scan.add_argument("handle", help="Public Bluesky handle")
    scan.add_argument("query_term", help="Phrase to match locally in the author's posts")
    scan.add_argument("--limit", type=int, default=50)
    review = social.add_parser("review")
    review.add_argument("suggestion_id")
    review.add_argument("status", choices=["unreviewed", "dismissed"])

    link = commands.add_parser("link", help="Link two entities in a case")
    link.add_argument("case_id")
    link.add_argument("source_id")
    link.add_argument("target_id")
    link.add_argument("relation")

    unlink = commands.add_parser("unlink", help="Remove a link")
    unlink.add_argument("link_id")

    observe = commands.add_parser("observe", help="Record a sourced claim on an entity")
    observe.add_argument("case_id")
    observe.add_argument("entity_id")
    observe.add_argument("claim")
    observe.add_argument("--source", default="manual")
    observe.add_argument("--source-url")

    photo = commands.add_parser("photo", help="Import or analyze a photo").add_subparsers(dest="action", required=True)
    add = photo.add_parser("add")
    add.add_argument("case_id")
    add.add_argument("path", type=Path)
    show = photo.add_parser("show")
    show.add_argument("photo_id")
    predict = photo.add_parser("predict")
    predict.add_argument("photo_id")
    predict_geoclip = photo.add_parser("predict-geoclip", help="Run the GeoCLIP comparison model")
    predict_geoclip.add_argument("photo_id")
    predict_plonk = photo.add_parser("predict-plonk", help="Rerun PLONK location candidates")
    predict_plonk.add_argument("photo_id")
    analyze = photo.add_parser("analyze", help="Rerun metadata and OCR without deleting evidence")
    analyze.add_argument("photo_id")
    inspect = photo.add_parser("inspect", help="Detect text, signs and building details with Florence-2")
    inspect.add_argument("photo_id")
    clues = photo.add_parser("clues", help="Search extracted place names in Wikipedia")
    clues.add_argument("photo_id")
    street = photo.add_parser("street", help="Compare nearby Panoramax imagery with local MegaLoc")
    street.add_argument("photo_id")
    street.add_argument("location_id")
    street.add_argument("--radius-km", type=float, default=2.0)
    delete = photo.add_parser("delete")
    delete.add_argument("photo_id")

    video = commands.add_parser("video", help="Import and inspect a video").add_subparsers(dest="action", required=True)
    add = video.add_parser("add")
    add.add_argument("case_id")
    add.add_argument("path", type=Path)
    show = video.add_parser("show")
    show.add_argument("video_id")
    delete = video.add_parser("delete")
    delete.add_argument("video_id")

    location = commands.add_parser("location", help="Add or review a photo location")
    location = location.add_subparsers(dest="action", required=True)
    add = location.add_parser("add")
    add.add_argument("photo_id")
    add.add_argument("latitude", type=float)
    add.add_argument("longitude", type=float)
    add.add_argument("--label", default="")
    add.add_argument("--evidence", default="")
    review = location.add_parser("review")
    review.add_argument("location_id")
    review.add_argument("status", choices=["unreviewed", "confirmed", "rejected"])

    solar = commands.add_parser("solar", help="Compare a photo shadow with saved location candidates")
    solar = solar.add_subparsers(dest="action", required=True)
    add = solar.add_parser("add")
    add.add_argument("photo_id")
    add.add_argument("--captured-at", required=True, help="ISO 8601 capture time with UTC offset")
    add.add_argument("--time-source", required=True, help="How the capture time was established")
    add.add_argument("--height", required=True, type=float, help="Vertical object height in any unit")
    add.add_argument("--shadow-length", required=True, type=float, help="Shadow length in the same unit")
    add.add_argument("--uncertainty-minutes", type=int, default=0)
    add.add_argument("--shadow-azimuth", type=float, help="Direction of shadow clockwise from true north")
    add.add_argument("--direction-source", help="How true north was established")
    add.add_argument("--tolerance-deg", type=float, default=10)
    delete = solar.add_parser("delete")
    delete.add_argument("check_id")

    visual = commands.add_parser("visual", help="Review detected visual clues")
    visual = visual.add_subparsers(dest="action", required=True)
    review = visual.add_parser("review")
    review.add_argument("clue_id")
    review.add_argument("status", choices=["unreviewed", "confirmed", "rejected"])

    export = commands.add_parser("export", help="Export a case as JSON or ZIP with media")
    export.add_argument("case_id")
    export.add_argument("destination", type=Path)

    backup = commands.add_parser("backup", help="Back up the full local workspace with SQLite and media")
    backup.add_argument("destination", type=Path)
    restore = commands.add_parser("restore", help="Restore a verified backup into a new data directory")
    restore.add_argument("archive", type=Path)
    restore.add_argument("target", type=Path)

    serve = commands.add_parser("serve", help="Start the loopback REST API")
    serve.add_argument("--port", type=int, default=8787)
    return p


def _print(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2))


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if args.command == "restore":
        try:
            _print({"path": str(restore_workspace(args.archive, args.target))})
            return 0
        except (ValueError, KeyError, OSError, RuntimeError, BadZipFile) as exc:
            print(f"pinboard: {str(exc).strip(chr(39))}", file=sys.stderr)
            return 1
    board = None
    try:
        board = Pinboard(args.data_dir)
        if args.command == "capabilities":
            result = board.capabilities()
        elif args.command == "sources":
            result = {name: sorted(types) for name, (types, _) in PROVIDERS.items()}
        elif args.command == "token":
            result = {"token": board.api_token}
        elif args.command == "case":
            if args.action == "list":
                result = board.store.list_cases()
            elif args.action == "create":
                result = board.store.create_case(args.title, args.notes)
            elif args.action == "show":
                result = board.snapshot(args.case_id)
            elif args.action == "update":
                result = board.store.update_case(args.case_id, args.title, args.notes)
            else:
                board.delete_case(args.case_id)
                result = {"ok": True}
        elif args.command == "lookup":
            result = board.lookup(args.case_id, args.value, args.type, args.sources)
        elif args.command == "accounts":
            if args.action == "preview":
                result = {"handles": board.account_handle_variants(args.name)}
            elif args.action == "check":
                result = board.discover_accounts(args.case_id, args.name, args.handles, args.sites)
            else:
                result = board.import_public_profile(args.case_id, args.name, args.profile_url,
                                                     args.source_url, args.note)
        elif args.command == "entity":
            if args.action == "add":
                result = board.add_entity(args.case_id, args.type, args.value, args.label, args.source_url)
            elif args.action == "review":
                result = board.store.set_entity_review(args.entity_id, args.status)
            else:
                board.store.delete_entity(args.entity_id)
                result = {"ok": True}
        elif args.command == "person":
            if args.action == "create":
                result = board.store.create_person_record(args.case_id, args.display_name,
                                                          args.distinguishing_details, args.notes)
            elif args.action == "update":
                result = board.store.update_person_record(args.person_id, args.name,
                                                          args.details, args.notes)
            elif args.action == "show":
                result = board.store.get_person_record(args.person_id)
                if result is None:
                    raise KeyError("Person record not found")
            else:
                board.store.delete_person_record(args.person_id)
                result = {"ok": True}
        elif args.command == "profile-match":
            if args.action == "add":
                result = board.store.add_profile_match(args.person_id, args.profile_id,
                                                       args.evidence, args.source_url)
            elif args.action == "review":
                result = board.store.update_profile_match(args.match_id, args.status,
                                                          args.evidence, args.source_url)
            else:
                board.store.delete_profile_match(args.match_id)
                result = {"ok": True}
        elif args.command == "relationship-claim":
            if args.action == "add":
                result = board.store.add_relationship_claim(args.person_id, args.relation, args.excerpt,
                    args.source_url, args.target_person, args.target_place, args.source_date)
            elif args.action == "review":
                result = board.store.update_relationship_claim(args.claim_id, review_status=args.status)
            elif args.action == "edit":
                result = board.store.update_relationship_claim(args.claim_id, source_excerpt=args.excerpt,
                    source_url=args.source_url, source_date=args.source_date)
            else:
                board.store.delete_relationship_claim(args.claim_id)
                result = {"ok": True}
        elif args.command == "social":
            if args.action == "scan":
                result = board.scan_social_posts(args.case_id, args.handle, args.query_term, args.limit)
            else:
                result = board.store.set_social_suggestion_review(args.suggestion_id, args.status)
        elif args.command == "link":
            result = board.store.add_link(args.case_id, args.source_id, args.target_id, args.relation)
        elif args.command == "unlink":
            board.store.delete_link(args.link_id)
            result = {"ok": True}
        elif args.command == "observe":
            if not args.source.strip() or not args.claim.strip():
                raise ValueError("Source and claim are required")
            result = board.store.add_observation(args.case_id, args.entity_id,
                                                 args.source.strip(), args.claim.strip(), args.source_url)
        elif args.command == "photo":
            if args.action == "add":
                if args.path.stat().st_size > MAX_PHOTO_BYTES:
                    raise ValueError(f"Photo exceeds {MAX_PHOTO_BYTES // (1024 * 1024)} MB limit")
                data = args.path.read_bytes()
                result = board.add_photo(args.case_id, args.path.name, data)
            elif args.action == "show":
                result = board.store.get_photo(args.photo_id)
                if result is None:
                    raise KeyError("Photo not found")
            elif args.action == "predict":
                result = board.predict_photo(args.photo_id)
            elif args.action == "predict-geoclip":
                result = board.predict_geoclip_photo(args.photo_id)
            elif args.action == "predict-plonk":
                result = board.predict_plonk_photo(args.photo_id)
            elif args.action == "analyze":
                result = board.reanalyze_photo(args.photo_id)
            elif args.action == "inspect":
                result = board.inspect_photo(args.photo_id)
            elif args.action == "clues":
                result = board.search_photo_clues(args.photo_id)
            elif args.action == "street":
                result = board.search_street_references(args.photo_id, args.location_id, args.radius_km)
            else:
                board.delete_photo(args.photo_id)
                result = {"ok": True}
        elif args.command == "video":
            if args.action == "add":
                if args.path.stat().st_size > MAX_VIDEO_BYTES:
                    raise ValueError(f"Video exceeds {MAX_VIDEO_BYTES // (1024 * 1024)} MB limit")
                result = board.add_video(args.case_id, args.path.name, args.path.read_bytes())
            elif args.action == "show":
                result = board.store.get_video(args.video_id)
                if result is None:
                    raise KeyError("Video not found")
            else:
                board.delete_video(args.video_id)
                result = {"ok": True, "sampled_frames_retained": True}
        elif args.command == "location":
            if args.action == "add":
                result = board.store.add_location(args.photo_id, args.latitude, args.longitude,
                                                  "manual", args.label,
                                                  evidence={"note": args.evidence} if args.evidence else {})
            else:
                result = board.store.set_location_review(args.location_id, args.status)
        elif args.command == "solar":
            if args.action == "add":
                result = board.store.add_solar_check(args.photo_id, args.captured_at, args.time_source,
                    args.height, args.shadow_length, args.uncertainty_minutes,
                    args.shadow_azimuth, args.direction_source, args.tolerance_deg)
            else:
                board.store.delete_solar_check(args.check_id)
                result = {"ok": True}
        elif args.command == "visual":
            result = board.store.set_visual_clue_review(args.clue_id, args.status)
        elif args.command == "export":
            if args.destination.suffix.lower() == ".json":
                atomic_text(args.destination, json.dumps(board.snapshot(args.case_id), ensure_ascii=False,
                                                         indent=2))
            else:
                board.export_bundle(args.case_id, args.destination)
            result = {"path": str(args.destination.resolve())}
        elif args.command == "backup":
            backup_workspace(board.store, args.destination)
            result = {"path": str(args.destination.resolve())}
        elif args.command == "serve":
            if not 1 <= args.port <= 65535:
                raise ValueError("Port must be 1–65535")
            import uvicorn
            from .api import create_app
            board.close()
            print(f"API token: pinboard --data-dir {args.data_dir or board.store.root} token", file=sys.stderr)
            uvicorn.run(create_app(args.data_dir), host="127.0.0.1", port=args.port)
            return 0
        else:
            raise ValueError("Unknown command")
        _print(result)
        return 0
    except (ValueError, KeyError, OSError, RuntimeError) as exc:
        print(f"pinboard: {str(exc).strip(chr(39))}", file=sys.stderr)
        return 1
    finally:
        if board is not None and args.command != "serve":
            board.close()


if __name__ == "__main__":
    raise SystemExit(main())
