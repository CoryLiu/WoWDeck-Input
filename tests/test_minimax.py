import asyncio
import io
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import AsyncMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'voice'))
import minimax_asr
import model
import worker
from voice.control import mask_key


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def read(self):
        return self.payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class MiniMaxClient(unittest.TestCase):
    def test_wav_container(self):
        data = minimax_asr.wav_bytes(b'\x00\x01'*16000)
        self.assertTrue(data.startswith(b'RIFF'))
        self.assertIn(b'WAVE', data[:12])
        self.assertIn(b'fmt ', data[:40])
        self.assertEqual(len(data), 44+32000)

    def test_multipart_body(self):
        body, content_type = minimax_asr.build_multipart({'model': 'asr-1.0'}, 'audio.wav', b'abc')
        self.assertTrue(content_type.startswith('multipart/form-data; boundary='))
        self.assertIn(b'name="model"', body)
        self.assertIn(b'asr-1.0', body)
        self.assertIn(b'filename="audio.wav"', body)
        self.assertTrue(body.endswith(b'--\r\n'))

    def test_missing_key_is_rejected(self):
        with self.assertRaises(RuntimeError):
            minimax_asr.recognize(b'\x00\x00', '')

    def test_recognize_returns_text(self):
        seen = {}

        def fake_urlopen(request, timeout=None):
            seen['auth'] = request.get_header('Authorization')
            seen['type'] = request.get_header('Content-type')
            seen['body'] = request.data
            return FakeResponse(json_bytes({'text': ' 你好世界 ', 'duration': 1.2}))

        with patch.object(minimax_asr.urllib.request, 'urlopen', fake_urlopen):
            text = minimax_asr.recognize(b'\x00\x00'*100, 'dummykey-test')
        self.assertEqual(text, '你好世界')
        self.assertEqual(seen['auth'], 'Bearer dummykey-test')
        self.assertIn('multipart/form-data', seen['type'])

    def test_language_header(self):
        seen = {}

        def fake_urlopen(request, timeout=None):
            seen['language'] = request.get_header('Language')
            return FakeResponse(json_bytes({'text': 'hi'}))

        with patch.object(minimax_asr.urllib.request, 'urlopen', fake_urlopen):
            minimax_asr.recognize(b'\x00\x00'*100, 'dummykey-test', language='en')
        self.assertEqual(seen['language'], 'en')

    def test_http_error_becomes_chinese_message(self):
        def fake_urlopen(request, timeout=None):
            raise urllib.error.HTTPError('https://api.minimax.cn', 401, 'unauthorized', {}, io.BytesIO(b'{}'))

        with patch.object(minimax_asr.urllib.request, 'urlopen', fake_urlopen):
            with self.assertRaises(RuntimeError) as caught:
                minimax_asr.recognize(b'\x00\x00'*100, 'dummykey-test')
        self.assertIn('API Key', str(caught.exception))

    def test_network_error_becomes_chinese_message(self):
        def fake_urlopen(request, timeout=None):
            raise urllib.error.URLError('offline')

        with patch.object(minimax_asr.urllib.request, 'urlopen', fake_urlopen):
            with self.assertRaises(RuntimeError) as caught:
                minimax_asr.recognize(b'\x00\x00'*100, 'dummykey-test')
        self.assertIn('网络', str(caught.exception))

    def test_empty_text_is_an_error(self):
        with patch.object(minimax_asr.urllib.request, 'urlopen', lambda request, timeout=None: FakeResponse(json_bytes({'text': ''}))):
            with self.assertRaises(RuntimeError):
                minimax_asr.recognize(b'\x00\x00'*100, 'dummykey-test')


def json_bytes(value):
    import json
    return json.dumps(value).encode()


class MaskKey(unittest.TestCase):
    def test_only_the_tail_is_shown(self):
        self.assertEqual(mask_key('dummykey-abcdefgh1234'), '••••1234')
        self.assertEqual(mask_key(''), '')
        self.assertEqual(mask_key(None), '')


class Settings(unittest.TestCase):
    def test_provider_defaults_to_doubao(self):
        self.assertEqual(model.validate({})['voiceProvider'], 'doubao')

    def test_minimax_key_is_kept(self):
        config = model.validate({'voiceProvider': 'minimax', 'minimaxKey': ' dummykey-test ', 'minimaxLanguage': 'zh'})
        self.assertEqual(config['voiceProvider'], 'minimax')
        self.assertEqual(config['minimaxKey'], 'dummykey-test')
        self.assertEqual(config['minimaxLanguage'], 'zh')

    def test_invalid_values_fall_back(self):
        config = model.validate({'voiceProvider': 'other', 'minimaxKey': 42, 'minimaxLanguage': 'xx'})
        self.assertEqual(config['voiceProvider'], 'doubao')
        self.assertEqual(config['minimaxKey'], '')
        self.assertEqual(config['minimaxLanguage'], '')


class MiniMaxWorker(unittest.IsolatedAsyncioTestCase):
    def session(self, tmp, **env):
        with patch.dict('os.environ', {'WDI_VOICE_PROVIDER': 'minimax', 'WDI_MINIMAX_KEY': 'dummykey-test', **env}):
            return worker.Session(Path(tmp))

    async def test_no_browser_command_is_issued(self):
        with tempfile.TemporaryDirectory() as tmp:
            session = self.session(tmp)
            self.assertEqual(session.provider, 'minimax')
            session.start_stream()
            self.assertIsNotNone(session.pending_id)
            self.assertFalse((Path(tmp)/'command.json').exists())

    async def test_recording_is_uploaded_and_pasted(self):
        with tempfile.TemporaryDirectory() as tmp:
            session = self.session(tmp)
            session.enabled = session.signed = True
            await session.update_ui('ui game')
            session.target = (':1', '99', '123')
            session.start_stream()
            session.capture = asyncio.create_task(asyncio.sleep(0, result=b'\x01\x00'*10000))
            with patch.object(worker, 'send'), patch.object(worker, 'focused_game', return_value=session.target), \
                 patch.object(minimax_asr, 'recognize', return_value='你好世界') as recognize, \
                 patch.object(session, 'paste', new=AsyncMock()) as paste:
                await session.finish()
            self.assertTrue(recognize.called)
            self.assertEqual(paste.await_args.args[0], '你好世界')
            # The upload replaces the live socket, so nothing stays pending.
            self.assertIsNone(session.pending_id)

    async def test_failed_upload_reports_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            session = self.session(tmp)
            session.enabled = session.signed = True
            await session.update_ui('ui game')
            session.target = (':1', '99', '123')
            session.start_stream()
            session.capture = asyncio.create_task(asyncio.sleep(0, result=b'\x01\x00'*10000))
            with patch.object(worker, 'send'), patch.object(worker, 'focused_game', return_value=session.target), \
                 patch.object(minimax_asr, 'recognize', side_effect=RuntimeError('MiniMax API Key 无效')), \
                 patch.object(session, 'paste', new=AsyncMock()) as paste:
                await session.finish()
            self.assertFalse(paste.called)
            self.assertEqual(session.phase, 'error')
            self.assertIn('API Key', session.credit)


if __name__ == '__main__':
    unittest.main()
