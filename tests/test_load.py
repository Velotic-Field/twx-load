"""Offline tests for load.py (no ThingWorx contact). Run: python -m unittest discover -s tests"""

from __future__ import annotations

import http.server
import importlib.util
import io
import json
import ssl
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
from typing import Any
from contextlib import chdir, redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("twx_load", REPO_ROOT / "load.py")
load = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(load)


class ServerRootTest(unittest.TestCase):
    def test_strips_one_context_path_and_keeps_the_host(self):
        cases = {
            "https://demo.org/Thingworx": "https://demo.org",
            "https://twx/Thingworx": "https://twx",
            "https://host:8443/thingworx": "https://host:8443",
            "https://example.com/Thingworx/": "https://example.com",
            "https://example.com": "https://example.com",
        }
        for base, root in cases.items():
            with self.subTest(base=base):
                self.assertEqual(root, load.server_root(base))

    def test_rest_call_targets_the_configured_host(self):
        for base, expected in [
            ("https://demo.org/Thingworx", "https://demo.org/Thingworx/Things/T/Services/S"),
            ("https://twx/thingworx", "https://twx/Thingworx/Things/T/Services/S"),
        ]:
            with self.subTest(base=base), mock.patch.object(load, "execute_rest_call") as call:
                load.action_rest_call({"service": "/Thingworx/Things/T/Services/S"}, base, "key", REPO_ROOT, {})
                self.assertEqual(expected, call.call_args.args[0])


def _report(status: int, message: str) -> str:
    return json.dumps({"rows": [{"install": {"rows": [{"extensionReportStatus": status, "reportMessage": message}]}}]})


def _log_response(rows: list[dict]) -> mock.MagicMock:
    resp = mock.MagicMock()
    resp.__enter__.return_value.read.return_value = json.dumps({"rows": rows}).encode()
    return resp


