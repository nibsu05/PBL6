from contextlib import redirect_stdout
import hashlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock, patch
from zipfile import ZipFile

from scripts import station_web_setup as setup


class StationWebSetupTests(TestCase):
    def test_package_uses_only_expected_files_and_minimal_inventory(self):
        with TemporaryDirectory() as directory:
            root = Path(directory) / "project"
            output = Path(directory) / "private"
            data = root / "data/operational"
            replay = data / "demo/sample.json"
            replay.parent.mkdir(parents=True)
            replay.write_text("{}")
            model = data / "day/models/B.joblib"
            model.parent.mkdir(parents=True)
            model.write_bytes(b"model")
            groups = data / "vrain/groups_modern_current_private.json"
            groups.parent.mkdir()
            groups.write_text('{"sensitive":"private"}')
            for name in ("session.dpapi", "accounts.sqlite", "push_vapid.json", "authorized_account.dpapi"):
                (data / name).write_bytes(b"private")
            with (patch.multiple(setup, ROOT=root, DATA=data, REPLAY=[replay], GROUPS=groups,
                                 DISPLAY=data / "web/display.json"),
                  patch.object(setup, "check"), patch.object(setup, "live_files", return_value=[model]),
                  patch("src.gfs_window_live.source_context", return_value=(None, None, "org")),
                  redirect_stdout(io.StringIO())):
                with self.assertRaises(ValueError):
                    setup.pack(root / "public")
                setup.pack(output)
                with self.assertRaises(FileExistsError):
                    setup.pack(output)

            with ZipFile(output / "PBL6_WEB_DATA.zip") as z:
                self.assertEqual(z.namelist(), ["data/operational/demo/sample.json"])
            with ZipFile(output / "PBL6_WEB_LIVE.zip") as z:
                group_key = groups.relative_to(root).as_posix()
                self.assertEqual(set(z.namelist()), {group_key, "data/operational/day/models/B.joblib",
                                                      "data/operational/web/display.json"})
                self.assertEqual(json.loads(z.read(group_key)), [{"groupOrgUuid": "org", "stats": [{"groupId": 29}]}])
            hashes = (output / "SHA256SUMS.txt").read_text().splitlines()
            self.assertEqual(len(hashes), 2)
            for entry in hashes:
                digest, name = entry.split()
                self.assertEqual(hashlib.sha256((output / name).read_bytes()).hexdigest(), digest)

    def test_login_checks_group_and_requires_opt_in_to_store_account(self):
        terminal = MagicMock(platform="win32")
        terminal.stdin.isatty.return_value = True
        with (TemporaryDirectory() as d, patch.multiple(setup, VRAIN=Path(d), DAILY=Path(d), sys=terminal),
              patch("builtins.input", return_value="operator"), patch.object(setup, "getpass", return_value="example"),
              patch("src.vrain_download.login"), patch("src.vrain_download.save_session") as save,
              patch("src.vrain_download._dpapi", return_value=b"protected") as protect,
              patch("src.gfs_window_live.source_context", return_value=(None, None, "authorized")),
              patch("src.vrain_station_hours.fetch_station_inventory") as inventory,
              redirect_stdout(io.StringIO())):
            account = Path(d) / "live/authorized_account.dpapi"
            inventory.return_value = [{"groupOrgUuid": "other", "stats": [{"groupId": 29}]}]
            with self.assertRaises(RuntimeError):
                setup.sign_in(True)
            save.assert_not_called()
            protect.assert_not_called()
            inventory.return_value[0]["groupOrgUuid"] = "authorized"
            setup.sign_in(False)
            save.assert_called_once()
            self.assertFalse(account.exists())
            setup.sign_in(True)
            self.assertEqual(account.read_bytes(), b"protected")
