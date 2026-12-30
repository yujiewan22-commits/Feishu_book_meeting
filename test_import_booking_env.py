import stat
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from dotenv import dotenv_values

from import_booking_env import migrate


class BookingMigrationTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "booking").mkdir()
        (self.root / ".env.example").write_text("LARK_CLI=lark-cli\nFEISHU_BITABLE_ACHENG_URL=\n")
        self.source = self.root / "old.env"
        self.source.write_text(
            "APP_ID_A=appA\nAPP_SECRET_A=secretA\nAPP_ID_B=appB\nAPP_SECRET_B=secretB\n"
            "DIFY_API_URL=http://localhost:8088/custom/v1/workflows/run\n"
            "DIFY_API_KEY=\"key's # literal \u0024{VALUE}\"\nB_TENANT_ID=tenantB\n"
            "ALLOW_ATTENDEES_START=false\nUSER_ACCESS_TOKEN=excluded\n"
        )
        self.main = self.root / ".env"
        self.booking = self.root / "booking/.env"

    def test_migrate_and_repeat(self):
        original = self.source.read_bytes()
        migrate(self.source, self.root)
        main = dotenv_values(self.main, interpolate=False)
        self.assertEqual(main["FEISHU_APP_ID"], "appA")
        self.assertEqual(main["FEISHU_APP_SECRET"], "secretA")
        self.assertEqual(main["LARK_CLI"], ".tools/lark-cli")
        self.assertNotIn("DIFY_API_KEY", main)
        booking = dotenv_values(self.booking, interpolate=False)
        old = dotenv_values(self.source, interpolate=False)
        for key in ("DIFY_API_URL", "DIFY_API_KEY", "B_TENANT_ID", "ALLOW_ATTENDEES_START"):
            self.assertEqual(booking[key], old[key])
        self.assertNotIn("APP_SECRET_A", booking)
        for path in (self.main, self.booking):
            self.assertNotIn("excluded", path.read_text())
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        with self.main.open("a") as stream:
            stream.write("CUSTOM=preserved\n")
        migrate(self.source, self.root)
        migrate(self.source, self.root, check=True)
        self.assertEqual(dotenv_values(self.main)["CUSTOM"], "preserved")
        self.assertEqual(original, self.source.read_bytes())

    def test_conflict_stops_before_writing(self):
        self.booking.write_text("DIFY_API_KEY=existing\n")
        with self.assertRaisesRegex(ValueError, "DIFY_API_KEY") as error:
            migrate(self.source, self.root)
        self.assertNotIn("existing", str(error.exception))
        self.assertFalse(self.main.exists())
        self.assertEqual(self.booking.read_text(), "DIFY_API_KEY=existing\n")

    def test_check_is_read_only_and_dify_is_required(self):
        with self.assertRaises(ValueError):
            migrate(self.source, self.root, check=True)
        self.assertFalse(self.main.exists())
        self.source.write_text(self.source.read_text().replace("DIFY_API_URL=", "OTHER_URL="))
        with self.assertRaisesRegex(ValueError, "DIFY_API_URL"):
            migrate(self.source, self.root)
        self.assertFalse(self.main.exists())
        self.assertFalse(self.booking.exists())
