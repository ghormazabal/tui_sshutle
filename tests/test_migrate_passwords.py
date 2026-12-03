"""Migración plano→vault en un dir temporal. No usa config/ssh/passwords real."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.core.password_store import set_password as plain_set
from src.core.password_vault import PasswordVault
from src.core.secret_store import migrate_plaintext_to_vault


class MigrateTempTest(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.dir = Path(self._td.name)
        self.plain = self.dir / "passwords"
        self.plain.mkdir()
        os.chmod(self.plain, 0o700)
        self.vault_path = self.dir / "passwords.vault"
        self.vault = PasswordVault(self.vault_path)
        self.vault.unlock("mig-master-xyz", "mig-master-xyz")

    def tearDown(self) -> None:
        self.vault.lock()
        self._td.cleanup()

    def test_migrate_keeps_plaintext(self) -> None:
        plain_set("tid-one", "secret-one-aaa", base_dir=self.plain)
        plain_set("tid-two", "secret-two-bbb", base_dir=self.plain)
        self.assertTrue((self.plain / "tid-one").is_file())
        with patch("src.core.secret_store.get_vault", return_value=self.vault):
            result = migrate_plaintext_to_vault(
                passwords_dir=self.plain,
                delete_plaintext=False,
            )
        self.assertEqual(result["imported"], 2)
        self.assertEqual(result["deleted_plaintext"], 0)
        self.assertTrue((self.plain / "tid-one").is_file())
        self.assertTrue((self.plain / "tid-two").is_file())
        self.assertEqual(self.vault.get("tid-one"), "secret-one-aaa")
        self.assertEqual(self.vault.get("tid-two"), "secret-two-bbb")
        raw = self.vault_path.read_text(encoding="utf-8")
        self.assertNotIn("secret-one-aaa", raw)
        self.assertNotIn("secret-two-bbb", raw)
        self.assertNotIn("mig-master-xyz", raw)

    def test_delete_plaintext_only_with_flag(self) -> None:
        plain_set("tid-del", "secret-del-ccc", base_dir=self.plain)
        with patch("src.core.secret_store.get_vault", return_value=self.vault):
            migrate_plaintext_to_vault(passwords_dir=self.plain, delete_plaintext=True)
        self.assertFalse((self.plain / "tid-del").exists())
        self.assertEqual(self.vault.get("tid-del"), "secret-del-ccc")


if __name__ == "__main__":
    unittest.main()
