"""Offline tests for release provenance, privacy and installer staging."""

import hashlib
import json
import runpy
import tempfile
import threading
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import requests
from crow_overlay_app.updates import release as updates

_DATA = b"test installer" * 5000
_DIGEST = hashlib.sha256(_DATA).hexdigest()
_RELEASE = updates.Release("1.10.2", "Changes", len(_DATA), _DIGEST)
_BASE = "https://github.com/Gary-KU/Inkwing/releases"
_LATEST = f"{_BASE}/latest/download/Inkwing-update.json"
_MANIFEST = f"{_BASE}/download/v1.10.2/Inkwing-update.json"
_EXE = "Inkwing-Setup-1.10.2-x64.exe"
_URL = f"{_BASE}/download/v1.10.2/{_EXE}"
_CDN = "https://release-assets.githubusercontent.com/github-production-release-asset/123/blob?sig=abc"


def _metadata():
    return {
        "tag_name": "v1.10.2",
        "body": " Changes\n",
        "draft": False,
        "prerelease": False,
        "html_url": f"{_BASE}/tag/v1.10.2",
        "assets": [
            {"name": "notes.txt"},
            {
                "name": _EXE,
                "state": "uploaded",
                "size": len(_DATA),
                "digest": f"sha256:{_DIGEST}",
                "browser_download_url": _URL,
            },
        ],
    }


def _reply(body=b"", status=200, **headers):
    response = requests.Response()
    response.status_code = status
    response.raw = BytesIO(json.dumps(body).encode() if isinstance(body, dict) else body)
    response.headers.update(headers)
    return response


