"""Generate reusable activity illustrations without sending diary text to the image API."""
import hashlib
import fcntl
import ipaddress
import json
import os
import re
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse

import requests


from activity_catalog import CATALOG

ACTIVITIES = {item['id']: item['image_prompt'] for item in CATALOG}
PERSON_ACTIVITIES = {key for key,prompt in ACTIVITIES.items() if re.search(r'\b(person|people|friends|hands?|human)\b',prompt)}
REFERENCE_DIR = Path(__file__).parent / 'data' / 'activity-reference'
IMAGE_JOB_TTL = 600

# Human scenes use a new cache namespace; existing object-only artwork stays reusable.
FIGURE_POLICY_VERSION = 'warm-activity-v2-complete-figures'
OBJECT_SCENES = {
    'yoga': 'a yoga mat, two yoga blocks and a folded towel in an airy room',
    'walk': 'a quiet garden footpath under leafy trees with an empty bench',
    'natural_breath': 'an empty reading chair with a cushion beside an open window and a small plant',
    'body_scan': 'a cozy unoccupied sofa, a neatly folded blanket and soft window light',
    'shoulder_roll': 'an empty wooden chair with a plain cushion beside a tidy desk and a potted plant',
    'hand_stretch': 'a clear wooden desk with a soft wrist cushion and a small plant',
    'ankle_mobility': 'an empty chair beside a soft rug and a pair of slippers placed on the floor',
    'wall_stretch': 'a clear sunlit wall beside a yoga mat and a small plant',
    'window_sun': 'an empty armchair beside a sunny window with soft curtains',
    'cloud_watch': 'soft clouds drifting above a quiet park bench',
    'water_watch': 'a riverside bench behind a safe railing with gentle ripples on the water',
    'garden_walk': 'a flat garden path surrounded by flowers and green plants',
    'photo_walk': 'fallen leaves along a quiet sidewalk with a small camera resting on a bench',
    'plant_care': 'a potted plant, a small watering can and a leaf cloth on a windowsill',
    'flower_arrange': 'simple flowers in a ceramic vase with a few stems on a wooden table',
    'warm_water': 'a plain glass of warm water on a quiet kitchen table',
    'easy_cooking': 'fresh vegetables, a cutting board and a small saucepan in a tidy kitchen',
    'favorite_song': 'headphones resting beside a music player and a cozy empty chair',
    'gentle_hum': 'a small music player beside a sunny window and an empty armchair',
    'slow_sway': 'a small speaker beside an uncluttered cozy living room',
    'free_doodle': 'a sketchbook with playful doodles and a pencil on a desk',
    'watercolor': 'soft color swatches on paper beside a brush and a watercolor palette',
    'origami': 'a few folded pastel paper boats beside colorful paper squares',
    'clay_play': 'a small rounded clay model with simple modeling tools on a table',
    'postcard': 'a blank postcard, a pen and a small flower on a desk',
    'free_journal': 'an open notebook with abstract unreadable marks and a pen under a warm lamp',
    'desk_corner': 'a tidy desk corner with a notebook, a cup and a plant',
    'fresh_bedding': 'a neatly made empty bed with soft cream bedding and pillows',
    'warm_shower': 'a quiet empty bathroom, a shower, folded towels and gentle steam',
    'soft_blanket': 'a folded blanket and a soft cushion on an empty cream sofa',
    'screen_break': 'a phone placed face down on a table beside a window overlooking trees',
    'friendly_chat': 'two empty armchairs around a small table with two warm drinks',
    'kind_note': 'a small blank note beside a journal, a pen and a cup of tea',
    'photo_album': 'an open photo album with abstract travel landscapes on a wooden table',
}


class ImageError(Exception):
    pass


