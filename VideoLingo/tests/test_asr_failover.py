"""Offline checks for Alibaba rotation and direct local fallback."""
from contextlib import contextmanager, ExitStack
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import httpx
import numpy as np
import asr_settings
from core.asr_backend import qwen_asr_local as q


class FailoverTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        path = Path(self.stack.enter_context(TemporaryDirectory())) / 'asr_api.json'
        self.path = path
        self.data = {
            'infron': {'enabled':True, 'api_key':'unused'},
            'felo': {'enabled':False,'api_key':'felo-one','extra_keys':[
                {'id':'b','label':'F2','paid':False,'api_key':'felo-two'}]},
            'alibaba': {'enabled':False,'api_key':'ali-free','paid_api_key':'ali-paid',
                        'selected_key':'paid','extra_keys':[
                         {'id':'a','label':'A2','paid':False,'api_key':'ali-free2'}]},
        }
        for name in ("alibaba", "felo"):
            self.data[name].update(url="https://example.invalid/asr", model="fake")
        path.write_text(json.dumps(self.data))
        self.stack.enter_context(patch.object(asr_settings,'CONFIG_PATH',path))
        self.post=self.stack.enter_context(patch.object(httpx,'post',side_effect=self.request))
        self.calls=[]
        self.local=[]
        self.status={}
        self.language='zh'
        self.n=1
        for name,value in {
            'resolve_engine':lambda:'mlx','model_size':lambda:'1.7b','load_key':lambda key:self.language,
            'load_audio_segment':lambda *a:np.zeros(q.SAMPLE_RATE*self.n,dtype=np.float32),
            'split_windows':lambda arr:[(i*q.SAMPLE_RATE,(i+1)*q.SAMPLE_RATE) for i in range(self.n)],
            'trim_speech_windows':lambda raw,windows:windows, 'check_cancel':lambda:None,
            'term_fixes':lambda:[], 'asr_hotwords':lambda:[], 'rprint':lambda *args:None,
            'asr_session':self.session,'transcribe_window':self.local_window,
            '_align':lambda engine,model,jobs: [[(text,.1,.7)] for clip,text,lang in jobs],
        }.items():
            self.stack.enter_context(patch.object(q,name,value))

    @contextmanager
    def session(self,*args):
        yield lambda *args,**kw:('Chinese','本地')

    def local_window(self,run,raw,a,b,*args,**kw):
        self.local.append(a)
        return [(a,b,'Chinese','本地')]

    def request(self,url,**kwargs):
        key=kwargs['headers']['Authorization'][7:]
        self.calls.append(key)
        value=self.status.get(key,401)
        if callable(value):
            value=value()
        if isinstance(value,Exception):
            raise value
        if isinstance(value,dict):
            return httpx.Response(200,json=value)
        if value!=200:
            return httpx.Response(value,json={'error':'rejected'})
        if key.startswith('ali'):
            return httpx.Response(200,json={'output':{'sentence':{'text':'阿里','words':[
                {'text':'阿里','begin_time':100,'end_time':700}]}}})
        return httpx.Response(200,json={'text':'备用'})

    def transcribe(self):
        return q.transcribe_audio('test.wav','test.wav',10,10+self.n)['segments']

    def test_legacy_provider_ignored_after_alibaba(self):
        self.status={'ali-free':402, 'ali-free2':429, 'ali-paid':403, 'felo-one':500, 'felo-two':200}
        self.assertEqual(self.transcribe()[0]['text'],'本地')
        self.assertEqual(self.calls,['ali-free','ali-free2','ali-paid'])
        self.assertEqual(self.local,[0])
        self.assertEqual(json.loads(self.path.read_text()),self.data)

    def test_first_success_never_uses_paid(self):
        self.status={'ali-free':200}
        segments=self.transcribe()
        self.assertEqual(self.calls,['ali-free'])
        self.assertEqual(segments[0]['start'],10.1)
        self.assertEqual(segments[0]['end'],10.7)

    def test_missing_timestamp_and_timeout_then_paid(self):
        self.status={'ali-free':{'output':{'text':'阿里'}},'ali-free2':httpx.ReadTimeout('Timeout'),'ali-paid':200}
        self.assertEqual(self.transcribe()[0]['text'],'阿里')
        self.assertEqual(self.calls,['ali-free','ali-free2','ali-paid'])

    def test_all_rejected_go_local_once_per_window(self):
        self.n=5
        self.assertEqual([s['text'] for s in self.transcribe()],['本地']*5)
        self.assertEqual(self.calls,['ali-free','ali-free2','ali-paid'])
        self.assertEqual(len(self.local),5)

    def test_keep_successful_windows_in_order(self):
        self.n=2
        answers=iter([200,401])
        self.status={'ali-free':lambda:next(answers),'felo-one':200}
        segments=self.transcribe()
        self.assertEqual([s['text'] for s in segments],['阿里','本地'])
        self.assertEqual([s['start'] for s in segments],[10.1,11.1])
        self.assertEqual(self.calls,['ali-free','ali-free','ali-free2','ali-paid'])

    def test_invalid_api_response_does_not_drop_audio(self):
        self.status={'ali-free':{'code':'InvalidApiKey'},'ali-free2':{},'ali-paid':{'output':{}},
                     'felo-one':{'error':'denied'},'felo-two':200}
        self.assertEqual(self.transcribe()[0]['text'],'本地')
        self.assertEqual(len(self.calls),3)

    def test_no_cloud_keys(self):
        self.path.unlink()
        self.assertEqual(self.transcribe()[0]['text'],'本地')
        self.assertEqual(self.calls,[])

    def test_duplicates_do_not_resend(self):
        self.data['alibaba']['extra_keys'][0]['api_key']='ali-free'
        self.path.write_text(json.dumps(self.data))
        self.transcribe()
        self.assertEqual(self.calls,['ali-free','ali-paid'])

    def test_auto_detect_tries_alibaba(self):
        self.language='auto'
        self.status={'ali-free':200}
        def plan(run,raw,windows):
            self.assertEqual(run(raw,None),('Chinese','阿里'))
            return [('Chinese',None)]
        with patch.object(q,'plan_languages',plan):
            self.transcribe()
        self.assertEqual(self.calls,['ali-free'])


if __name__=='__main__':
    unittest.main()
