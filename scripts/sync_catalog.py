"""Rebuild the site's indexes from actual images; sidecar JSON is optional."""
from pathlib import Path
from datetime import date
import json

ROOT = Path(__file__).resolve().parents[1]
CATEGORIES = {"shirts": "חולצה", "pants": "מכנסיים", "shoes": "נעליים", "coats": "מעיל"}
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


def images(folder):
    return sorted(
        (p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS),
        key=lambda p: p.name.casefold(),
    )


def metadata(image):
    sidecar = image.with_suffix(".json")
    if not sidecar.exists():
        return {}
    with sidecar.open(encoding="utf-8") as source:
        value = json.load(source)
    if not isinstance(value, dict):
        raise ValueError(f"{sidecar}: expected a JSON object")
    return value


def display_name(image):
    return image.stem.replace("_", " ").replace("-", " ")


def rel(path):
    return path.relative_to(ROOT).as_posix()


def dump(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sync():
    catalog = []
    for category, default in CATEGORIES.items():
        for image in images(ROOT / "wardrobe" / category):
            meta = metadata(image)
            catalog.append({
                "id": f"{category}/{image.name}",
                "category": category,
                "image": rel(image),
                "name": meta.get("name") or display_name(image),
                "description": meta.get("description") or default,
            })
    archive = {}
    for folder in sorted((ROOT / "archive").iterdir()):
        if not folder.is_dir():
            continue
        try:
            if date.fromisoformat(folder.name).isoformat() != folder.name:
                continue
        except ValueError:
            continue
        looks = []
        for i, image in enumerate(images(folder), 1):
            meta = metadata(image)
            looks.append({
                "image": rel(image),
                "title": meta.get("title") or f"לוק {i}",
                "description": meta.get("description", ""),
                "items": meta.get("items", []),
            })
        if looks:
            archive[folder.name] = looks
    dump(ROOT / "wardrobe" / "catalog.json", catalog)
    dump(ROOT / "archive" / "index.json", archive)
    return catalog, archive


if __name__ == "__main__":
    catalog, archive = sync()
    print(f"Indexed {len(catalog)} garments and {len(archive)} archive days.")
