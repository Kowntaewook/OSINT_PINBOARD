from __future__ import annotations

import hmac
import io
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse, RedirectResponse, Response
from PIL import Image, ImageOps
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from . import __version__
from .photos import MAX_PHOTO_BYTES
from .providers import PROVIDERS
from .service import Pinboard
from .videos import MAX_VIDEO_BYTES


class CaseIn(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    notes: str = ""


class CasePatch(BaseModel):
    title: str | None = None
    notes: str | None = None


class PhotoPatch(BaseModel):
    display_name: str | None = None
    notes: str | None = None


class PersonRecordIn(BaseModel):
    display_name: str
    distinguishing_details: str
    notes: str = ""


class PersonRecordPatch(BaseModel):
    display_name: str | None = None
    distinguishing_details: str | None = None
    notes: str | None = None


class ProfileMatchIn(BaseModel):
    profile_id: str
    evidence: str
    source_url: str | None = None


class ProfileMatchPatch(BaseModel):
    review_status: str | None = None
    evidence: str | None = None
    source_url: str | None = None


class RelationshipClaimIn(BaseModel):
    relation: str
    target_person_id: str | None = None
    target_entity_id: str | None = None
    source_excerpt: str
    source_url: str
    source_date: str | None = None
    source_suggestion_id: str | None = None
    account_identity_evidence: str | None = None


class RelationshipClaimPatch(BaseModel):
    review_status: str | None = None
    source_excerpt: str | None = None
    source_url: str | None = None
    source_date: str | None = None


class SocialScanIn(BaseModel):
    handle: str
    query_term: str
    limit: int = 50


class SocialSuggestionReviewIn(BaseModel):
    status: str


class SolarCheckIn(BaseModel):
    captured_at: str
    capture_time_source: str
    object_height: float
    shadow_length: float
    time_uncertainty_minutes: int = 0
    shadow_azimuth_deg: float | None = None
    direction_source: str | None = None
    tolerance_deg: float = 10
    annotation: dict[str, Any] | None = None


class EntityIn(BaseModel):
    type: str
    value: str
    label: str | None = None
    source_url: str | None = None


class LookupIn(BaseModel):
    value: str
    type: str | None = None
    sources: list[str] | None = Field(default=None, min_length=1)


class HandlePreviewIn(BaseModel):
    name: str


class AccountDiscoveryIn(BaseModel):
    name: str
    handles: list[str] = Field(min_length=1, max_length=6)
    sites: list[str] = Field(min_length=1, max_length=5)


class ProfileImportIn(BaseModel):
    name: str
    profile_url: str
    source_url: str
    note: str


class ReviewIn(BaseModel):
    status: str


class PlacePhraseSelection(BaseModel):
    phrases: list[str] = Field(min_length=1, max_length=5)
    sources: list[str] = Field(default_factory=lambda: ["wikipedia"])


class StreetReferenceIn(BaseModel):
    location_id: str
    radius_km: float = Field(default=2.0, ge=0.2, le=10)


class LinkIn(BaseModel):
    source_id: str
    target_id: str
    relation: str


class ObservationIn(BaseModel):
    source: str = "manual"
    claim: str
    source_url: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)


class LocationIn(BaseModel):
    latitude: float
    longitude: float
    label: str = ""
    evidence: dict[str, Any] = Field(default_factory=dict)


