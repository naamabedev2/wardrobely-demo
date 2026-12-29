"""Offline tests; no real Telegram messages or credentials."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location(
    "notify_telegram", Path(__file__).resolve().parents[1] / "scripts" / "notify_telegram.py"
)
notify = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(notify)
DAY = "2026-12-29"
PREVIOUS_DAY = "2026-12-28"


def git(*args):
    return subprocess.check_output(["git", *args], stderr=subprocess.DEVNULL).decode().strip()


class NotificationTests(unittest.TestCase):
    def setUp(self):
        self.old_cwd = Path.cwd()
        self.temp = tempfile.TemporaryDirectory()
        os.chdir(self.temp.name)
        git("init")
        git("config", "user.email", "test@example.invalid")
        git("config", "user.name", "Wardrobely Test")
        self.write("archive/index.json", "{}")
        self.base = self.commit()

    def tearDown(self):
        os.chdir(self.old_cwd)
        self.temp.cleanup()

    def write(self, name, content):
        path = Path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.encode() if isinstance(content, str) else content)

    def commit(self):
        git("add", ".")
        git("commit", "-m", "Test commit")
        return git("rev-parse", "HEAD")

    def archive(self, count, day=DAY):
        images = []
        for i in range(1, count + 1):
            path = f"archive/{day}/look-{i}.jpg"
            self.write(path, f"photo-{i}")
            images.append({"image": path})
        self.write("archive/index.json", json.dumps({day: images}))
        return self.commit()

    def select(self, start, end, published=None):
        return notify.select_new_looks(start, end, published or end, DAY)

    def test_album_sizes(self):
        for count in (1, 2, 3):
            with self.subTest(count=count):
                git("reset", "--hard", self.base)
                head = self.archive(count)
                paths = [entry["path"] for entry in self.select(self.base, head)]
                self.assertEqual(len(paths), count)
                method, fields, files = notify.build_payload("123", paths)
                self.assertEqual(fields["chat_id"], "123")
                self.assertEqual(len(files), count)
                if count == 1:
                    self.assertEqual(method, "sendPhoto")
                    self.assertEqual(fields["caption"], notify.CAPTION)
                else:
                    self.assertEqual(method, "sendMediaGroup")
                    media = json.loads(fields["media"])
                    self.assertEqual(media[0]["caption"], notify.CAPTION)
                    self.assertTrue(all("caption" not in item for item in media[1:]))
                    self.assertEqual([m["media"] for m in media], [f"attach://photo{i}" for i in range(count)])
                body, content_type = notify.multipart(fields, files)
                self.assertIn(b"photo-1", body)
                self.assertIn(notify.CAPTION.encode("utf-8") if count == 1 else "בוקר טוב".encode(), body)
                self.assertIn("multipart/form-data; boundary=", content_type)

    def test_wardrobe_and_design_do_not_resend_existing_today(self):
        head = self.archive(3)
        self.write("wardrobe/shirts/new.jpg", b"shirt")
        self.write("assets/styles.css", "body {}")
        self.write(f"archive/{DAY}/look-1.json", "{}")
        changed = self.commit()
        self.assertEqual(self.select(head, changed), [])

    def test_older_archive_ignored(self):
        self.assertEqual(self.select(self.base, self.archive(2, PREVIOUS_DAY)), [])

    def test_deleted_and_unindexed_image_ignored(self):
        head = self.archive(3)
        Path(f"archive/{DAY}/look-1.jpg").unlink()
        self.write(f"archive/{DAY}/look-4.jpg", b"unindexed")
        changed = self.commit()
        self.assertEqual(self.select(head, changed), [])

    def test_exact_rename_is_not_a_new_image(self):
        head = self.archive(1)
        original = Path(f"archive/{DAY}/look-1.jpg")
        renamed = original.with_name("renamed.jpg")
        original.rename(renamed)
        self.write("archive/index.json", json.dumps({DAY: [{"image": renamed.as_posix()}]}))
        changed = self.commit()
        self.assertEqual(self.select(head, changed), [])

    def test_only_replaced_image_is_new(self):
        head = self.archive(3)
        self.write(f"archive/{DAY}/look-2.jpg", "replacement")
        changed = self.commit()
        self.assertEqual([x["path"] for x in self.select(head, changed)], [f"archive/{DAY}/look-2.jpg"])

    def test_multi_commit_push_and_exact_published_revision(self):
        first = self.archive(2)
        self.write("assets/styles.css", "body {}")
        last = self.commit()
        self.assertEqual(len(self.select(self.base, last)), 2)
        self.write(f"archive/{DAY}/look-1.jpg", "a newer replacement")
        new = self.commit()
        self.assertEqual([x["path"] for x in self.select(self.base, first, new)], [f"archive/{DAY}/look-2.jpg"])

    def test_send_uses_one_request_and_writes_receipt_only_on_success(self):
        head = self.archive(2)
        selected = self.select(self.base, head)
        notify.WORK.mkdir()
        (notify.WORK / "manifest.json").write_text(json.dumps({"date": DAY, "images": selected}))
        with patch.object(notify, "israel_date", return_value=DAY), patch.dict(
            os.environ, {"TELEGRAM_BOT_TOKEN": "123:FAKE_FOR_OFFLINE_TEST", "TELEGRAM_CHAT_ID": "456"}
        ):
            with patch.object(notify, "telegram_request", side_effect=RuntimeError("simulated failure")):
                with self.assertRaises(RuntimeError):
                    notify.send()
                self.assertFalse((notify.WORK / "receipt").exists())
            with patch.object(notify, "telegram_request", return_value=[{}, {}]) as api:
                notify.send()
                api.assert_called_once()
                self.assertEqual(api.call_args.args[1], "sendMediaGroup")
                self.assertTrue((notify.WORK / "receipt").exists())

    def test_event_range(self):
        self.assertIsNone(notify.event_range({"GITHUB_EVENT_NAME": "schedule", "INITIAL_SHA": self.base, "PUBLISHED_SHA": self.base}))
        head = self.archive(1)
        self.assertEqual(notify.event_range({"GITHUB_EVENT_NAME": "push", "PUSH_BEFORE": self.base, "EVENT_SHA": head}), (self.base, head))
        self.assertEqual(notify.event_range({"GITHUB_EVENT_NAME": "workflow_dispatch", "INITIAL_SHA": self.base, "PUBLISHED_SHA": head}), (self.base, head))
        self.assertIsNone(notify.event_range({"GITHUB_EVENT_NAME": "push", "PUSH_BEFORE": "0"*40, "EVENT_SHA": head}))


if __name__ == "__main__":
    unittest.main()
