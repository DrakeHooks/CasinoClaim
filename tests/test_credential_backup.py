import importlib.util
from pathlib import Path
import stat
import subprocess
import tempfile
import unittest
from unittest.mock import patch


spec = importlib.util.spec_from_file_location("credential_backup", Path(__file__).resolve().parents[1] / "ops/backup-credentials.py")
backup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(backup)
FIXTURE_PUBLIC_RECIPIENT = "age1" + "q" * 58


class BackupTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.source = self.root / ".env"
        self.source.write_bytes(b"LOGIN=fixture:secret\n")
        self.target = self.root / "backup.age"

    def test_encryption_receives_source_by_descriptor_and_writes_owner_only(self):
        def fake_age(argv, **kwargs):
            self.assertEqual(argv, ["/usr/local/bin/age", "--encrypt", "--recipient", FIXTURE_PUBLIC_RECIPIENT])
            self.assertEqual(kwargs["stdin"].read(), b"LOGIN=fixture:secret\n")
            kwargs["stdout"].write(backup._AGE_MAGIC + b"ciphertext-fixture")
            return subprocess.CompletedProcess(argv, 0)

        with patch.object(backup.shutil, "which", return_value="/usr/local/bin/age"), patch.object(
            backup.subprocess, "run", side_effect=fake_age
        ):
            backup.backup(self.source, self.target, FIXTURE_PUBLIC_RECIPIENT)
        self.assertEqual(stat.S_IMODE(self.target.stat().st_mode), 0o600)
        self.assertEqual(self.target.read_bytes(), backup._AGE_MAGIC + b"ciphertext-fixture")
        self.assertEqual(self.source.read_bytes(), b"LOGIN=fixture:secret\n")
        self.assertEqual(set(self.root.iterdir()), {self.source, self.target})

    def test_failed_encryption_leaves_no_partial_files(self):
        def fake_age(argv, **kwargs):
            kwargs["stdout"].write(b"partial output")
            return subprocess.CompletedProcess(argv, 1)

        with patch.object(backup.shutil, "which", return_value="/usr/local/bin/age"), patch.object(
            backup.subprocess, "run", side_effect=fake_age
        ), self.assertRaises(backup.BackupError):
            backup.backup(self.source, self.target, FIXTURE_PUBLIC_RECIPIENT)
        self.assertEqual(set(self.root.iterdir()), {self.source})

    def test_refuses_existing_destination_and_nonpublic_key(self):
        self.target.write_bytes(b"retain")
        with patch.object(backup.subprocess, "run") as run:
            with self.assertRaises(backup.BackupError):
                backup.backup(self.source, self.target, FIXTURE_PUBLIC_RECIPIENT)
            with self.assertRaises(backup.BackupError):
                backup.backup(self.source, self.root / "next.age", "AGE-SECRET-KEY-1wrong")
            run.assert_not_called()
        self.assertEqual(self.target.read_bytes(), b"retain")

    @unittest.skipUnless(hasattr(backup.os, "O_NOFOLLOW"), "needs no-follow support")
    def test_rejects_symlink_source_without_running_age(self):
        link = self.root / "linked.env"
        link.symlink_to(self.source)
        with patch.object(backup.shutil, "which", return_value="/usr/local/bin/age"), patch.object(
            backup.subprocess, "run"
        ) as run, self.assertRaises(backup.BackupError):
            backup.backup(link, self.target, FIXTURE_PUBLIC_RECIPIENT)
        run.assert_not_called()
        self.assertFalse(self.target.exists())


class RuntimeCredentialReadTests(unittest.TestCase):
    def test_dashboard_reader_bounds_data_and_refuses_symlinks(self):
        from dashboard import server

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / ".env"
            self.assertEqual(server._read_env(source), "")
            source.write_text("LOGIN=fixture:secret\n")
            self.assertEqual(server._read_env(source), "LOGIN=fixture:secret\n")
            linked = root / "linked.env"
            linked.symlink_to(source)
            with self.assertRaises(OSError):
                server._read_env(linked)
            with patch.object(server, "MAX_ENV", 4), self.assertRaises(OSError):
                server._read_env(source)
