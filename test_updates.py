from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from updates import download, version, releases, BASE


class UpdateTests(TestCase):
    def test_numeric(self):
        self.assertGreater(version("v1.10.0"), version("v1.9.9"))
        self.assertFalse(version("v1.11.0-test"))

    @patch("updates.requests.get")
    def test_release_filter(self, get):
        asset = dict(
            browser_download_url=BASE + "/download/v2.0.0/RanobeStudio.exe",
            digest="sha256:" + "a" * 64,
            size=3,
        )
        release = dict(
            draft=False, prerelease=False, tag_name="v2.0.0", body="", assets=[asset]
        )
        get.return_value.json.return_value = [release]
        self.assertIn("v2.0.0", releases())
        for change in (
            dict(draft=True),
            dict(prerelease=True),
            dict(assets=[dict(asset, digest=None)]),
            dict(
                assets=[
                    dict(asset, browser_download_url="https://example.invalid/upload")
                ]
            ),
        ):
            get.return_value.json.return_value = [dict(release, **change)]
            with self.assertRaises(ValueError):
                releases()

    @patch("updates.requests.get")
    def test_verified_download(self, get):
        get.return_value.__enter__.return_value.iter_content.return_value = [b"abc"]
        with TemporaryDirectory() as d:
            target = Path(d) / "release.exe"
            digest = sha256(b"abc").hexdigest()
            for check, size in (("bad", 3), (digest, 4), (digest, 2)):
                with self.assertRaises(ValueError):
                    download(("", "test", check, size), target, lambda _: None)
                self.assertEqual(list(target.parent.iterdir()), [])
            download(("", "test", digest, 3), target, lambda _: None)
            self.assertEqual(target.read_bytes(), b"abc")
