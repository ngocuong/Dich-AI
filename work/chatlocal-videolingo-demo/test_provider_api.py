"""Offline provider tests. No network, real accounts or source material needed."""
from contextlib import ExitStack
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import httpx
import demo
import asr_settings as asr
import translation_api as api

HOST = f"127.0.0.1:{demo.PORT}"
URL = "https://example.invalid/v1"
TEST_KEY = "dummy-credential-primary"
BACKUP = "dummy-credential-backup"


class Connection:
    def __init__(self, request):
        self.request, self.response = io.BytesIO(request), io.BytesIO()

    def makefile(self, *args):
        return self.request

    def sendall(self, block):
        self.response.write(block)


class ProviderTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.temp = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        for module, attr, value in (
            (api, "SETTINGS", self.temp / "deepseek.json"), (api, "USAGE", self.temp / "usage.json"),
            (api, "_cooldown", {}), (asr, "CONFIG_PATH", self.temp / "asr_api.json"),
            (demo, "JOBS", self.temp), (demo, "ROOT", self.temp),
            (demo, "API_CONFIG", self.temp / "missing.json"), (demo, "TOKEN", "offline"),
        ):
            stack.enter_context(patch.object(module, attr, value))
        self.license = stack.enter_context(patch.object(demo, "license_status", return_value={"ok": True}))
        stack.enter_context(patch.object(demo.Handler, "log_message"))
        stack.enter_context(patch.object(demo, "urlopen", side_effect=AssertionError("offline")))
        self.http = stack.enter_context(patch.object(api.httpx, "post"))
        self.http.return_value = httpx.Response(200, json={
            "choices": [{"message": {"content": "OK"}}], "usage": {"prompt_tokens": 4, "completion_tokens": 1}})

    def request(self, path, payload=None, expected=200, token="offline", origin="http://" + HOST, reveal=False):
        body = json.dumps(payload).encode() if payload is not None else b""
        method = "POST" if payload is not None else "GET"
        headers = (f"{method} {path} HTTP/1.1\r\nHost: {HOST}\r\nOrigin: {origin}\r\n"
                   f"X-Demo-Token: {token}\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n")
        connection = Connection(headers.encode() + body)
        demo.Handler(connection, ("127.0.0.1", 1234), Mock())
        head, result = connection.response.getvalue().split(b"\r\n\r\n", 1)
        self.assertEqual(int(head.split()[1]), expected, result[:180])
        self.assertIn(b"Cache-Control: no-store", head)
        if not reveal:
            self.assertNotIn(TEST_KEY.encode(), result)
            self.assertNotIn(BACKUP.encode(), result)
        return result.decode() if path == "/" else json.loads(result)

    def add(self, key=TEST_KEY):
        return self.request("/deepseek-settings", {"action":"add", "base_url": URL,
                            "model":"test-model", "api_key":key})

    def enable(self):
        return self.request("/deepseek-settings", {"action":"enable", "enabled":True})

    def test_default_and_page(self):
        self.assertFalse(api.enabled())
        self.assertEqual(asr.automatic_keys(), [])
        self.assertTrue(demo.setup_missing())
        page = self.request("/")
        for name in ("translation-add", "asr-add", "asr-reveal"):
            self.assertIn(f'id="{name}"', page)
        self.assertNotIn("asr-felo", page)
        self.assertNotIn("__TOKEN__", page)
        self.assertFalse(self.request("/state")["translationApi"]["enabled"])
        self.http.assert_not_called()

    def test_deny_unlicensed_and_wrong_origin(self):
        for path in ("/deepseek-settings", "/asr-keys", "/asr-settings"):
            self.request(path, {"action":"reveal"}, 403, token="wrong")
            self.request(path, {"action":"reveal"}, 403, origin="https://example.invalid")
            self.license.return_value = {"ok":False}
            self.request(path, {"action":"reveal"}, 402)
            self.license.return_value = {"ok":True}

    def test_asr_storage_reveal_remove(self):
        item = {"name":"alibaba", "action":"add", "url": URL, "model":"test-asr",
                "paid":True, "api_key":TEST_KEY}
        self.request("/asr-keys",item)
        self.request("/asr-keys",item,400)
        self.request("/asr-keys",dict(item,paid=False,api_key=BACKUP))
        self.assertEqual([k["api_key"] for _, k in asr.automatic_keys()],[BACKUP,TEST_KEY])
        self.request("/state")
        keys = self.request("/asr-keys", {"action":"reveal"},reveal=True)["keys"]
        self.assertEqual(keys[0]["value"],BACKUP)
        self.request("/asr-settings",{"alibaba":{"url":"https://other.invalid"}},400)
        for key in keys:
            self.request("/asr-keys",{"action":"delete","name":"alibaba","id":key["id"]})
        self.assertFalse(asr.automatic_keys())

    def test_king_only_without_chatlocal_or_gemini(self):
        self.add()
        self.assertFalse(api.enabled())
        self.enable()
        self.assertEqual(demo.setup_missing(),[])
        self.assertEqual(demo.review_order(),["deepseek"])
        self.assertEqual(demo.pooled_answer("test"),"OK")
        self.assertEqual(self.http.call_args.args[0],URL+"/chat/completions")
        self.assertEqual(self.http.call_args.kwargs["json"]["model"],"test-model")
        self.assertEqual(self.request("/state")["translationApi"]["usage"]["calls"],1)

    def test_failover_and_safe_errors(self):
        self.add()
        self.add(BACKUP)
        self.enable()
        ok=self.http.return_value
        self.http.side_effect=[httpx.Response(429,text=TEST_KEY),ok,ok]
        self.assertEqual(api.answer("sample"),"OK")
        self.assertEqual(api.answer("sample"),"OK")
        self.assertEqual([call.kwargs["headers"]["Authorization"] for call in self.http.call_args_list],
                         ["Bearer "+k for k in (TEST_KEY,BACKUP,BACKUP)])
        self.http.side_effect=[httpx.Response(401,text=BACKUP)]
        with self.assertRaisesRegex(RuntimeError,"HTTP 401") as raised:
            api.answer("sample")
        self.assertNotIn(BACKUP,str(raised.exception))

    def test_remove_and_reorder_accounts(self):
        self.add()
        second=self.add(BACKUP)["accounts"][1]["id"]
        self.enable()
        cfg=self.request("/deepseek-settings",{"action":"primary","id":second})
        self.assertEqual(cfg["accounts"][0]["id"],second)
        self.request("/deepseek-settings",{"action":"test","id":second})
        for entry in cfg["accounts"]:
            self.request("/deepseek-settings",{"action":"delete","id":entry["id"]})
        self.assertFalse(api.enabled())
        self.assertTrue(demo.setup_missing())

    def test_failure_keeps_completed_subtitles(self):
        self.add()
        self.enable()
        job=self.temp / "job"
        job.mkdir()
        data={(i,"00:00:00,000 --> 00:00:01,000"): "测试" for i in range(1,10)}
        demo.write_srt(job / "goc.srt",data)
        first=[{"id":i,"vi":"Thử","uncertain":False} for i in range(1,9)]
        self.http.side_effect=[httpx.Response(200,json={"choices":[{"message":{"content":json.dumps(first)}}]}),
                               httpx.Response(503)]
        with patch.object(demo,"verify_chinese",return_value={}), patch.object(demo,"_pack",return_value=""), \
             patch.object(demo,"strip_term_marks",side_effect=lambda t:t), self.assertRaises(RuntimeError):
            demo.review(job,9,identify=lambda *a:{"area":"test","school":""})
        self.assertEqual(len(json.loads((job/"tien-do.json").read_text())),8)
        self.assertEqual(demo.read_srt(job/"goc.srt"),data)

    def test_empty_and_invalid_endpoints(self):
        for url in ("", "http://example.invalid", URL+"?key=hidden", "https://user@example.invalid"):
            self.request("/deepseek-settings", {"action":"add","model":"example","base_url":url,"api_key":TEST_KEY},400)
        self.assertFalse(api.SETTINGS.exists())


if __name__=="__main__":
    unittest.main()
