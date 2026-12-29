"""Notify Telegram only of new, actually published Wardrobely look images."""
from datetime import datetime
import hashlib
import json
import mimetypes
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
from urllib import error, request
from uuid import uuid4
from zoneinfo import ZoneInfo

WORK = Path(".telegram-delivery")
SITE_URL = "https://naamabedev2.github.io/wardrobely-demo/"
CAPTION = "בוקר טוב ☀️\n" + SITE_URL
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}
SHA = re.compile(r"[0-9a-f]{40}")


def israel_date():
    return datetime.now(ZoneInfo("Asia/Jerusalem")).date().isoformat()


def git(*args):
    # Arguments are supplied as a list, never interpreted by a shell.
    return subprocess.check_output(["git", *args], stderr=subprocess.DEVNULL)


def event_range(env):
    """Use the entire push, not just the latest commit's parent."""
    if env.get("GITHUB_EVENT_NAME") == "push":
        before, after = env.get("PUSH_BEFORE", ""), env.get("EVENT_SHA", "")
    elif env.get("GITHUB_EVENT_NAME") in ("schedule", "workflow_dispatch"):
        # Optional in-workflow generator: only its own committed changes count.
        before, after = env.get("INITIAL_SHA", ""), env.get("PUBLISHED_SHA", "")
    else:
        return None
    if not SHA.fullmatch(before) or not SHA.fullmatch(after):
        raise ValueError("Missing or invalid event commit SHA.")
    if before == "0" * 40 or before == after:
        return None
    return before, after


def is_look_path(value, day):
    if not isinstance(value, str):
        return False
    path = PurePosixPath(value)
    return (
        len(path.parts) == 3
        and path.parts[:2] == ("archive", day)
        and path.as_posix() == value
        and path.name not in (".", "..")
        and path.suffix.lower() in IMAGE_SUFFIXES
        and not path.name.startswith(".")
    )


def select_new_looks(before, after, published, day):
    if not all(SHA.fullmatch(sha) for sha in (before, after, published)):
        raise ValueError("Invalid commit SHA.")
    if git("rev-parse", "HEAD").decode().strip() != published:
        raise ValueError("Not checked out at the exact published commit.")
    changed = {
        p.decode("utf-8")
        for p in git(
            "diff", "--name-only", "-z", "--diff-filter=AM", "--find-renames=100%",
            before, after, "--", f"archive/{day}/"
        ).split(b"\x00") if p
    }
    changed = {p for p in changed if is_look_path(p, day)}
    if not changed:
        return []
    archive = json.loads(Path("archive/index.json").read_text(encoding="utf-8"))
    entries = archive.get(day, [])
    if not isinstance(entries, list):
        raise ValueError("Invalid archive entry for today.")
    selected = []
    for entry in entries:
        path = entry.get("image") if isinstance(entry, dict) else None
        if not is_look_path(path, day) or path not in changed:
            continue
        # If a newer push already replaced this image, don't send stale content.
        source_blob = git("rev-parse", f"{after}:{path}").decode().strip()
        if not Path(path).is_file() or Path(path).is_symlink():
            continue
        deployed_blob = git("hash-object", "--", path).decode().strip()
        if source_blob != deployed_blob:
            continue
        file_hash = hashlib.sha256(Path(path).read_bytes()).hexdigest()
        if not any(item["path"] == path for item in selected):
            selected.append({"path": path, "sha256": file_hash})
    if len(selected) > 3:
        raise ValueError("More than three newly published looks; inspect the archive.")
    return selected


def prepare():
    day = israel_date()
    pair = event_range(os.environ)
    published = os.environ.get("PUBLISHED_SHA", "")
    selected = select_new_looks(*pair, published, day) if pair else []
    WORK.mkdir(exist_ok=True)
    manifest = {"date": day, "images": selected}
    data = json.dumps(manifest, ensure_ascii=False, sort_keys=True).encode()
    (WORK / "manifest.json").write_bytes(data)
    # Same date, filenames and image bytes -> same receipt key on a rerun.
    key = "wardrobely-telegram-v1-" + hashlib.sha256(data).hexdigest()
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.write(f"count={len(selected)}\ncache_key={key}\n")
    print(f"{day}: {len(selected)} newly published look image(s).")


