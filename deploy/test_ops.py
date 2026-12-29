"""Проверки восстановления, ротации и переходов состояния мониторинга."""

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import ops


class Operations(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        patches = patch.multiple(
            ops,
            ROOT=self.root,
            OPS=self.root,
            CONFIG=self.root,
            CURRENT=self.root,
            BACKUPS=self.root,
            DB=self.root / "data.sqlite",
        )
        patches.start()
        self.addCleanup(patches.stop)

    def test_release_rotation(self):
        releases=[]
        for n in range(7):
            folder=self.root/f"{n:012x}-abcdef01"
            folder.mkdir()
            (folder/"release.json").write_text(json.dumps({"sha":folder.name[:12]}))
            if releases:
                (folder/"parent").write_text(releases[-1].name)
            releases.append(folder)
        (self.root/"backup").mkdir()
        (self.root/"0123456789ab-abcdef12").mkdir()
        self.assertEqual(set(ops.obsolete_releases(self.root,releases[-1],releases[-2])),set(releases[:5]))
        self.assertEqual(set(ops.obsolete_releases(self.root,releases[-2],releases[-1])),set(releases[:5]))
        with self.assertRaises(ValueError):
            ops.obsolete_releases(self.root,releases[-1],self.root/"backup")

    def test_encrypted_export_requires_public_key(self):
        snapshot = self.root / "source.sqlite"
        snapshot.write_bytes(b"fixture")
        with patch.object(ops.subprocess, "run") as call:
            ops.encrypted_export(snapshot)
            call.assert_not_called()
            (self.root / "backup.age.pub").write_text("invalid")
            with self.assertRaises(ValueError):
                ops.encrypted_export(snapshot)
            call.assert_not_called()
            (self.root / "backup.age.pub").write_text("age1test")
            def encrypt(args, **kwargs):
                Path(args[4]).write_bytes(b"encrypted")
            call.side_effect = encrypt
            ops.encrypted_export(snapshot)
            self.assertEqual((self.root / "latest.sqlite.age").read_bytes(), b"encrypted")

    def test_pre_release_retention_keeps_rollback_and_emergency_files(self):
        names = [f"before-20261229T0000{second:02}000000Z.sqlite" for second in range(10)]
        for name in names:
            (self.root / name).touch()
        rollback = self.root / "0123456789ab-abcdef01.sqlite"
        emergency = self.root / "failed-20261229T000000000000Z.sqlite"
        rollback.touch()
        emergency.touch()
        ops.prune_pre_release_backups()
        self.assertEqual(sorted(path.name for path in self.root.glob("before-*")), names[3:])
        self.assertTrue(rollback.exists())
        self.assertTrue(emergency.exists())

    def test_only_active_releases_keep_named_snapshots(self):
        names = ["0123456789ab-abcdef01", "0123456789ab-abcdef02", "0123456789ab-abcdef03"]
        allowed = [self.root / (name + ".sqlite") for name in names]
        for snapshot in allowed:
            snapshot.touch()
        daily = self.root / "daily-20261229T000000000000Z.sqlite"
        daily.touch()
        ops.prune_named_release_backups(self.root / names[1], self.root / names[2])
        self.assertFalse(allowed[0].exists())
        self.assertTrue(all(path.exists() for path in [daily, *allowed[1:]]))

    def test_history_samples_once_per_quarter_hour(self):
        for tick in range(680):
            ops.record_resources(tick * 900, 1024, 0.4, 4096)
        ops.record_resources(679 * 900 + 5, 0, 0, 0)
        rows = json.loads((self.root / "resources.json").read_text())
        self.assertEqual(len(rows), 672)
        self.assertEqual(rows[-1], [679 * 900, 1024, 0.4, 4096])

    def test_backup_copies_committed_wal_and_keeps_seven(self):
        with closing(sqlite3.connect(ops.DB)) as con:
            con.execute("pragma journal_mode=wal")
            con.execute("create table alembic_version(version_num text)")
            con.execute("insert into alembic_version values ('v1')")
            con.commit()
            protected = ops.backup("before")
            for _ in range(8):
                snap = ops.backup()
        self.assertEqual(len(list(self.root.glob("daily-*.sqlite"))), 7)
        self.assertTrue(protected.exists())
        copy = self.root / "restore.sqlite"
        ops.copy_db(snap, copy, offline=True)
        with closing(sqlite3.connect(copy)) as db:
            self.assertEqual(
                db.execute("select * from alembic_version").fetchall(), [("v1",)]
            )
        marker = json.loads((self.root / "backup.json").read_text())
        self.assertEqual(marker["bytes"], snap.stat().st_size)

    def test_failed_backup_is_never_published(self):
        ops.DB.write_bytes(b"corrupt")
        with self.assertRaises(sqlite3.DatabaseError):
            ops.backup()
        self.assertFalse((self.root / "backup.json").exists())
        self.assertFalse(list(self.root.glob("daily-*")))

    def test_alert_deduplication(self):
        (self.root / "release.json").write_text(
            json.dumps({"origin": "https://mentor.example.org", "sha": "abcdef0"})
        )
        (self.root / "alert.url").write_text("https://hook.example.org/")
        with (
            patch.object(
                ops,
                "healthy",
                side_effect=[False, True, False, False, False, True, True],
            ),
            patch.object(ops, "request") as notify,
        ):
            for _ in range(7):
                ops.monitor()
        self.assertEqual(
            [json.loads(call.args[1])["event"] for call in notify.call_args_list],
            ["down", "recovered"],
        )

    def test_email_alert_transitions(self):
        (self.root / "alert.email").write_text("qa@example.org")
        (self.root / "prod.env").write_text(
            "RESEND_FROM_EMAIL=test@example.org\nRESEND_API_KEY=fixture"
        )
        (self.root / "release.json").write_text(
            json.dumps({"origin": "https://mentor.example.org", "sha": "abc"})
        )
        with (
            patch.object(ops, "healthy", side_effect=[False, False, False, True]),
            patch.object(ops, "request", return_value=b'{"id":"ok"}') as send,
        ):
            for _ in range(4):
                ops.monitor()
        messages = [json.loads(call.args[1]) for call in send.call_args_list]
        for call in send.call_args_list:
            self.assertEqual(call.args[0], "https://api.resend.com/emails")
            self.assertEqual(
                call.kwargs["headers"]["User-Agent"], "GupkaMentor-Monitor/1.0"
            )
        self.assertEqual(
            [msg["subject"] for msg in messages],
            ["GupkaMentor · Сайт недоступен", "GupkaMentor · Сайт снова доступен"],
        )
        self.assertEqual(messages[0]["to"], ["qa@example.org"])

    def test_reject_insecure_webhook_and_wrong_release(self):
        with self.assertRaises(ValueError):
            ops.request("http://hook.example.org")
        with patch.object(
            ops, "request", return_value=b'{"status":"ok","db":"ok","build_sha":"old"}'
        ):
            self.assertFalse(ops.healthy("https://mentor.example.org", "new"))
