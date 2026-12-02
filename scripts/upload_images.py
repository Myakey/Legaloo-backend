"""Upload the lesson illustrations to Cloudinary, organised like the modules.

    uv run python scripts/upload_images.py [--seed PATH] [--images DIR] [--dry-run] [--force]

Defaults: --seed temps/materi-seed.json, --images temps/ilustrasi. Needs
CLOUDINARY_CLOUD_NAME, CLOUDINARY_API_KEY and CLOUDINARY_API_SECRET in .env.

Every `imagePath` in materi-seed.json (e.g. "sd/bab3/u2-menyeberang.png") becomes
the public id "legaloo/lesson-illustrations/sd/bab3/u2-menyeberang", in the Media
Library folder legaloo/lesson-illustrations/sd/bab3. So the folders follow
jenjang -> bab, and the file name says the unit (u2 = illustration page,
u3-qN = quiz question N, u5-qN = exam question N). Each upload is tagged
(legaloo, sd, sd-bab3, u2) and carries the seed's alt text and caption as context.

Writes db/illustrations.json: imagePath -> {url, md5, width, height, bytes}. The
future seed_materi.py turns each imagePath into that url (imageUrl). Re-running
is safe: files whose md5 matches the manifest are skipped (--force re-uploads).
"""

import argparse
import asyncio
import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Any

import httpx

from legaloo.core.config import get_settings

ROOT = Path(__file__).resolve().parent.parent
PREFIX = "legaloo/lesson-illustrations"
MANIFEST = ROOT / "db" / "illustrations.json"
_CONCURRENCY = 4


def seed_images(seed: dict[str, Any]) -> dict[str, dict[str, str]]:
    """imagePath -> {alt, caption} for every step that has a picture."""
    found: dict[str, dict[str, str]] = {}
    for jenjang in seed["educationLevels"]:
        for course in jenjang["courses"]:
            for level in course["levels"]:
                for step in level["steps"]:
                    c = step.get("content") or {}
                    path = c.get("imagePath")
                    if path:
                        found[path] = {
                            "alt": c.get("alt") or c.get("imageBrief") or "",
                            "caption": c.get("caption") or "",
                        }
    return found


def tags_for(path: str) -> str:
    # "sd/bab3/u5-q6-dilarang-parkir.png" -> legaloo,sd,sd-bab3,u5
    jenjang, bab, name = path.split("/")
    return ",".join(["legaloo", jenjang, f"{jenjang}-{bab}", name.split("-")[0]])


def _ctx(value: str) -> str:
    return value.replace("\\", "").replace("|", "\\|").replace("=", "\\=")[:900]


def sign(params: dict[str, str], secret: str) -> str:
    """Cloudinary signature: sha1 of the sorted params joined with & plus the secret."""
    payload = "&".join(f"{k}={params[k]}" for k in sorted(params))
    return hashlib.sha1((payload + secret).encode()).hexdigest()


async def upload(
    client: httpx.AsyncClient, path: str, file: Path, meta: dict[str, str]
) -> dict[str, Any]:
    s = get_settings()
    public_id = f"{PREFIX}/{path.removesuffix('.png')}"
    params = {
        "public_id": public_id,
        "asset_folder": public_id.rsplit("/", 1)[0],
        "overwrite": "true",
        "invalidate": "true",
        "tags": tags_for(path),
        "context": f"alt={_ctx(meta['alt'])}|caption={_ctx(meta['caption'])}",
        "timestamp": str(int(time.time())),
    }
    data = {
        **params,
        "api_key": s.cloudinary_api_key,
        "signature": sign(params, s.cloudinary_api_secret),
    }
    url = f"https://api.cloudinary.com/v1_1/{s.cloudinary_cloud_name}/image/upload"
    for attempt in range(3):
        r = await client.post(
            url, data=data, files={"file": (file.name, file.read_bytes(), "image/png")}
        )
        if r.status_code < 500 and r.status_code != 429:
            break
        await asyncio.sleep(2 * (attempt + 1))
    if r.status_code != 200:
        raise RuntimeError(f"{path}: HTTP {r.status_code} {r.text[:300]}")
    return r.json()


async def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--seed", default=str(ROOT / "temps" / "materi-seed.json"))
    ap.add_argument("--images", default=str(ROOT / "temps" / "ilustrasi"))
    ap.add_argument(
        "--dry-run", action="store_true", help="check files, upload nothing"
    )
    ap.add_argument("--force", action="store_true", help="re-upload unchanged files")
    args = ap.parse_args()

    images = Path(args.images)
    wanted = seed_images(json.loads(Path(args.seed).read_text(encoding="utf-8")))
    on_disk = {p.relative_to(images).as_posix() for p in images.rglob("*.png")}
    missing = sorted(set(wanted) - on_disk)
    unused = sorted(on_disk - set(wanted))
    print(f"seed references {len(wanted)} images, {len(on_disk)} PNGs on disk")
    for p in unused:
        print(f"  not in the seed (skipped): {p}")
    if missing:
        for p in missing:
            print(f"  MISSING file for imagePath: {p}")
        sys.exit("fix the missing files first")

    manifest: dict[str, Any] = (
        json.loads(MANIFEST.read_text()) if MANIFEST.exists() else {}
    )
    todo = []
    for path in sorted(wanted):
        md5 = hashlib.md5((images / path).read_bytes()).hexdigest()
        if not args.force and manifest.get(path, {}).get("md5") == md5:
            continue
        todo.append((path, md5))
    print(f"{len(todo)} to upload, {len(wanted) - len(todo)} unchanged")
    if args.dry_run or not todo:
        return

    s = get_settings()
    if not (
        s.cloudinary_cloud_name and s.cloudinary_api_key and s.cloudinary_api_secret
    ):
        sys.exit(
            "set CLOUDINARY_CLOUD_NAME, CLOUDINARY_API_KEY, CLOUDINARY_API_SECRET in .env"
        )

    sem = asyncio.Semaphore(_CONCURRENCY)
    failed: list[str] = []

    async with httpx.AsyncClient(timeout=60) as client:

        async def one(path: str, md5: str) -> None:
            async with sem:
                try:
                    res = await upload(client, path, images / path, wanted[path])
                except (httpx.HTTPError, RuntimeError) as e:  # report, carry on
                    failed.append(path)
                    print(f"  FAIL {e}")
                    return
            manifest[path] = {
                "url": res["secure_url"],
                "md5": md5,
                "width": res.get("width"),
                "height": res.get("height"),
                "bytes": res.get("bytes"),
            }
            print(f"  ok   {path}")

        await asyncio.gather(*(one(p, m) for p, m in todo))

    # Keep only images the seed still uses, in a stable order.
    manifest = {p: manifest[p] for p in sorted(manifest) if p in wanted}
    MANIFEST.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    print(f"wrote {MANIFEST.relative_to(ROOT)} ({len(manifest)} images)")
    if failed:
        sys.exit(f"{len(failed)} uploads failed; re-run to retry them")


if __name__ == "__main__":
    asyncio.run(main())