def build_payload(chat_id, paths):
    if len(paths) == 1:
        return "sendPhoto", {"chat_id": chat_id, "caption": CAPTION}, {"photo": paths[0]}
    if len(paths) in (2, 3):
        media = [
            {"type": "photo", "media": f"attach://photo{i}", **({"caption": CAPTION} if i == 0 else {})}
            for i in range(len(paths))
        ]
        return "sendMediaGroup", {"chat_id": chat_id, "media": json.dumps(media, ensure_ascii=False)}, {
            f"photo{i}": path for i, path in enumerate(paths)
        }
    raise ValueError("Expected one to three new images.")


def multipart(fields, files):
    boundary = uuid4().hex
    body = bytearray()
    for name, value in fields.items():
        body.extend(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n".encode())
        body.extend(value.encode("utf-8"))
        body.extend(b"\r\n")
    for name, path in files.items():
        path = Path(path)
        if path.stat().st_size > 10 * 1024 * 1024:
            raise ValueError("Telegram photo exceeds the 10 MB limit.")
        # Use fixed attachment names, not untrusted names in HTTP headers.
        ext = path.suffix.lower()
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        body.extend(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"; filename=\"{name}{ext}\"\r\n"
            f"Content-Type: {mime}\r\n\r\n".encode()
        )
        body.extend(path.read_bytes())
        body.extend(b"\r\n")
    body.extend(f"--{boundary}--\r\n".encode())
    return bytes(body), f"multipart/form-data; boundary={boundary}"


def telegram_request(token, method, fields, files):
    body, content_type = multipart(fields, files)
    req = request.Request(
        f"https://api.telegram.org/bot{token}/{method}",
        data=body, headers={"Content-Type": content_type}, method="POST"
    )
    try:
        with request.urlopen(req, timeout=60) as response:
            result = json.load(response)
    except error.HTTPError as exc:
        # Avoid printing Telegram's raw response or the token-containing URL.
        raise RuntimeError(f"Telegram rejected the request (HTTP {exc.code}). Check bot permissions and chat ID.") from None
    except (error.URLError, TimeoutError, OSError, ValueError):
        raise RuntimeError("Telegram response was unavailable or invalid; delivery could be uncertain.") from None
    if not isinstance(result, dict) or result.get("ok") is not True:
        raise RuntimeError("Telegram did not confirm successful delivery.")
    return result["result"]


def send():
    manifest = json.loads((WORK / "manifest.json").read_text(encoding="utf-8"))
    if manifest["date"] != israel_date():
        print("The prepared looks are no longer for today. Skipping.")
        return
    paths = []
    for item in manifest["images"]:
        path = item["path"]
        if not is_look_path(path, manifest["date"]) or Path(path).is_symlink():
            raise ValueError("Invalid look path.")
        if hashlib.sha256(Path(path).read_bytes()).hexdigest() != item["sha256"]:
            raise ValueError("Image changed after detection.")
        paths.append(path)
    if not paths:
        print("No new looks. Skipping Telegram.")
        return
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat:
        raise ValueError("Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in GitHub Actions secrets.")
    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token):
        raise ValueError("TELEGRAM_BOT_TOKEN has an invalid format.")
    method, fields, files = build_payload(chat, paths)
    result = telegram_request(token, method, fields, files)
    if len(paths) > 1 and (not isinstance(result, list) or len(result) != len(paths)):
        raise RuntimeError("Telegram did not confirm every album photo.")
    if len(paths) == 1 and not isinstance(result, dict):
        raise RuntimeError("Telegram did not confirm the photo.")
    (WORK / "receipt").write_text("delivered\n", encoding="utf-8")
    print(f"Telegram confirmed delivery of {len(paths)} photo(s).")


def main():
    try:
        if len(sys.argv) != 2 or sys.argv[1] not in ("prepare", "send"):
            raise ValueError("Usage: notify_telegram.py prepare|send")
        {"prepare": prepare, "send": send}[sys.argv[1]]()
    except (ValueError, RuntimeError, KeyError, OSError, subprocess.CalledProcessError) as exc:
        # Do not emit raw exceptions from network requests or their token-containing URLs.
        if isinstance(exc, (ValueError, RuntimeError)):
            print(f"Telegram notification failed: {exc}", file=sys.stderr)
        else:
            print("Telegram notification failed: missing or unreadable archive, event or delivery data.", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