class ExtensionImportTest(unittest.TestCase):
    def test_warning_summary_and_following_step_identity(self):
        with tempfile.TemporaryDirectory() as tmp, chdir(tmp):
            Path("ext.zip").write_bytes(b"fixture")
            Path("plan.yaml").write_text(
                "import_order:\n- action: import_extension\n  files: [ext.zip]\n"
                "- action: rest_call\n  USE_KEY: READER_KEY\n  service: /test\n",
                encoding="utf-8",
            )
            output = io.StringIO()
            with mock.patch.object(load.sys, "argv", ["load.py", "-c", "plan.yaml", "--apply", "--continue-on-406"]), \
                    mock.patch.dict(load.os.environ, {"TWX_URL": "https://twx", "TWX_APPKEY": "admin", "READER_KEY": "reader"}), \
                    mock.patch.object(load, "install_timestamped_output"), \
                    mock.patch.object(load, "post_multipart", return_value=406) as upload, \
                    mock.patch.object(load, "print_extension_log"), \
                    mock.patch.object(load, "execute_rest_call") as rest, redirect_stdout(output), redirect_stderr(output):
                load.main()
            self.assertEqual(upload.call_args.args[1], "admin")
            self.assertEqual(rest.call_args.args[1], "reader")
            self.assertIn("Step 1 (import_extension): ext.zip (HTTP 406)", output.getvalue())
            self.assertIn("PLAN COMPLETE WITH 1 WARNING", output.getvalue())

    def _import(self, code: int, body: str, log=None, *, continue_on_406=False) -> str:
        error = urllib.error.HTTPError("https://twx/Thingworx/ExtensionPackageUploader", code, "x", {},
                                       io.BytesIO(body.encode()))
        log_reply = log if log is not None else urllib.error.URLError("log not reachable")
        with tempfile.TemporaryDirectory() as tmp:
            zip_path = Path(tmp) / "ext.zip"
            zip_path.write_bytes(b"PK\x05\x06" + b"\0" * 18)
            stderr = io.StringIO()
            with mock.patch.object(load, "twx_urlopen", side_effect=[error, log_reply]) as urlopen, \
                    redirect_stderr(stderr):
                self.stderr = stderr
                self.refused = load.action_import_extension({"files": [str(zip_path)]}, "https://twx/Thingworx",
                                                             "key", Path(tmp), continue_on_406=continue_on_406)
            self.urlopen = urlopen
            return stderr.getvalue()

    def test_http_406_warns_and_prints_the_application_log(self):
        rows = [
            {"level": "ERROR", "origin": "c.t.webservices.ExtensionPackageUploader",
             "content": "Extension Exception: Extension : A newer version of demo-extension is already installed"},
            {"level": "WARN", "origin": "c.t.things.SomeThing", "content": "unrelated warning"},
        ]
        out = self._import(406, "Not Acceptable", _log_response(rows), continue_on_406=True)
        self.assertIn("WARNING, continuing", out)
        self.assertEqual(["ext.zip"], self.refused)
        self.assertIn("Not Acceptable", out)
        self.assertIn("A newer version of demo-extension is already installed", out)
        self.assertNotIn("unrelated warning", out)
        query = self.urlopen.call_args_list[1].args[0]
        self.assertEqual("https://twx/Thingworx/Logs/ApplicationLog/Services/QueryLogEntries", query.full_url)
        self.assertEqual("WARN", json.loads(query.data)["fromLogLevel"])

    def test_http_406_continues_when_the_log_cannot_be_read(self):
        out = self._import(406, "Not Acceptable", continue_on_406=True)
        self.assertIn("could not read the ApplicationLog", out)

    def test_http_406_prints_the_report_problems(self):
        with self.assertRaisesRegex(SystemExit, "ext.zip .*406"):
            self._import(406, _report(1, "Extension X failed to install."), _log_response([]))
        out = self.stderr.getvalue()
        self.assertIn("install FAILURE: Extension X failed to install.", out)
        self.assertIn("no matching ApplicationLog entries", out)

    def test_other_errors_still_stop_the_plan(self):
        with self.assertRaises(SystemExit):
            self._import(500, "Internal Server Error", continue_on_406=True)

    def test_an_explicit_key_survives_a_406_and_the_next_step_uses_the_default_key(self):
        with tempfile.TemporaryDirectory() as tmp, chdir(tmp):
            Path("ext.zip").write_bytes(b"fixture")
            Path("plan.yaml").write_text(
                "import_order:\n- action: import_extension\n  USE_KEY: INSTALLER_KEY\n  files: [ext.zip]\n"
                "- action: rest_call\n  service: /test\n",
                encoding="utf-8",
            )
            output = io.StringIO()
            with mock.patch.object(load.sys, "argv", ["load.py", "-c", "plan.yaml", "--apply", "--continue-on-406"]), \
                    mock.patch.dict(load.os.environ, {"TWX_URL": "https://twx", "TWX_APPKEY": "admin", "INSTALLER_KEY": "installer"}), \
                    mock.patch.object(load, "install_timestamped_output"), \
                    mock.patch.object(load, "post_multipart", return_value=406) as upload, \
                    mock.patch.object(load, "print_extension_log"), \
                    mock.patch.object(load, "execute_rest_call") as rest, redirect_stdout(output), redirect_stderr(output):
                load.main()
            self.assertEqual(upload.call_args.args[1], "installer")
            self.assertEqual(rest.call_args.args[1], "admin")
            self.assertIn("PLAN COMPLETE WITH 1 WARNING", output.getvalue())

    def test_a_406_stops_the_plan_without_continue_on_406(self):
        with tempfile.TemporaryDirectory() as tmp, chdir(tmp):
            Path("ext.zip").write_bytes(b"fixture")
            Path("plan.yaml").write_text(
                "import_order:\n- action: import_extension\n  files: [ext.zip]\n- action: rest_call\n  service: /test\n",
                encoding="utf-8",
            )
            output = io.StringIO()
            with mock.patch.object(load.sys, "argv", ["load.py", "-c", "plan.yaml", "--apply"]), \
                    mock.patch.dict(load.os.environ, {"TWX_URL": "https://twx", "TWX_APPKEY": "admin"}), \
                    mock.patch.object(load, "install_timestamped_output"), \
                    mock.patch.object(load, "post_multipart", return_value=406), \
                    mock.patch.object(load, "print_extension_log"), \
                    mock.patch.object(load, "execute_rest_call") as rest, redirect_stdout(output), redirect_stderr(output):
                with self.assertRaises(SystemExit):
                    load.main()
            rest.assert_not_called()

    def test_step_identity_and_rejected_key_name(self):
        with mock.patch.dict(load.os.environ, {"TWX_APPKEY": "admin", "USER_KEY": "user"}):
            for step, expected in [({}, "admin"), ({"USE_KEY": "USER_KEY"}, "user")]:
                self.assertEqual(expected, load.require_env(load.app_key_var_name(step)))
        with self.assertRaises(SystemExit):
            load.validate_use_key_fields([{"USE_KEY": ["not", "a", "name"]}])

    def test_report_problems_ignore_warnings(self):
        self.assertEqual([], load.extension_report_problems(_report(2, "skipped because it is already installed.")))
        self.assertEqual(["install ALERT: check"], load.extension_report_problems(_report(3, "check")))
        self.assertEqual([], load.extension_report_problems("Not Acceptable"))


