import hashlib
import time

from .common import InfoExtractor
from ..utils import (
    ExtractorError,
    int_or_none,
    traverse_obj,
    url_or_none,
)


class OlevodIE(InfoExtractor):
    IE_NAME = 'olevod'
    _VALID_URL = r'https?://(?:www\.)?olevod\.com/player/vod/(?P<source>\d+)-(?P<id>\d+)-(?P<episode>\d+)\.html'
    _TESTS = [{
        'url': 'https://www.olevod.com/player/vod/1-31114-1.html',
        'info_dict': {
            'id': '31114-1',
            'ext': 'mp4',
            'title': str,
            'description': str,
            'thumbnail': r're:^https?://.*\.jpg',
            'cast': list,
            'director': str,
            'release_year': int,
        },
    }]

    _API_BASE = 'https://api.olelive.com'
    _IMAGE_BASE = 'https://static.olelive.com'

    @staticmethod
    def _sign_vv(timestamp=None):
        # Reimplementation of the site's `fe()`/`he()` helpers (see tv-pc-main.*.js):
        # obfuscates the current unix timestamp by interleaving 1 bit per decimal
        # digit into 4 lanes, hex-encoding each lane, and splicing those into
        # slices of md5(timestamp). No secret key is involved; the API gateway
        # rejects requests whose `_vv` doesn't decode back to a fresh timestamp.
        ts = str(timestamp if timestamp is not None else int(time.time()))
        lanes = [[], [], [], []]
        for ch in ts:
            bits = format(ord(ch), 'b')
            lanes[0].append(bits[2:3])
            lanes[1].append(bits[3:4])
            lanes[2].append(bits[4:5])
            lanes[3].append(bits[5:])
        hex_lanes = []
        for lane in lanes:
            bits = ''.join(lane)
            value = int(bits, 2) if bits else 0
            h = format(value, 'x')
            if len(h) <= 2:
                h = h.rjust(3, '0')
            hex_lanes.append(h)
        digest = hashlib.md5(ts.encode()).hexdigest()
        return (
            digest[0:3] + hex_lanes[0] + digest[6:11] + hex_lanes[1]
            + digest[14:19] + hex_lanes[2] + digest[22:27] + hex_lanes[3] + digest[30:])

    def _call_api(self, path, video_id, note=None):
        return self._download_json(
            f'{self._API_BASE}{path}', video_id, note=note,
            query={'_vv': self._sign_vv()},
            headers={'Referer': 'https://www.olevod.com/'})

    def _real_extract(self, url):
        vod_id, episode = self._match_valid_url(url).group('id', 'episode')
        video_id = f'{vod_id}-{episode}'
        episode = int(episode)

        detail = self._call_api(
            f'/v1/pub/vod/detail/{vod_id}/true', video_id, 'Downloading video detail')
        info = detail['data']

        episode_info = traverse_obj(
            info, ('urls', lambda _, v: v['index'] == episode), get_all=False) or {}
        episode_url = url_or_none(episode_info.get('url'))
        if not episode_url:
            if episode_info.get('vip'):
                self.raise_login_required('This episode requires a VIP account')
            raise ExtractorError('Could not find a URL for this episode', video_id=video_id)

        formats, subtitles = self._extract_m3u8_formats_and_subtitles(
            episode_url, video_id, 'mp4', m3u8_id='hls',
            headers={'Referer': 'https://www.olevod.com/'})

        thumbnail = traverse_obj(info, ('pic', {lambda p: f'{self._IMAGE_BASE}/{p}' if p else None}))
        cast = [a.strip() for a in (info.get('actor') or '').split('/') if a.strip()]

        return {
            'id': video_id,
            'title': ' '.join(filter(None, [info.get('name'), info.get('sub')])) or info.get('name'),
            'description': info.get('blurb') or info.get('content'),
            'thumbnail': thumbnail,
            'duration': int_or_none(info.get('duration')),
            'cast': cast or None,
            'director': info.get('director') or None,
            'release_year': int_or_none(info.get('year')),
            'formats': formats,
            'subtitles': subtitles,
        }
