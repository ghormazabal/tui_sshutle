"""Tests del vault en tempfile. No toca config/ssh/passwords real."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.core.password_vault import (
    PasswordVault,
    VaultAuthError,
    VaultCorruptError,
    VaultLockedError,
)
from src.core.secret_store import VaultLockedError as FacadeLocked
from src.core.tunnel_service import TunnelService


class VaultTempTest(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.dir = Path(self._td.name)
        self.path = self.dir / "passwords.vault"
        self.vault = PasswordVault(self.path)

    def tearDown(self) -> None:
        self.vault.lock()
        self._td.cleanup()

    def test_init_unlock_set_get(self) -> None:
        master = "master-unico-xyz-111"
        secret = "ssh-pass-unico-abc-222"
        self.vault.unlock(master, master)
        self.assertTrue(self.vault.exists())
        self.assertTrue(self.vault.is_unlocked())
        self.vault.set("demo-id", secret)
        self.assertEqual(self.vault.get("demo-id"), secret)
        self.assertTrue(self.vault.has("demo-id"))
        raw = self.path.read_text(encoding="utf-8")
        self.assertNotIn(master, raw)
        self.assertNotIn(secret, raw)
        self.assertNotIn("ssh-pass-unico", raw)
        envelope = json.loads(raw)
        self.assertEqual(envelope["kdf"], "scrypt")
        self.assertEqual(envelope["entry_count"], 1)

    def test_wrong_master_stays_locked(self) -> None:
        self.vault.unlock("right-master-aaa", "right-master-aaa")
        self.vault.set("t1", "hidden-secret-zzz")
        self.vault.lock()
        with self.assertRaises(VaultAuthError):
            self.vault.unlock("wrong-master-bbb")
        self.assertTrue(self.vault.is_locked())
        with self.assertRaises(VaultLockedError):
            self.vault.get("t1")

    def test_rekey(self) -> None:
        old, new, secret = "old-master-111", "new-master-222", "pw-rekey-333"
        self.vault.unlock(old, old)
        self.vault.set("tid", secret)
        self.vault.rekey(old, new, new)
        self.assertEqual(self.vault.get("tid"), secret)
        self.vault.lock()
        with self.assertRaises(VaultAuthError):
            self.vault.unlock(old)
        self.vault.unlock(new)
        self.assertEqual(self.vault.get("tid"), secret)
        raw = self.path.read_text(encoding="utf-8")
        self.assertNotIn(old, raw)
        self.assertNotIn(new, raw)
        self.assertNotIn(secret, raw)

    def test_corrupt_file(self) -> None:
        self.path.write_text("{not json", encoding="utf-8")
        os.chmod(self.path, 0o600)
        with self.assertRaises(VaultCorruptError):
            self.vault.unlock("anything-master")
        self.assertTrue(self.vault.is_locked())

    def test_create_requires_confirm(self) -> None:
        with self.assertRaises(Exception):
            self.vault.unlock("only-once")
        self.assertFalse(self.vault.exists())
        with self.assertRaises(Exception):
            self.vault.unlock("a", "b")
        self.assertFalse(self.vault.exists())


class Locked423Test(unittest.TestCase):
    @patch.object(
        TunnelService,
        "find_definition",
        return_value={"id": "demo", "remote": "host", "auth_mode": "password"},
    )
    @patch(
        "src.core.tunnel_service.set_password",
        side_effect=FacadeLocked("vault bloqueado"),
    )
    def test_set_password_423(self, _set, _find) -> None:
        ok, status, msg, payload = TunnelService.set_tunnel_password("demo", "s3cret-no-log")
        self.assertFalse(ok)
        self.assertEqual(status, 423)
        self.assertIn("vault bloqueado", msg.lower())
        self.assertNotIn("s3cret-no-log", msg)
        self.assertIsNone(payload)

    @patch.object(
        TunnelService,
        "find_definition",
        return_value={"id": "demo", "remote": "host", "auth_mode": "password"},
    )
    @patch(
        "src.core.tunnel_service.delete_password",
        side_effect=FacadeLocked("vault bloqueado"),
    )
    def test_delete_password_423(self, _delete, _find) -> None:
        ok, status, msg, payload = TunnelService.delete_tunnel_password("demo")
        self.assertFalse(ok)
        self.assertEqual(status, 423)
        self.assertIn("vault bloqueado", msg.lower())


if __name__ == "__main__":
    unittest.main()
