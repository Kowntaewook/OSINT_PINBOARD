"""Pin source and EXIF-free input bytes for the 12-photo Commons diagnostic cohort."""

from __future__ import annotations

import argparse
import hashlib
import html
import io
import json
import re
import time
from pathlib import Path
from urllib.parse import quote

import httpx
from PIL import Image, ImageOps


API = "https://commons.wikimedia.org/w/api.php"
USER_AGENT = "OSINTPinboardResearch/0.1 (public-photo validation)"


def fetch(client: httpx.Client, url: str, **kwargs) -> httpx.Response:
    for attempt in range(4):
        response = client.get(url, **kwargs)
        if response.status_code not in {429, 503} or attempt == 3:
            response.raise_for_status()
            return response
        time.sleep(5 * (attempt + 1))
    raise AssertionError("unreachable")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, default=Path("docs/public-photo-v2-plan.json"))
    parser.add_argument("--manifest", type=Path, default=Path("docs/public-photo-v2-manifest.json"))
    parser.add_argument("--image-dir", type=Path, default=Path("/private/tmp/osint-public-photo-v2"))
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    if len(plan) != 12 or len({row["title"] for row in plan}) != 12:
        raise ValueError("Expected twelve distinct, preselected Commons titles")
    prior = set()
    for old in ("geoclip-evaluation-manifest.json", "geoclip-holdout-manifest.json"):
        prior.update(row["title"] for row in json.loads((args.plan.parent / old).read_text(encoding="utf-8")))
    if prior.intersection(row["title"] for row in plan):
        raise ValueError("A photo was used in an earlier Commons model evaluation")
    args.image_dir.mkdir(parents=True, exist_ok=True)
    titles = "|".join(row["title"] for row in plan)
    params = {"action": "query", "format": "json", "prop": "imageinfo|revisions",
              "iiprop": "url|extmetadata|size", "iiurlwidth": 960,
              "rvprop": "ids|content", "rvslots": "main", "titles": titles}
    with httpx.Client(timeout=45, headers={"User-Agent": USER_AGENT}) as client:
        pages = fetch(client, API, params=params).json()["query"]["pages"].values()
        by_title = {page["title"]: page for page in pages}
        rows = []
        for sample in plan:
            page = by_title[sample["title"]]
            info = page["imageinfo"][0]
            code = page["revisions"][0]["slots"]["main"]["*"]
            camera_template = re.search(r"\{\{location(?: dec)?\s*\|[^}\n]+", code, re.I)
            if not camera_template:
                raise ValueError(f"{sample['title']} has no explicit camera Location template")
            license_name = info["extmetadata"]["LicenseShortName"]["value"]
            if not license_name.startswith(("CC BY", "CC0")):
                raise ValueError(f"{sample['title']} lacks an expected reusable license")
            thumbnail = info["thumburl"]
            source = fetch(client, thumbnail).content
            source_sha = hashlib.sha256(source).hexdigest()
            path = args.image_dir / f"{sample['id']}.jpg"
            with Image.open(io.BytesIO(source)) as source_image:
                image = ImageOps.exif_transpose(source_image).convert("RGB")
                image.save(path, format="JPEG", quality=92, exif=b"")
                width, height = image.size
            input_sha = hashlib.sha256(path.read_bytes()).hexdigest()
            with Image.open(path) as clean:
                if clean.getexif():
                    raise ValueError(f"{sample['id']} retained EXIF")
            creator = info["extmetadata"].get("Artist", {}).get("value", "")
            creator = html.unescape(re.sub("<[^>]*>", "", creator)).strip()
            rows.append({**sample, "page_url": "https://commons.wikimedia.org/wiki/" +
                         quote(sample["title"].replace(" ", "_"), safe=":,_()-"),
                         "page_id": page["pageid"], "page_revision": page["revisions"][0]["revid"],
                         "license": license_name, "creator": creator,
                         "coord_type": "camera", "camera_template": camera_template.group(0) + "}}",
                         "width": width, "height": height, "source_sha256": source_sha,
                         "input_sha256": input_sha, "thumbnail_url": thumbnail})
            print(f"{sample['id']}: {sample['title']} {width}x{height} {input_sha[:12]}", flush=True)
            time.sleep(0.5)
    args.manifest.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