class ReleaseTest(unittest.TestCase):
    def setUp(self):
        self.cancel = threading.Event()
        self.proxy = self.enterContext(
            patch.object(requests.utils, "get_environ_proxies", return_value={})
        )
        self.send = self.enterContext(patch.object(requests.adapters.HTTPAdapter, "send"))
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.progress = []

    def check(self, response, version="1.9.9"):
        self.send.return_value = response
        return updates.check(version, self.cancel)

    def download(self, *responses):
        self.send.side_effect = responses
        return updates.download(_RELEASE, self.directory, self.cancel, self.progress.append)

    def test_stable_version_and_anonymous_request(self):
        self.proxy.return_value = {"https": "http://127.0.0.1:8888"}
        with patch("requests.sessions.get_netrc_auth", side_effect=AssertionError):
            self.assertEqual(self.check(_reply(_metadata())), _RELEASE)
        (request,) = self.send.call_args.args
        self.assertEqual(
            request.url, "https://api.github.com/repos/Gary-KU/Inkwing/releases/latest"
        )
        self.assertEqual(request.method, "GET")
        self.assertIsNone(request.body)
        self.assertNotIn("Authorization", request.headers)
        self.assertNotIn("Cookie", request.headers)
        self.assertTrue(self.send.call_args.kwargs["verify"])
        self.assertEqual(self.send.call_args.kwargs["proxies"], self.proxy.return_value)
        self.assertIsNone(self.check(_reply(_metadata()), "1.10.2"))
        self.assertIsNone(self.check(_reply(_metadata()), "2.0.0"))

    def test_reject_credentials_in_proxy(self):
        self.proxy.return_value = {"https": "http://user:password@127.0.0.1:8888"}
        with self.assertRaisesRegex(updates.UpdateError, "network"):
            self.check(_reply(_metadata()))
        self.send.assert_not_called()

    def test_reject_invalid_release(self):
        for key, value in (
            ("draft", True),
            ("prerelease", True),
            ("draft", 0),
            ("tag_name", "v1.10.2-beta"),
            ("tag_name", "v1.10.02"),
            ("tag_name", "1.10.2"),
            ("tag_name", "v../bad"),
            ("html_url", "https://github.com/another/repo/releases/tag/v1.10.2"),
            ("assets", []),
            ("assets", _metadata()["assets"] * 2),
            ("assets", None),
            ("body", "\ud800"),
        ):
            with (
                self.subTest(key=key, value=value),
                self.assertRaisesRegex(updates.UpdateError, "invalid"),
            ):
                self.check(_reply({**_metadata(), key: value}))

    def test_reject_unverifiable_asset(self):
        for key, value in (
            ("name", "installer.exe"),
            ("state", "new"),
            ("size", -1),
            ("size", True),
            ("size", 1024**3),
            ("size", 0),
            ("digest", None),
            ("digest", "md5:" + _DIGEST),
            ("digest", "sha256:zz"),
            ("browser_download_url", _URL + "?other"),
            ("browser_download_url", _URL.replace("Gary-KU", "someone")),
        ):
            data = _metadata()
            data["assets"][1][key] = value
            with (
                self.subTest(key=key, value=value),
                self.assertRaisesRegex(updates.UpdateError, "invalid"),
            ):
                self.check(_reply(data))

    def test_bad_json_oversize_and_api_redirect(self):
        for response in (
            _reply(b"not json"),
            _reply(b"\xff"),
            _reply({}),
            _reply(b"A" * (1024**2 + 1)),
            _reply(_metadata(), **{"Content-Length": "9999999"}),
            _reply(status=302, Location=_CDN),
        ):
            with self.assertRaisesRegex(updates.UpdateError, "invalid"):
                self.check(response)

    def test_official_manifest_after_transient_failure(self):
        for failure in (
            _reply(status=429),
            requests.Timeout(),
            requests.ConnectionError(),
            OSError(),
        ):
            with self.subTest(failure=failure):
                self.send.reset_mock()
                self.send.side_effect = [
                    failure,
                    _reply(status=302, Location=_MANIFEST),
                    _reply(status=301, Location=_CDN),
                    _reply(_metadata()),
                ]
                self.assertEqual(updates.check("1.2.0", self.cancel), _RELEASE)
                urls = [call.args[0].url for call in self.send.call_args_list]
                self.assertEqual(urls[1:], [_LATEST, _MANIFEST, _CDN])

    def test_no_fallback_for_invalid_metadata_or_current_release(self):
        with self.assertRaisesRegex(updates.UpdateError, "invalid"):
            self.check(_reply(b"bad response"))
        self.send.assert_called_once()
        self.send.reset_mock()
        self.assertIsNone(self.check(_reply(_metadata()), "1.10.2"))
        self.send.assert_called_once()

    def test_manifest_requires_exact_tagged_redirect_then_github_cdn(self):
        for location in (
            _CDN,
            _MANIFEST + "?id=abc",
            _MANIFEST.replace("1.10.2", "01.10.2"),
            _MANIFEST.replace("Gary-KU", "fake"),
            _MANIFEST.replace("https", "http"),
            _MANIFEST.replace("Inkwing-update.json", "another.json"),
        ):
            with (
                self.subTest(url=location),
                self.assertRaisesRegex(updates.UpdateError, "rate"),
            ):
                self.send.side_effect = [
                    _reply(status=429),
                    _reply(status=302, Location=location),
                ]
                updates.check("1.2.0", self.cancel)
        for fallback in (
            [_reply(_metadata())],
            [_reply(status=404)],
            [_reply(status=302, Location=_MANIFEST), _reply(_metadata())],
            [
                _reply(status=302, Location=_MANIFEST),
                _reply(status=302, Location="https://example.org"),
            ],
        ):
            with self.assertRaisesRegex(updates.UpdateError, "timeout"):
                self.send.side_effect = [requests.Timeout(), *fallback]
                updates.check("1.2.0", self.cancel)

    def test_manifest_version_and_integrity_are_mandatory(self):
        bad_digest = _metadata()
        bad_digest["assets"][1]["digest"] = None
        for payload in (
            b"malformed",
            bad_digest,
            {**_metadata(), "tag_name": "v1.0.0"},
            {**_metadata(), "prerelease": True},
            {**_metadata(), "assets": []},
        ):
            self.send.side_effect = [
                _reply(status=429),
                _reply(status=302, Location=_MANIFEST),
                _reply(status=302, Location=_CDN),
                _reply(payload),
            ]
            with self.assertRaisesRegex(updates.UpdateError, "rate"):
                updates.check("1.2.0", self.cancel)

    def test_fallback_cancellation_takes_priority(self):
        def send(*args, **kwargs):
            if self.send.call_count == 1:
                return _reply(status=429)
            self.cancel.set()
            return _reply(status=404)

        self.send.side_effect = send
        with self.assertRaisesRegex(updates.UpdateError, "cancelled"):
            updates.check("1.2.0", self.cancel)
        self.assertEqual(self.send.call_count, 2)

    def test_packaged_manifest_round_trip(self):
        script = Path(__file__).resolve().parents[1] / "packaging" / "update_manifest.py"
        build = runpy.run_path(str(script))["build"]
        installer = self.directory / _EXE
        installer.write_bytes(_DATA)
        notes = self.directory / "notes.md"
        notes.write_text("Changes\n", encoding="utf-8-sig")
        payload = build(installer, notes)
        for current, expected in (("1.2.0", _RELEASE), ("1.10.2", None)):
            self.send.side_effect = [
                _reply(status=429),
                _reply(status=302, Location=_MANIFEST),
                _reply(status=302, Location=_CDN),
                _reply(payload),
            ]
            self.assertEqual(updates.check(current, self.cancel), expected)
        with self.assertRaises(ValueError):
            build(notes, notes)

    def test_network_errors(self):
        for expected, result in (
            ("network", requests.ConnectionError()),
            ("timeout", requests.Timeout()),
            ("rate", _reply(status=403, **{"X-RateLimit-Remaining": "0"})),
            ("rate", _reply(status=429)),
            ("network", _reply(status=503)),
        ):
            with self.subTest(error=expected), self.assertRaises(updates.UpdateError) as caught:
                self.download(result)
            self.assertEqual(caught.exception.code, expected)
            self.assertEqual(list(self.directory.iterdir()), [])

    def test_verified_download_with_redirect(self):
        redirect = _reply(status=302, Location=_CDN, **{"Set-Cookie": "session=unused"})
        target = self.download(redirect, _reply(_DATA, **{"Content-Length": str(len(_DATA))}))
        self.assertEqual(target, self.directory / _EXE)
        self.assertEqual(target.read_bytes(), _DATA)
        self.assertEqual(list(self.directory.iterdir()), [target])
        self.assertEqual(self.progress, [65536, len(_DATA)])
        requests_sent = [call.args[0] for call in self.send.call_args_list]
        self.assertEqual([r.url for r in requests_sent], [_URL, _CDN])
        self.assertNotIn("Cookie", requests_sent[1].headers)

    def test_redirect_restrictions(self):
        for url in (
            _CDN.replace("https:", "http:"),
            _CDN.replace(".com", ".com.example.com"),
            _CDN.replace(".com", ".com:8888"),
            _CDN.replace(".com", ".com@other.test"),
            "https://github.com/other/repo",
            "https://127.0.0.1",
            "/installer",
            "",
        ):
            with self.subTest(url=url), self.assertRaisesRegex(updates.UpdateError, "invalid"):
                self.download(_reply(status=302, Location=url))
        with self.assertRaisesRegex(updates.UpdateError, "invalid"):
            self.download(_reply(status=302, Location=_CDN), _reply(status=302, Location=_CDN))

    def test_reject_corrupted_or_incomplete_download(self):
        for response in (
            _reply(_DATA[:-1]),
            _reply(_DATA + b"x"),
            _reply(b"x" * len(_DATA)),
            _reply(_DATA, **{"Content-Length": "1"}),
            _reply(_DATA, **{"Content-Encoding": "gzip"}),
        ):
            with self.assertRaisesRegex(updates.UpdateError, "integrity"):
                self.download(response)
            self.assertEqual(list(self.directory.iterdir()), [])

    def test_cancel_before_and_during(self):
        self.cancel.set()
        with self.assertRaisesRegex(updates.UpdateError, "cancelled"):
            self.check(_reply(_metadata()))
        self.send.assert_not_called()
        self.cancel.clear()
        self.send.return_value = _reply(_DATA)
        with self.assertRaisesRegex(updates.UpdateError, "cancelled"):
            updates.download(_RELEASE, self.directory, self.cancel, lambda _: self.cancel.set())
        self.assertEqual(list(self.directory.iterdir()), [])

    def test_late_cancel_beats_network_error(self):
        def timeout(*args, **kwargs):
            self.cancel.set()
            raise requests.Timeout()

        self.send.side_effect = timeout
        with self.assertRaisesRegex(updates.UpdateError, "cancelled"):
            updates.check("1.2.0", self.cancel)

    def test_transfer_deadline_and_disk_failure_cleanup(self):
        with (
            patch.object(updates, "monotonic", side_effect=(0, 0, 0, 0, 301)),
            self.assertRaisesRegex(updates.UpdateError, "timeout"),
        ):
            self.download(_reply(_DATA))
        self.assertEqual(list(self.directory.iterdir()), [])
        with (
            patch.object(Path, "rename", side_effect=PermissionError()),
            self.assertRaisesRegex(updates.UpdateError, "disk"),
        ):
            self.download(_reply(_DATA))
        self.assertEqual(list(self.directory.iterdir()), [])

    def test_does_not_overwrite_existing_files(self):
        for suffix in (".exe", ".part"):
            path = (self.directory / _EXE).with_suffix(suffix)
            path.write_bytes(b"existing")
            with self.assertRaisesRegex(updates.UpdateError, "disk"):
                self.download(_reply(_DATA))
            self.assertEqual(path.read_bytes(), b"existing")
            path.unlink()
        self.send.assert_not_called()