class _Handler(http.server.BaseHTTPRequestHandler):
    """Answers /go with a redirect to the server's `target`, anything else with 200 and the appKey it saw."""

    def do_GET(self):
        self.server.seen.append((self.path, self.headers.get("appKey")))
        if self.path == "/go":
            self.send_response(302)
            self.send_header("Location", self.server.target)
            self.end_headers()
            return
        body = json.dumps({"appKey": self.headers.get("appKey")}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        text = self.rfile.read(length).decode()
        self.server.posted.append((self.path, self.headers.get("appKey"), text))
        body = b"{}"
        status = 200
        if self.server.echo_status is not None and not self.path.endswith("/EncryptPropertyValue"):
            # Answers with the request itself, as a service may echo what it received.
            status, body = self.server.echo_status, text.encode()
        elif self.path.endswith("/EncryptPropertyValue"):
            # A recognizable stand-in for the server's encryption; `encrypt_result` overrides it.
            result = self.server.encrypt_result
            if result is None:
                result = "ENC-" + json.loads(text)["data"].encode().hex()  # plain characters, like the real result
            body = json.dumps({"rows": [{"result": result}]}).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def _start_server():
    server = http.server.HTTPServer(("127.0.0.1", 0), _Handler)
    server.seen = []
    server.posted = []
    server.target = ""
    server.encrypt_result = None
    server.echo_status = None
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


class CredentialProtectionTest(unittest.TestCase):
    def setUp(self):
        self.first = _start_server()
        self.other = _start_server()
        for server in (self.first, self.other):
            self.addCleanup(server.server_close)  # cleanups run last-in first: shutdown, then close
            self.addCleanup(server.shutdown)
        self.base = f"http://127.0.0.1:{self.first.server_port}"

    def test_a_same_origin_redirect_is_followed_with_the_key(self):
        self.first.target = f"{self.base}/landed"
        self.assertEqual({"appKey": "k1"}, load.http_get_json(f"{self.base}/go", "k1"))
        self.assertEqual([("/go", "k1"), ("/landed", "k1")], self.first.seen)

    def test_a_cross_origin_redirect_is_refused_and_the_key_is_not_sent(self):
        self.first.target = f"http://127.0.0.1:{self.other.server_port}/landed"
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            load.http_get_json(f"{self.base}/go", "k1")
        self.assertEqual([], self.other.seen)

    def test_an_https_to_http_downgrade_is_refused(self):
        handler = load.SameOriginRedirectHandler()
        req = urllib.request.Request("https://twx.example.com/Thingworx/x", headers={"appKey": "k1"})
        with self.assertRaises(urllib.error.HTTPError):
            handler.redirect_request(req, None, 302, "Found", {}, "http://twx.example.com/Thingworx/x")

    def test_default_ports_count_as_the_same_origin(self):
        self.assertEqual(load.url_origin("https://Twx.example.com/a"), load.url_origin("https://twx.example.com:443/b"))
        self.assertNotEqual(load.url_origin("http://twx.example.com/a"), load.url_origin("https://twx.example.com/a"))


class EnvFileTest(unittest.TestCase):
    """--env-file replaces .env for the connection, app keys and placeholders."""

    def test_a_named_env_file_must_exist(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stderr(io.StringIO()) as err:
            with self.assertRaises(SystemExit):
                load.resolve_env_file(Path(tmp), "compose.env.local")
        self.assertIn("Env file not found", err.getvalue())

    def test_without_the_option_dotenv_is_used_even_when_absent(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(Path(tmp) / ".env", load.resolve_env_file(Path(tmp), None))

    def test_placeholders_come_from_the_env_file_instead_of_dotenv(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".env").write_text("LLM_MODEL=from-dotenv\nONLY_DOTENV=x\n", encoding="utf-8")
            (root / "compose.env.local").write_text("LLM_MODEL=from-env-file\n", encoding="utf-8")
            with mock.patch.dict(load.os.environ, {}, clear=True):
                table = load.build_placeholder_map(root, None, root / "compose.env.local")
            self.assertEqual("from-env-file", table["LLM_MODEL"])
            self.assertNotIn("ONLY_DOTENV", table)

    def test_apply_connects_with_the_env_file_values(self):
        server = _start_server()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "plan.yaml").write_text(
                "import_order:\n- action: rest_call\n  service: /Thingworx/Things/T/Services/S\n"
                "  payload_file: body.json\n", encoding="utf-8")
            (root / "body.json").write_text('{"model": "{{{env:LLM_MODEL}}}"}', encoding="utf-8")
            (root / ".env").write_text("TWX_URL=http://127.0.0.1:9/Thingworx\nTWX_APPKEY=wrong\n", encoding="utf-8")
            (root / "compose.env.local").write_text(
                f"TWX_URL=http://127.0.0.1:{server.server_port}/Thingworx\nTWX_APPKEY=right\nLLM_MODEL=m1\n",
                encoding="utf-8")
            argv = ["load.py", "-c", "plan.yaml", "--env-file", "compose.env.local", "--apply"]
            with chdir(root), mock.patch.dict(load.os.environ, {}, clear=True), mock.patch.object(load.sys, "argv", argv), \
                    redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                try:
                    load.main()
                except SystemExit as stop:
                    self.assertIn(stop.code, (0, None))
        self.assertEqual(1, len(server.posted))
        path, key, body = server.posted[0]
        self.assertEqual("/Thingworx/Things/T/Services/S", path)
        self.assertEqual("right", key)
        self.assertEqual({"model": "m1"}, json.loads(body))


class EncryptTest(unittest.TestCase):
    """encrypt: values are encrypted by the server and replace the placeholders of that step only."""

    ENV = "TWX_APPKEY=k1\nDB_PASSWORD=s3cret\"<&\nLLM_MODEL=m1\n"
    ENCRYPT_PATH = "/Thingworx/Resources/EncryptionServices/Services/EncryptPropertyValue"

    def setUp(self):
        self.server = _start_server()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def run_plan(self, plan: str, files: dict[str, str], *extra: str) -> tuple[int, str, str]:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "plan.yaml").write_text("import_order:\n" + plan, encoding="utf-8")
            for name, text in files.items():
                (root / name).write_text(text, encoding="utf-8")
            (root / "check.env").write_text(
                f"TWX_URL=http://127.0.0.1:{self.server.server_port}/Thingworx\n" + self.ENV, encoding="utf-8")
            argv = ["load.py", "-c", "plan.yaml", "--env-file", "check.env", *extra]
            out, err, code = io.StringIO(), io.StringIO(), 0
            at_exit = []  # --log-file registers its close; run it here instead of at interpreter exit
            with chdir(root), mock.patch.dict(load.os.environ, {}, clear=True), \
                    mock.patch.object(load.sys, "argv", argv), redirect_stdout(out), redirect_stderr(err), \
                    mock.patch.object(load.atexit, "register", lambda f, *a: at_exit.append((f, a))):
                try:
                    load.main()
                except SystemExit as stop:
                    code = stop.code or 0
                finally:
                    for f, a in at_exit:
                        f(*a)
        return code, out.getvalue(), err.getvalue()

    REST = ("- action: rest_call\n  service: /Thingworx/PersistenceProviders/P/Services/SetConfigurationTable\n"
            "  payload_file: body.json\n  encrypt: [DB_PASSWORD]\n")
    BODY = '{"password": "{{{env:DB_PASSWORD}}}", "model": "{{{env:LLM_MODEL}}}"}'

    def test_rest_call_sends_the_encrypted_value_and_prints_neither(self):
        code, out, err = self.run_plan(self.REST, {"body.json": self.BODY}, "--apply")
        self.assertEqual(0, code, err)
        (enc_path, enc_key, enc_body), (path, key, body) = self.server.posted
        self.assertEqual((self.ENCRYPT_PATH, "k1"), (enc_path, enc_key))
        self.assertEqual({"data": 's3cret"<&'}, json.loads(enc_body))
        self.assertEqual("/Thingworx/PersistenceProviders/P/Services/SetConfigurationTable", path)
        self.assertEqual({"password": "ENC-733363726574223c26", "model": "m1"}, json.loads(body))
        for secret in ("s3cret", "733363726574223c26"):
            self.assertNotIn(secret, out + err)

    ROOT = '<Entities majorVersion="10" minorVersion="2" revision="0" universal="">'
    IMPORT = "- action: import_file\n  files: [p.xml]\n  encrypt: [DB_PASSWORD]\n"
    THINGS = '<Things><Thing name="T" password="{{{env:DB_PASSWORD}}}"/></Things></Entities>'
    CIPHER = "733363726574223c26"  # hex part of the fake encryption of the DB_PASSWORD value

    def importer_posts(self):
        return [p for p, _, _ in self.server.posted if p.startswith("/Thingworx/Importer")]

    def test_import_file_puts_the_encrypted_value_into_the_xml(self):
        code, out, err = self.run_plan(self.IMPORT, {"p.xml": self.ROOT + self.THINGS}, "--apply")
        self.assertEqual(0, code, err)
        self.assertEqual(self.ENCRYPT_PATH, self.server.posted[0][0])
        importer = self.server.posted[1]
        self.assertTrue(importer[0].startswith("/Thingworx/Importer"))
        self.assertIn(f'password="ENC-{self.CIPHER}"', importer[2])
        self.assertNotIn("s3cret", importer[2])
        for secret in ("s3cret", self.CIPHER):
            self.assertNotIn(secret, out + err)

    def test_import_file_refuses_a_root_the_importer_would_drop_or_double_encrypt(self):
        version = 'majorVersion="10" minorVersion="2" revision="0"'
        cases = {
            "<Entities>": "exporting platform version",
            '<Entities schemaVersion="1220" universal="">': "exporting platform version",
            '<Entities majorVersion="10" minorVersion="2">': "exporting platform version",
            '<Entities majorVersion="8" minorVersion="1" revision="9">': "exporting platform version",
            '<Entities majorVersion="10" minorVersion="x" revision="0">': "exporting platform version",
            f'<!-- <Entities {version}> --><Entities>': "exporting platform version",
            f'<Entities {version} universal="password">': "plain-text password or source-control export",
            f"<Entities {version} universal='password'>": "plain-text password or source-control export",
            f'<Entities {version} universal = "password">': "plain-text password or source-control export",
            f'<Entities {version} universal="sourceControl;password">': "plain-text password or source-control export",
            f'<Entities {version} universal="multiPartSourceControl">': "plain-text password or source-control export",
        }
        for root, message in cases.items():
            with self.subTest(root=root):
                self.server.posted.clear()
                code, _, err = self.run_plan(self.IMPORT, {"p.xml": root + self.THINGS}, "--apply")
                self.assertNotEqual(0, code)
                self.assertIn(message, err)
                self.assertEqual([], self.server.posted)  # neither encrypted nor imported
        for text, message in {"<Things>" + self.THINGS: "not well-formed",
                              self.THINGS.replace("</Entities>", "").join(["<X " + version + ">", "</X>"]):
                                  "needs an <Entities> root"}.items():
            with self.subTest(text=text):
                self.server.posted.clear()
                code, _, err = self.run_plan(self.IMPORT, {"p.xml": text}, "--apply")
                self.assertNotEqual(0, code)
                self.assertIn(message, err)
                self.assertEqual([], self.server.posted)

    def test_import_file_checks_every_file_before_the_first_request(self):
        plan = "- action: import_file\n  files: [a.xml, b.xml]\n  encrypt: [DB_PASSWORD]\n"
        for second, message in {"<Entities>" + self.THINGS: "exporting platform version",
                                "<Entities/>": None}.items():
            with self.subTest(second=second):
                self.server.posted.clear()
                first = self.ROOT + self.THINGS if message else "<Entities/>"
                code, _, err = self.run_plan(plan, {"a.xml": first, "b.xml": second}, "--apply")
                self.assertNotEqual(0, code)
                self.assertIn(message or "encrypt names no placeholder", err)
                self.assertEqual([], self.server.posted)

    def test_a_name_the_payload_does_not_use_stops_before_any_call(self):
        code, _, err = self.run_plan(self.REST, {"body.json": '{"model": "{{{env:LLM_MODEL}}}"}'}, "--apply")
        self.assertNotEqual(0, code)
        self.assertIn("DB_PASSWORD", err)
        self.assertEqual([], self.server.posted)

    def test_an_empty_encryption_result_stops_the_plan(self):
        self.server.encrypt_result = ""
        code, _, err = self.run_plan(self.REST, {"body.json": self.BODY}, "--apply")
        self.assertNotEqual(0, code)
        self.assertIn("returned no value", err)
        self.assertEqual([self.ENCRYPT_PATH], [p for p, _, _ in self.server.posted])

    def test_an_empty_value_stops_before_any_call_and_spaces_are_kept(self):
        self.ENV = "TWX_APPKEY=k1\nDB_PASSWORD=\n"
        code, _, err = self.run_plan(self.REST, {"body.json": self.BODY.replace("{{{env:LLM_MODEL}}}", "m")}, "--apply")
        self.assertNotEqual(0, code)
        self.assertIn("{{{env:DB_PASSWORD}}} value is empty", err)
        self.assertEqual([], self.server.posted)
        self.server.posted.clear()
        self.ENV = "TWX_APPKEY=k1\nDB_PASSWORD=' a b '\n"
        code, _, err = self.run_plan(self.REST, {"body.json": self.BODY.replace("{{{env:LLM_MODEL}}}", "m")}, "--apply")
        self.assertEqual(0, code, err)
        self.assertEqual({"data": " a b "}, json.loads(self.server.posted[0][2]))

    def test_responses_of_encrypt_steps_are_not_printed(self):
        """A target that echoes the request would otherwise put the encrypted value on the console and in the log."""
        cases = {
            ("rest_call", 200): (self.REST, {"body.json": self.BODY}),
            ("rest_call", 400): (self.REST, {"body.json": self.BODY}),
            ("import_file", 500): (self.IMPORT, {"p.xml": self.ROOT + self.THINGS}),
        }
        for (action, status), (plan, files) in cases.items():
            with self.subTest(action=action, status=status):
                self.server.posted.clear()
                self.server.echo_status = status
                with tempfile.TemporaryDirectory() as logs:
                    log = Path(logs) / "run.log"
                    code, out, err = self.run_plan(plan, files, "--apply", "--log-file", str(log))
                    logged = log.read_text(encoding="utf-8")
                self.assertEqual(0 if status == 200 else 1, code, err)
                self.assertIn(f"HTTP {status}", out + err)
                self.assertIn(self.CIPHER, self.server.posted[-1][2])  # the target did receive it
                for secret in ("s3cret", self.CIPHER):
                    self.assertNotIn(secret, out + err + logged)
                if status != 200:
                    self.assertIn("response body not shown", err)

    def test_every_value_is_checked_before_the_first_encryption_request(self):
        self.ENV = "TWX_APPKEY=k1\nDB_PASSWORD=s3cret\nSECOND=\n"
        plan = self.REST.replace("[DB_PASSWORD]", "[DB_PASSWORD, SECOND]")
        body = '{"a": "{{{env:DB_PASSWORD}}}", "b": "{{{env:SECOND}}}"}'
        code, _, err = self.run_plan(plan, {"body.json": body}, "--apply")
        self.assertNotEqual(0, code)
        self.assertIn("{{{env:SECOND}}} value is empty", err)
        self.assertEqual([], self.server.posted)

    def test_dry_run_lists_the_names_and_calls_nothing(self):
        code, out, err = self.run_plan(self.REST, {"body.json": self.BODY})
        self.assertEqual(0, code, err)
        self.assertIn("encrypt (with the server's key at apply time): DB_PASSWORD", out)
        self.assertEqual([], self.server.posted)

    def test_invalid_encrypt_fields_are_refused_in_the_dry_run(self):
        cases = {
            "- action: import_extension\n  files: [x.zip]\n  encrypt: [DB_PASSWORD]\n": "only allowed on",
            "- action: rest_call\n  service: /Thingworx/X\n  payload: {a: b}\n  encrypt: [DB_PASSWORD]\n":
                "needs payload_file",
            "- action: import_file\n  files: [p.xml]\n  encrypt: [db_password]\n": "list of placeholder names",
            "- action: import_file\n  files: [p.xml]\n  encrypt: DB_PASSWORD\n": "list of placeholder names",
            "- action: import_file\n  files: [p.xml]\n  encrypt: [A, A]\n": "twice",
            "- action: import_file\n  files: [p.xml]\n  encrypt:\n": "list of placeholder names",
            "- action: import_file\n  files: [p.xml]\n  encrypt: null\n": "list of placeholder names",
            "- action: import_file\n  files: [p.xml]\n  encrypt: []\n": "list of placeholder names",
            self.REST.replace("[DB_PASSWORD]", ""): "list of placeholder names",
            "- action: import_file\n  encrypt: [DB_PASSWORD]\n": "needs files or folders",
        }
        for plan, message in cases.items():
            with self.subTest(plan=plan):
                for extra in ((), ("--apply",)):
                    code, _, err = self.run_plan(plan, {"p.xml": "<Entities/>", "body.json": self.BODY}, *extra)
                    self.assertNotEqual(0, code)
                    self.assertIn(message, err)
        self.assertEqual([], self.server.posted)


class LocalInputCheckTest(unittest.TestCase):
    """The dry run checks that local inputs exist, as the steps resolve them; remote references are skipped."""

    def setUp(self):
        self.server = _start_server()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def run_plan(self, plan: str, files: dict[str, Any], *extra: str) -> tuple[int, str, str]:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "plan.yaml").write_text(plan, encoding="utf-8")
            for name, content in files.items():
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                if isinstance(content, bytes):
                    (root / name).write_bytes(content)
                else:
                    (root / name).write_text(content, encoding="utf-8")
            (root / "check.env").write_text(
                f"TWX_URL=http://127.0.0.1:{self.server.server_port}/Thingworx\nTWX_APPKEY=k\n", encoding="utf-8")
            argv = ["load.py", "-c", "plan.yaml", "--env-file", "check.env", *extra]
            out, err, code = io.StringIO(), io.StringIO(), 0
            with chdir(root), mock.patch.dict(load.os.environ, {}, clear=True), \
                    mock.patch.object(load.sys, "argv", argv), \
                    redirect_stdout(out), redirect_stderr(err):
                try:
                    load.main()
                except SystemExit as stop:
                    code = stop.code or 0
        return code, out.getvalue(), err.getvalue()

    def test_missing_local_inputs_fail_the_dry_run(self):
        plan = ("import_order:\n- action: rest_call\n  service: /Thingworx/X\n  payload_file: body.json\n"
                "- action: import_file\n  files: [a.xml]\n  folders: [{name: entities}]\n"
                "- action: upload_file_tree\n  source: tree\n  target: /t\n"
                "- action: import_extension\n  files: [https://example.com/x.zip, ext.zip]\n")
        code, _, err = self.run_plan(plan, {})
        self.assertNotEqual(0, code)
        for line in ("[1] file not found", "[2] file not found", "[2] folder not found", "[3] source not found",
                     "[4] file not found"):
            self.assertIn(line, err)
        self.assertNotIn("example.com", err)
        code, out, err = self.run_plan(plan, {"body.json": "{}", "a.xml": "<Entities/>", "entities/b.xml": "<Entities/>",
                                               "tree/f.txt": "x", "ext.zip": ""})
        self.assertEqual(0, code, err)
        self.assertIn("Dry-run complete", out)

    def test_inputs_after_a_step_that_writes_files_are_only_noted(self):
        plan = ("import_order:\n- action: shell\n  command: echo\n"
                "- action: import_file\n  files: [made.xml]\n")
        code, out, err = self.run_plan(plan, {})
        self.assertEqual(0, code, err)
        self.assertIn("note [2] file not found", out)

    def test_import_data_checks_its_files_with_and_without_files_zipped(self):
        """files are paths of their own, read after the members of files_zipped."""
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("inside.twx", "member")
        data_zip = buffer.getvalue()
        with_zip = "import_order:\n- action: import_data\n  files_zipped: data.zip\n  files: [single.twx]\n"
        without_zip = "import_order:\n- action: import_data\n  files: [single.twx]\n"
        for plan in (with_zip, without_zip):
            for extra in ((), ("--apply",)):
                with self.subTest(plan=plan, extra=extra):
                    self.server.posted.clear()
                    code, _, err = self.run_plan(plan, {"data.zip": data_zip}, *extra)
                    self.assertNotEqual(0, code)
                    self.assertIn("[1] file not found", err)
                    self.assertIn("single.twx", err)
                    self.assertEqual([], self.server.posted)
        code, _, err = self.run_plan(with_zip, {"data.zip": data_zip, "single.twx": "single"}, "--apply")
        self.assertEqual(0, code, err)
        bodies = [text for path, _, text in self.server.posted if path.startswith("/Thingworx/DataImporter")]
        self.assertEqual(2, len(bodies))
        self.assertIn("member", bodies[0])
        self.assertIn("single", bodies[1])


class TlsVerificationTest(unittest.TestCase):
    def test_certificates_are_checked_unless_insecure(self):
        self.assertEqual(ssl.CERT_REQUIRED, load.SSL_CONTEXT.verify_mode)
        self.assertTrue(load.SSL_CONTEXT.check_hostname)
        saved = (load.SSL_CONTEXT.check_hostname, load.SSL_CONTEXT.verify_mode)
        try:
            load.allow_insecure_tls()
            self.assertEqual(ssl.CERT_NONE, load.SSL_CONTEXT.verify_mode)
            self.assertFalse(load.SSL_CONTEXT.check_hostname)
        finally:
            load.SSL_CONTEXT.verify_mode = saved[1]
            load.SSL_CONTEXT.check_hostname = saved[0]

    def test_the_opener_uses_the_shared_context(self):
        https = [h for h in load.TWX_OPENER.handlers if isinstance(h, urllib.request.HTTPSHandler)]
        self.assertIs(load.SSL_CONTEXT, https[0]._context)


if __name__ == "__main__":
    unittest.main()
