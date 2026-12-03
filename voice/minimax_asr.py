"""MiniMax speech-to-text client. Standard library only: the SteamOS image has no requests."""
import io
import json
import urllib.error
import urllib.request
import uuid
import wave

API_URL = 'https://api.minimax.cn/v1/speech_to_text'
MODEL = 'asr-1.0'
SAMPLE_RATE = 16000
MAX_SECONDS = 500
MAX_BYTES = 50 * 1024 * 1024

# Languages accepted by the `language` request header. Empty means mixed-language mode.
LANGUAGES = ('', 'zh', 'yue', 'ja', 'ko', 'th', 'vi', 'id', 'ms', 'fil',
             'en', 'fr', 'de', 'es', 'it', 'pt', 'pl', 'ru', 'uk', 'ar', 'tr')

ERRORS = {
    400: '语音参数不合法，单次录音不能超过 500 秒，请重试。',
    401: 'MiniMax API Key 无效，请在语音设置中重新填写。',
    402: 'MiniMax 账户余额不足，请在开放平台充值后重试。',
    413: '录音文件过大，请缩短单次录音。',
    422: '录音内容未通过审核，请重新说一次。',
    429: 'MiniMax 请求过于频繁，请稍后重试。',
    500: 'MiniMax 服务暂时不可用，请稍后重试。',
}


def wav_bytes(pcm):
    """Wrap 16 kHz mono signed 16-bit PCM in a WAV container."""
    buffer = io.BytesIO()
    with wave.open(buffer, 'wb') as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(SAMPLE_RATE)
        handle.writeframes(pcm)
    return buffer.getvalue()


def build_multipart(fields, filename, content, content_type='audio/wav'):
    """Build a multipart/form-data body without third-party helpers."""
    boundary = '----WoWDeckInput' + uuid.uuid4().hex
    parts = []
    for name, value in fields.items():
        parts.append(('--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n%s\r\n'
                      % (boundary, name, value)).encode())
    parts.append(('--%s\r\nContent-Disposition: form-data; name="file"; filename="%s"\r\n'
                  'Content-Type: %s\r\n\r\n' % (boundary, filename, content_type)).encode())
    parts.append(content)
    parts.append(('\r\n--%s--\r\n' % boundary).encode())
    return b''.join(parts), 'multipart/form-data; boundary=' + boundary


def extract_key(text):
    """Accept a bare key, or a copied page that contains the key among other text."""
    value = (text or '').strip()
    if not value:
        raise ValueError('没有读到 API Key')
    if len(value) <= 200 and not any(ch.isspace() for ch in value):
        return value
    tokens = [item for item in value.replace('\t', ' ').split()
              if 20 <= len(item) <= 200 and not any(ch.isspace() for ch in item)]
    if tokens:
        return max(tokens, key=len)
    raise ValueError('读到的内容不像 API Key，请只复制 Key 本身')


def error_message(payload, code):
    """Read the OpenAI-style error body, then fall back to a fixed Chinese message."""
    try:
        data = json.loads(payload.decode('utf-8', 'replace'))
        error = data.get('error')
        if isinstance(error, dict):
            message = error.get('message')
            if isinstance(message, str) and message.strip():
                return message.strip()[:160]
        if isinstance(error, str) and error.strip():
            return error.strip()[:160]
    except (ValueError, AttributeError):
        pass
    return ERRORS.get(code, 'MiniMax 请求失败（HTTP %d）。' % code)


def recognize(pcm, api_key, model=MODEL, language='', timeout=60, url=API_URL):
    """Send recorded PCM to MiniMax and return the recognized text."""
    if not isinstance(api_key, str) or not api_key.strip():
        raise RuntimeError('尚未设置 MiniMax API Key，请在语音设置中填写。')
    if language not in LANGUAGES:
        language = ''
    if len(pcm) < 2:
        raise RuntimeError('没有录音内容，请按住听写键说话。')
    body, content_type = build_multipart({'model': model}, 'audio.wav', wav_bytes(pcm))
    request = urllib.request.Request(url, data=body, method='POST')
    request.add_header('Authorization', 'Bearer ' + api_key.strip())
    request.add_header('Content-Type', content_type)
    if language:
        request.add_header('language', language)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = response.read()
    except urllib.error.HTTPError as error:
        raise RuntimeError(error_message(error.read(), error.code)) from None
    except urllib.error.URLError:
        raise RuntimeError('无法连接 MiniMax 服务，请检查网络后重试。') from None
    except OSError:
        raise RuntimeError('无法连接 MiniMax 服务，请检查网络后重试。') from None
    try:
        data = json.loads(payload.decode('utf-8', 'replace'))
    except ValueError:
        raise RuntimeError('MiniMax 返回了无法解析的结果，请重试。') from None
    if not isinstance(data, dict):
        raise RuntimeError('MiniMax 返回了无法解析的结果，请重试。')
    text = data.get('text')
    if not isinstance(text, str) or not text.strip():
        raise RuntimeError('没有识别到文字，请靠近麦克风再试一次。')
    return text.strip()