def create_app(data_dir: Path | None = None) -> FastAPI:
    board = Pinboard(data_dir)
    web_dir = Path(__file__).with_name("web")

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        board.close()

    app = FastAPI(title="OSINT Pinboard API", version=__version__, lifespan=lifespan)
    app.state.board = board

    def auth(authorization: str = Header(default="")) -> None:
        expected = "Bearer " + board.api_token
        if not hmac.compare_digest(authorization, expected):
            raise HTTPException(401, "Provide the local API token as a Bearer token")

    protected = [Depends(auth)]

    @app.exception_handler(KeyError)
    async def missing(_, exc: KeyError):
        from fastapi.responses import JSONResponse
        return JSONResponse({"detail": str(exc).strip("'\"")}, status_code=404)

    @app.exception_handler(ValueError)
    async def invalid(_, exc: ValueError):
        from fastapi.responses import JSONResponse
        return JSONResponse({"detail": str(exc)}, status_code=422)

    @app.exception_handler(RuntimeError)
    async def unavailable(_, exc: RuntimeError):
        from fastapi.responses import JSONResponse
        return JSONResponse({"detail": str(exc)}, status_code=503)

    @app.get("/api/health")
    def health():
        return {"ok": True, "version": __version__}

    @app.get("/api/capabilities", dependencies=protected)
    def capabilities():
        return board.capabilities()

    @app.get("/api/sources", dependencies=protected)
    def sources():
        return {name: sorted(types) for name, (types, _) in PROVIDERS.items()}

    @app.get("/api/cases", dependencies=protected)
    def cases():
        return board.store.list_cases()

    @app.post("/api/cases", dependencies=protected, status_code=201)
    def create_case(body: CaseIn):
        return board.store.create_case(body.title, body.notes)

    @app.get("/api/cases/{case_id}", dependencies=protected)
    def get_case(case_id: str):
        return board.snapshot(case_id)

    @app.patch("/api/cases/{case_id}", dependencies=protected)
    def update_case(case_id: str, body: CasePatch):
        return board.store.update_case(case_id, body.title, body.notes)

    @app.delete("/api/cases/{case_id}", dependencies=protected)
    def delete_case(case_id: str):
        board.delete_case(case_id)
        return {"ok": True}

    @app.post("/api/cases/{case_id}/people", dependencies=protected, status_code=201)
    def create_person_record(case_id: str, body: PersonRecordIn):
        return board.store.create_person_record(case_id, body.display_name,
                                                body.distinguishing_details, body.notes)

    @app.patch("/api/people/{person_id}", dependencies=protected)
    def update_person_record(person_id: str, body: PersonRecordPatch):
        return board.store.update_person_record(person_id, body.display_name,
                                                body.distinguishing_details, body.notes)

    @app.delete("/api/people/{person_id}", dependencies=protected)
    def delete_person_record(person_id: str):
        board.store.delete_person_record(person_id)
        return {"ok": True}

    @app.post("/api/people/{person_id}/profile-matches", dependencies=protected, status_code=201)
    def add_profile_match(person_id: str, body: ProfileMatchIn):
        return board.store.add_profile_match(person_id, body.profile_id,
                                             body.evidence, body.source_url)

    @app.patch("/api/profile-matches/{match_id}", dependencies=protected)
    def update_profile_match(match_id: str, body: ProfileMatchPatch):
        return board.store.update_profile_match(match_id, body.review_status,
                                                body.evidence, body.source_url)

    @app.delete("/api/profile-matches/{match_id}", dependencies=protected)
    def delete_profile_match(match_id: str):
        board.store.delete_profile_match(match_id)
        return {"ok": True}

    @app.post("/api/people/{person_id}/relationship-claims", dependencies=protected, status_code=201)
    def add_relationship_claim(person_id: str, body: RelationshipClaimIn):
        return board.store.add_relationship_claim(person_id, body.relation, body.source_excerpt,
            body.source_url, body.target_person_id, body.target_entity_id, body.source_date,
            body.source_suggestion_id, body.account_identity_evidence)

    @app.patch("/api/relationship-claims/{claim_id}", dependencies=protected)
    def update_relationship_claim(claim_id: str, body: RelationshipClaimPatch):
        return board.store.update_relationship_claim(claim_id, body.review_status,
            body.source_excerpt, body.source_url, body.source_date)

    @app.delete("/api/relationship-claims/{claim_id}", dependencies=protected)
    def delete_relationship_claim(claim_id: str):
        board.store.delete_relationship_claim(claim_id)
        return {"ok": True}

    @app.post("/api/cases/{case_id}/social/scan", dependencies=protected)
    def scan_social_posts(case_id: str, body: SocialScanIn):
        return board.scan_social_posts(case_id, body.handle, body.query_term, body.limit)

    @app.patch("/api/social-suggestions/{suggestion_id}/review", dependencies=protected)
    def review_social_suggestion(suggestion_id: str, body: SocialSuggestionReviewIn):
        return board.store.set_social_suggestion_review(suggestion_id, body.status)

    @app.post("/api/cases/{case_id}/entities", dependencies=protected, status_code=201)
    def add_entity(case_id: str, body: EntityIn):
        return board.add_entity(case_id, body.type, body.value, body.label, body.source_url)

    @app.patch("/api/entities/{entity_id}/review", dependencies=protected)
    def review_entity(entity_id: str, body: ReviewIn):
        return board.store.set_entity_review(entity_id, body.status)

    @app.delete("/api/entities/{entity_id}", dependencies=protected)
    def delete_entity(entity_id: str):
        board.store.delete_entity(entity_id)
        return {"ok": True}

    @app.post("/api/cases/{case_id}/entities/{entity_id}/observations", dependencies=protected,
              status_code=201)
    def add_observation(case_id: str, entity_id: str, body: ObservationIn):
        if not body.source.strip() or not body.claim.strip():
            raise ValueError("Source and claim are required")
        return board.store.add_observation(case_id, entity_id, body.source.strip(),
                                           body.claim.strip(), body.source_url, body.data)

    @app.post("/api/cases/{case_id}/links", dependencies=protected, status_code=201)
    def add_link(case_id: str, body: LinkIn):
        return board.store.add_link(case_id, body.source_id, body.target_id, body.relation)

    @app.delete("/api/links/{link_id}", dependencies=protected)
    def delete_link(link_id: str):
        board.store.delete_link(link_id)
        return {"ok": True}

    @app.post("/api/cases/{case_id}/lookup", dependencies=protected)
    def lookup(case_id: str, body: LookupIn):
        return board.lookup(case_id, body.value, body.type, body.sources)

    @app.post("/api/account/handle-variants", dependencies=protected)
    def account_handle_variants(body: HandlePreviewIn):
        return {"handles": board.account_handle_variants(body.name)}

    @app.post("/api/cases/{case_id}/account-checks", dependencies=protected)
    def account_checks(case_id: str, body: AccountDiscoveryIn):
        return board.discover_accounts(case_id, body.name, body.handles, body.sites)

    @app.post("/api/cases/{case_id}/public-profiles/import", dependencies=protected, status_code=201)
    def import_public_profile(case_id: str, body: ProfileImportIn):
        return board.import_public_profile(case_id, body.name, body.profile_url,
                                           body.source_url, body.note)

    @app.post("/api/cases/{case_id}/photos", dependencies=protected, status_code=201)
    async def add_photo(case_id: str, file: UploadFile = File(...)):
        data = await file.read(MAX_PHOTO_BYTES + 1)
        await file.close()
        return board.add_photo(case_id, file.filename or "photo", data)

    @app.post("/api/cases/{case_id}/videos", dependencies=protected, status_code=201)
    async def add_video(case_id: str, file: UploadFile = File(...)):
        data = await file.read(MAX_VIDEO_BYTES + 1)
        await file.close()
        return board.add_video(case_id, file.filename or "video", data)

    @app.get("/api/videos/{video_id}", dependencies=protected)
    def get_video(video_id: str):
        video = board.store.get_video(video_id)
        if not video:
            raise KeyError("Video not found")
        return video

    @app.get("/api/videos/{video_id}/file", dependencies=protected)
    def video_file(video_id: str):
        video = board.store.get_video(video_id)
        if not video:
            raise KeyError("Video not found")
        return FileResponse(board.video_path(video_id), media_type=video["mime"],
                            filename=video["original_name"])

    @app.delete("/api/videos/{video_id}", dependencies=protected)
    def delete_video(video_id: str):
        board.delete_video(video_id)
        return {"ok": True, "sampled_frames_retained": True}

    @app.get("/api/photos/{photo_id}", dependencies=protected)
    def get_photo(photo_id: str):
        photo = board.store.get_photo(photo_id)
        if not photo:
            raise KeyError("Photo not found")
        return photo

    @app.patch("/api/photos/{photo_id}", dependencies=protected)
    def update_photo(photo_id: str, body: PhotoPatch):
        return board.store.update_photo(photo_id, body.display_name, body.notes)

    @app.get("/api/photos/{photo_id}/file", dependencies=protected)
    def photo_file(photo_id: str):
        photo = board.store.get_photo(photo_id)
        if not photo:
            raise KeyError("Photo not found")
        return FileResponse(board.photo_path(photo_id), media_type=photo["mime"],
                            filename=photo["original_name"])

    @app.get("/api/photos/{photo_id}/oriented-image", dependencies=protected)
    def oriented_photo(photo_id: str):
        if not board.store.get_photo(photo_id):
            raise KeyError("Photo not found")
        with Image.open(board.photo_path(photo_id)) as original:
            oriented = ImageOps.exif_transpose(original).convert("RGB")
            output = io.BytesIO()
            oriented.save(output, format="JPEG", quality=85)
        return Response(output.getvalue(), media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    @app.delete("/api/photos/{photo_id}", dependencies=protected)
    def delete_photo(photo_id: str):
        board.delete_photo(photo_id)
        return {"ok": True}

    @app.post("/api/photos/{photo_id}/predict", dependencies=protected)
    def predict(photo_id: str):
        return board.predict_photo(photo_id)

    @app.post("/api/photos/{photo_id}/predict-geoclip", dependencies=protected)
    def predict_geoclip(photo_id: str):
        return board.predict_geoclip_photo(photo_id)

    @app.post("/api/photos/{photo_id}/predict-plonk", dependencies=protected)
    def predict_plonk(photo_id: str):
        return board.predict_plonk_photo(photo_id)

    @app.post("/api/photos/{photo_id}/analyze", dependencies=protected)
    def reanalyze(photo_id: str):
        return board.reanalyze_photo(photo_id)

    @app.post("/api/photos/{photo_id}/inspect", dependencies=protected)
    def inspect(photo_id: str):
        return board.inspect_photo(photo_id)

    @app.get("/api/photos/{photo_id}/visual-clues", dependencies=protected)
    def visual_clues(photo_id: str):
        return board.store.list_visual_clues(photo_id)

    @app.patch("/api/visual-clues/{clue_id}/review", dependencies=protected)
    def review_visual_clue(clue_id: str, body: ReviewIn):
        return board.store.set_visual_clue_review(clue_id, body.status)

    @app.get("/api/photos/{photo_id}/clues/phrases", dependencies=protected)
    def photo_search_phrases(photo_id: str):
        return board.photo_search_phrases(photo_id)

    @app.post("/api/photos/{photo_id}/clues/search", dependencies=protected)
    def search_photo_clues(photo_id: str, body: PlacePhraseSelection | None = None):
        return board.search_photo_clues(photo_id, body.phrases if body else None,
                                        body.sources if body else None)

    @app.post("/api/photos/{photo_id}/street-references", dependencies=protected)
    def street_references(photo_id: str, body: StreetReferenceIn):
        return board.search_street_references(photo_id, body.location_id, body.radius_km)

    @app.post("/api/photos/{photo_id}/locations", dependencies=protected, status_code=201)
    def add_location(photo_id: str, body: LocationIn):
        return board.store.add_location(photo_id, body.latitude, body.longitude,
                                        "manual", body.label, evidence=body.evidence)

    @app.patch("/api/locations/{location_id}/review", dependencies=protected)
    def review_location(location_id: str, body: ReviewIn):
        return board.store.set_location_review(location_id, body.status)

    @app.post("/api/photos/{photo_id}/solar-checks", dependencies=protected, status_code=201)
    def add_solar_check(photo_id: str, body: SolarCheckIn):
        return board.store.add_solar_check(photo_id, body.captured_at, body.capture_time_source,
            body.object_height, body.shadow_length, body.time_uncertainty_minutes,
            body.shadow_azimuth_deg, body.direction_source, body.tolerance_deg, body.annotation)

    @app.delete("/api/solar-checks/{check_id}", dependencies=protected)
    def delete_solar_check(check_id: str):
        board.store.delete_solar_check(check_id)
        return {"ok": True}

    @app.get("/api/cases/{case_id}/bundle", dependencies=protected)
    def bundle(case_id: str):
        with tempfile.NamedTemporaryFile(suffix=".zip", dir=board.store.root, delete=False) as handle:
            destination = Path(handle.name)
        try:
            board.export_bundle(case_id, destination)
        except BaseException:
            destination.unlink(missing_ok=True)
            raise
        return FileResponse(destination, media_type="application/zip",
                            filename=f"osint-pinboard-{case_id[:8]}.zip",
                            background=BackgroundTask(destination.unlink, missing_ok=True))

    @app.get("/", include_in_schema=False)
    def frontend():
        if not (web_dir / "index.html").is_file():
            raise HTTPException(404, "Frontend build is missing; run npm install && npm run build in frontend/")
        return FileResponse(web_dir / "index.html", media_type="text/html")

    @app.get("/earth-surface.webp", include_in_schema=False)
    def earth_texture():
        if not (web_dir / "earth-surface.webp").is_file():
            raise HTTPException(404, "Earth texture is missing")
        return FileResponse(web_dir / "earth-surface.webp", media_type="image/webp")

    @app.get("/earth-surface.jpg", include_in_schema=False)
    def old_earth_texture():
        return RedirectResponse("/earth-surface.webp")

    @app.get("/favicon.svg", include_in_schema=False)
    def favicon():
        if not (web_dir / "favicon.svg").is_file():
            raise HTTPException(404, "Frontend icon is missing")
        return FileResponse(web_dir / "favicon.svg", media_type="image/svg+xml")

    if (web_dir / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=web_dir / "assets"), name="frontend-assets")

    return app
