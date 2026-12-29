"""Optional paid AI generation. Requires explicit configuration and an API key."""
from contextlib import ExitStack
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
from tempfile import TemporaryDirectory
import base64
import os
import random
import math
from sync_catalog import ROOT, sync, dump

ZONE = ZoneInfo("Asia/Jerusalem")


def select_combinations(catalog, day):
    pools = [[i for i in catalog if i["category"] == category]
             for category in ("shirts", "pants", "shoes", "coats")]
    if not all(pools[:3]):
        return []
    pools[3] = [None] + pools[3]  # A coat is optional.
    count = math.prod(len(pool) for pool in pools)
    if count < 3:
        return []
    combos = []
    for number in random.Random(day).sample(range(count), 3):
        outfit = []
        for pool in pools:
            number, index = divmod(number, len(pool))
            if pool[index] is not None:
                outfit.append(pool[index])
        combos.append(outfit)
    return combos


def generate():
    day = datetime.now(ZONE).date().isoformat()
    catalog, archive = sync()
    target = ROOT / "archive" / day
    if archive.get(day) or target.exists():
        print(f"{day}: existing archive detected; no overwrite or duplicate generation.")
        return
    combinations = select_combinations(catalog, day)
    if len(combinations) != 3:
        print("Need at least one shirt, one pair of pants, one pair of shoes, and 3 distinct combinations. No API calls made.")
        return
    if not os.environ.get("OPENAI_API_KEY"):
        print("OPENAI_API_KEY is not configured. No API calls made.")
        return

    from openai import OpenAI
    client = OpenAI(timeout=300, max_retries=0)
    model = os.environ.get("WARDROBELY_IMAGE_MODEL") or "gpt-image-2.5-flare"
    profile = ROOT / "profile" / "full-body.jpg"
    # Stage all 3 images before updating the archive, so a partial run is not displayed.
    with TemporaryDirectory(dir=ROOT / "archive") as temp:
        folder = Path(temp)
        for i, outfit in enumerate(combinations, 1):
            names = [item["name"] for item in outfit]
            labels = ["shirt/top", "pants", "shoes"] + (["coat"] if len(outfit) == 4 else [])
            descriptions = "; ".join(f"image {j+2}: {label}" for j, label in enumerate(labels))
            prompt = (
                "Create a single photorealistic, full-body front-facing fashion lookbook photograph. "
                "The first reference image is the exact character to dress. Preserve her face, hair, "
                "body proportions, skin tone and identity, and show her from head to shoes. "
                "Replace her clothing with the actual garment reference images, keeping their exact "
                "colors, fabrics, shapes, prints and details as closely as possible. "
                f"Garment references in order: {descriptions}. "
                "The first image's clothing is not a wardrobe reference. Use only the supplied garments "
                "and no invented accessories or additional layers. If a coat is not supplied do not add one. "
                "Neutral light studio background, natural lighting, portrait composition, no text, no collage."
            )
            with ExitStack() as stack:
                files = [stack.enter_context(profile.open("rb"))]
                files.extend(stack.enter_context((ROOT / item["image"]).open("rb")) for item in outfit)
                result = client.images.edit(
                    model=model, image=files, prompt=prompt,
                    size="1024x1536", quality="medium", output_format="jpeg",
                    output_compression=90, n=1,
                )
            content = base64.b64decode(result.data[0].b64_json, validate=True)
            if not content.startswith(b"\xff\xd8"):
                raise ValueError("Image API did not return JPEG data.")
            (folder / f"look-{i}.jpg").write_bytes(content)
            dump(folder / f"look-{i}.json", {
                "title": f"לוק {i}",
                "description": "הדמיית הלבשה שנוצרה באמצעות AI מהפריטים בארון.",
                "items": names,
            })
        folder.rename(target)
    sync()
    print(f"Saved 3 looks to archive/{day}/")


if __name__ == "__main__":
    generate()
