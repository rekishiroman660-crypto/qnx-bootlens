import json
import threading
import unittest
import urllib.request
import urllib.error
from http.server import ThreadingHTTPServer
from bootlens.server import Handler
class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
        cls.base=f'http://127.0.0.1:{cls.server.server_port}'
    @classmethod
    def tearDownClass(cls):cls.server.shutdown();cls.server.server_close();cls.thread.join()
    def get(self,path):return urllib.request.urlopen(self.base+path)
    def post(self,body,headers=None):
        return urllib.request.urlopen(urllib.request.Request(self.base+'/analyze',data=body,headers=headers or {'Content-Type':'application/json'}))
    def test_ui_serves_local_html(self):
        self.assertIn(b'<title>BootLens',self.get('/').read())
    def test_actual_analysis_api(self):
        examples=json.load(self.get('/examples'))
        for name,status in [('broken','ISSUES'),('fixed','NO_FINDINGS'),('unsupported','INCOMPLETE')]:
            result=json.load(self.post(json.dumps({'text':examples[name],'contract':examples['contract']}).encode()))
            self.assertEqual(result['status'],status)
    def test_reject_cross_origin(self):
        with self.assertRaises(urllib.error.HTTPError) as e:self.post(b'{}',{'Content-Type':'application/json','Origin':'https://example.com'})
        self.assertEqual(e.exception.code,403)
    def test_reject_oversized(self):
        with self.assertRaises(urllib.error.HTTPError) as e:self.post(b'x'*256001)
        self.assertEqual(e.exception.code,413)
    def test_reject_bad_json(self):
        with self.assertRaises(urllib.error.HTTPError) as e:self.post(b'bad')
        self.assertEqual(e.exception.code,400)
    def test_reject_invalid_contract(self):
        with self.assertRaises(urllib.error.HTTPError) as e:self.post(b'{"text":"hi","contract":[]}')
        self.assertEqual(e.exception.code,400)
    def test_unknown_path(self):
        with self.assertRaises(urllib.error.HTTPError) as e:self.get('/secret')
        self.assertEqual(e.exception.code,404)