class ImageService:
    def __init__(self, directory, max_workers=2, gender=None):
        self.gender = gender
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.model = os.getenv('IMAGE_MODEL', 'gpt-image-2.6')
        self.base = os.getenv('IMAGE_BASE_URL', 'https://grsai.dakka.com.cn').rstrip('/')
        self.key = os.getenv('IMAGE_API_KEY', '')
        self.pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix='activity-image')
        self.lock = threading.Lock()
        self.active = set()
        self.file_locks = {}
        self.file_store = None

    def cache_version(self, category):
        policy = FIGURE_POLICY_VERSION if category in PERSON_ACTIVITIES else 'warm-activity-v1'
        return hashlib.sha256((self.model + ':' + policy + (':'+self.gender if self.gender and category in PERSON_ACTIVITIES else '')).encode()).hexdigest()[:16]

    def path(self, category, suffix):
        version = self.cache_version(category)
        path = self.directory / f'{version}-{category}.{suffix}'
        if self.file_store and suffix in ('image', 'json'):
            self.file_store.load(path, refresh=suffix == 'json')
        return path

    def _read(self, category):
        reference = self.reference(category)
        if reference:
            return {'status': 'succeeded', 'reference': True,
                    'url': f'/api/activity-images/{category}/file?profile={self.gender or "neutral"}&v=reference-v1'}
        if self.path(category, 'image').exists():
            return {'status': 'succeeded', 'url': f'/api/activity-images/{category}/file?profile={self.gender or "neutral"}&v={self.cache_version(category)}'}
        try:
            value = json.loads(self.path(category, 'json').read_text())
            if value.get('status') == 'succeeded':
                value.update(status='failed', error='本地配图缓存缺失，请点击重试下载。')
            return value
        except (OSError, ValueError):
            return {'status': 'idle'}

    def reference(self, category):
        # Bundled, reviewed still lifes are shared across profiles.
        if category not in ACTIVITIES or category in PERSON_ACTIVITIES:
            return None
        path = REFERENCE_DIR / (category + '.webp')
        return path if path.is_file() else None

    def _write(self, category, value):
        path = self.path(category, 'json')
        temporary = path.with_suffix('.tmp')
        temporary.write_text(json.dumps(value))
        temporary.replace(path)
        if self.file_store:
            self.file_store.upload(path)

    def statuses(self, categories, advance=True):
        if self.file_store and advance:
            # Submit/poll independent images together, then join before returning.
            def advance_image(category):
                value = self._read(category)
                if value['status'] in ('queued', 'running'):
                    with self.file_store.lease(self.path(category, 'lock')) as acquired:
                        if acquired:
                            self._generate(category, value.get('task_id'), value.get('remote_url'), value.get('expires_at'))
            with ThreadPoolExecutor(max_workers=4) as workers:
                list(workers.map(advance_image, categories))
        with self.lock:
            result = {}
            for category in categories:
                value = self._read(category)
                # A server restart must not leave a permanent spinner.
                if not self.file_store and value['status'] in ('queued', 'running') and category not in self.active and not self._externally_active(category):
                    value = {'status': 'failed', 'error': '配图生成中断，请点击重试。'}
                result[category] = {k: v for k, v in value.items() if k in ('status', 'url', 'error', 'reference')}
            return result

    def _externally_active(self, category):
        with self.path(category, 'lock').open('a') as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return True
            fcntl.flock(handle, fcntl.LOCK_UN)
            return False

    def start(self, categories, retry=False):
        if not self.key:
            return {c: value if value['status'] == 'succeeded' else
                    {'status': 'unconfigured', 'error': '尚未配置图片服务，暂用活动示意图。'}
                    for c, value in self.statuses(categories, advance=False).items()}
        with self.lock:
            for category in categories:
                value = self._read(category)
                if category in self.active or value['status'] == 'succeeded':
                    continue
                if value['status'] == 'failed' and not retry:
                    continue
                queued = {'status': 'queued', 'task_id': value.get('task_id'), 'remote_url': value.get('remote_url'),
                          'expires_at': time.time() + IMAGE_JOB_TTL}
                if self.file_store:
                    if value['status'] not in ('queued', 'running'):
                        self._write(category, queued)
                    continue
                handle = self.path(category, 'lock').open('a')
                try:
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    handle.close()
                    continue
                self.file_locks[category] = handle
                self.active.add(category)
                self._write(category, queued)
                self.pool.submit(self._generate, category, queued['task_id'], queued['remote_url'], queued['expires_at'])
        return self.statuses(categories, advance=False)

    @staticmethod
    def _check_response(response):
        if response.status_code != 200:
            message = {401: '图片服务密钥无效，请检查配置。', 403: '图片服务拒绝请求，请检查密钥权限。',
                       402: '图片服务余额不足。', 429: '图片服务繁忙，请稍后重试。'}.get(response.status_code, '图片服务暂时不可用，请稍后重试。')
            raise ImageError(message)
        value = response.json()
        if not isinstance(value, dict):
            raise ImageError('图片服务返回格式异常。')
        return value

    def _download(self, url):
        # URLs come from the provider, but must never target local/private services.
        for _ in range(4):
            parsed = urlparse(url)
            if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or parsed.port not in (None, 443):
                raise ImageError('图片下载地址无效。')
            addresses = socket.getaddrinfo(parsed.hostname, 443, type=socket.SOCK_STREAM)
            trusted_cdn = parsed.hostname.endswith('.aitohumanize.com') or parsed.hostname in set(os.getenv('IMAGE_CDN_HOSTS', '').split(','))
            fake_ip_range = ipaddress.ip_network('198.18.0.0/15')
            def allowed(address):
                ip = ipaddress.ip_address(address)
                # Clash-style Fake-IP DNS requires the proxy to resolve the real CDN.
                return ip.is_global or (trusted_cdn and ip in fake_ip_range)
            if not addresses or any(not allowed(item[4][0]) for item in addresses):
                raise ImageError('图片下载地址不可用，请检查代理 DNS 或图片 CDN 配置。')
            with requests.get(url, timeout=(10, 60), stream=True, allow_redirects=False) as response:
                if response.is_redirect:
                    from urllib.parse import urljoin
                    url = urljoin(url, response.headers.get('Location', ''))
                    continue
                if response.status_code != 200:
                    raise ImageError('生成成功，但图片下载失败，请重试。')
                chunks, size = [], 0
                for chunk in response.iter_content(65536):
                    size += len(chunk)
                    if size > 15 * 1024 * 1024:
                        raise ImageError('图片文件过大。')
                    chunks.append(chunk)
                content = b''.join(chunks)
                if not (content.startswith(b'\x89PNG\r\n\x1a\n') or content.startswith(b'\xff\xd8\xff') or (content.startswith(b'RIFF') and content[8:12] == b'WEBP')):
                    raise ImageError('图片服务返回了无法显示的图片。')
                return content
        raise ImageError('图片下载跳转异常。')

    def build_prompt(self, category):
        human = category in PERSON_ACTIVITIES and self.gender in ('male', 'female') and category != 'warm_shower'
        scene = ACTIVITIES[category] if human else OBJECT_SCENES.get(category, ACTIVITIES[category])
        scene = re.sub(r'a close view of\s*', '', scene, flags=re.IGNORECASE)
        prompt = ('Create a beautiful cozy editorial illustration of '+scene+
                  '. Soft watercolor and gouache, warm cream background, muted sage green and honey beige, '
                  'gentle natural light, calm comforting mood, no words, letters, logos or medical claims. '
                  'Square composition with generous negative space. ')
        if human:
            subject = ('two adult men' if self.gender == 'male' else 'two adult women') if category == 'friendly_chat' else ('one adult man' if self.gender == 'male' else 'one adult woman')
            prompt += ('IMPORTANT: show '+subject+' performing the activity, with each complete, naturally proportioned body visible from head to toes. '
                       'Every person must have a visible head, neck, torso, two connected arms with hands, and two connected legs with feet. '
                       'Use a wide full-body view, even for hand-focused activities; keep all body parts inside the image with at least 10 percent margin. '
                       'Choose a clear pose and furniture placement that do not hide the head or limbs. No close-ups, cropped bodies, missing heads, '
                       'amputated or detached limbs, floating hands, extra limbs, mannequins, hollow clothes or invisible people. '
                       'Show only the specified gender, with comfortable everyday clothing. Do not stereotype activity choices.')
        else:
            prompt += ('IMPORTANT: this is an object-only still life or empty setting. No people, human faces, human bodies, human hands, '
                       'body parts, mannequins, dress forms, statues, hollow clothing, or garments arranged in a human silhouette. '
                       'Do not turn an object scene into a faceless or headless person.')
        return prompt

    def _generate(self, category, task_id=None, remote_url=None, expires_at=None):
        deadline = expires_at or time.time() + IMAGE_JOB_TTL
        try:
            if time.time() >= deadline:
                raise ImageError('配图仍未生成完成，请稍后点击重试查询。')
            self._write(category, {'status': 'running', 'task_id': task_id, 'remote_url': remote_url, 'expires_at': deadline})
            headers = {'Authorization': f'Bearer {self.key}'}
            if remote_url:
                value = {'status': 'succeeded', 'results': [{'url': remote_url}]}
            elif task_id:
                value = {'id': task_id, 'status': 'running'}
            else:
                prompt = self.build_prompt(category)
                value = self._check_response(requests.post(self.base + '/v1/api/generate', headers=headers,
                    json={'model': self.model, 'prompt': prompt, 'images': [], 'aspectRatio': '1024x1024',
                          'quality': 'auto', 'replyType': 'json'}, timeout=(10, 180)))
            task_id = value.get('id') or task_id
            while value.get('status') != 'succeeded':
                task_id = value.get('id') or task_id
                if value.get('status') in ('failed', 'error', 'cancelled'):
                    task_id = None
                    raise ImageError('图片生成失败，请稍后重试。')
                if not isinstance(task_id, str) or not task_id:
                    raise ImageError('图片服务未返回有效任务，请检查模型与接口配置。')
                self._write(category, {'status': 'running', 'task_id': task_id, 'expires_at': deadline})
                if time.time() >= deadline:
                    raise ImageError('配图仍未生成完成，请稍后点击重试查询。')
                if not self.file_store:
                    time.sleep(4)
                response = requests.get(self.base + '/v1/api/result', headers=headers,
                                        params={'id': task_id}, timeout=(10, 60))
                if response.status_code == 404:
                    task_id = None
                    raise ImageError('图片任务已过期，请点击重试重新生成。')
                value = self._check_response(response)
                if self.file_store and value.get('status') not in ('succeeded', 'failed', 'error', 'cancelled'):
                    self._write(category, {'status': 'running', 'task_id': task_id, 'expires_at': deadline})
                    return
            results = value.get('results')
            if not isinstance(results, list) or not results or not isinstance(results[0], dict):
                raise ImageError('图片服务没有返回图片。')
            remote_url = results[0].get('url', '')
            self._write(category, {'status': 'running', 'task_id': task_id, 'remote_url': remote_url, 'expires_at': deadline})
            content = self._download(remote_url)
            temporary = self.path(category, 'part')
            temporary.write_bytes(content)
            temporary.replace(self.path(category, 'image'))
            if self.file_store:
                self.file_store.upload(self.path(category, 'image'))
            self._write(category, {'status': 'succeeded', 'task_id': task_id, 'remote_url': remote_url})
        except ImageError as error:
            self._write(category, {'status': 'failed', 'error': str(error), 'task_id': task_id, 'remote_url': remote_url})
        except requests.RequestException:
            self._write(category, {'status': 'failed', 'error': '图片服务连接超时或网络异常，请重试。', 'task_id': task_id, 'remote_url': remote_url})
        except (ValueError, TypeError, KeyError, OSError):
            # Never forward provider response bodies or credentials to the browser.
            self._write(category, {'status': 'failed', 'error': '配图生成或下载失败，请检查图片服务配置后重试。', 'task_id': task_id, 'remote_url': remote_url})
        finally:
            with self.lock:
                self.active.discard(category)
                handle = self.file_locks.pop(category, None)
                if handle:
                    fcntl.flock(handle, fcntl.LOCK_UN)
                    handle.close()
