import re

from .common import InfoExtractor
from ..utils import (
    parse_duration,
    traverse_obj,
    unified_strdate,
)


class NJavIE(InfoExtractor):
    IE_NAME = 'njav'
    _VALID_URL = r'https?://(?:www\.)?njav\.com/\w+/xvideos/(?P<id>[^/?#]+)'
    _TESTS = [{
        'url': 'https://www.njav.com/en/xvideos/bouken-shite-mo-ii-koro-ep-1',
        'info_dict': {
            'id': 'bouken-shite-mo-ii-koro-ep-1',
            'ext': 'mp4',
            'title': 'AVDB-H00523 Bouken Shite mo Ii Koro Ep 1',
            'thumbnail': r're:^https?://.*',
            'duration': 12910,
            'upload_date': '20251219',
        },
        'params': {'skip_download': True},
    }]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        webpage = self._download_webpage(url, video_id)

        json_ld = self._search_json(
            r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>',
            webpage, 'JSON-LD', video_id, fatal=False) or {}

        title = self._og_search_title(webpage, default=None) or json_ld.get('name') or video_id
        title = re.sub(r'^nJAV\.com\s*[-:]\s*(?:Watch\s+)?', '', title)
        title = re.sub(r'\s+JAV Free Online.*$', '', title).strip()

        thumbnail = traverse_obj(json_ld, ('thumbnailUrl', 0)) or self._og_search_thumbnail(webpage)

        vv_url = f'https://www.njav.com/vv/{video_id}'
        vv_page = self._download_webpage(vv_url, video_id, 'Downloading player page')

        jm_path = self._search_regex(
            r'videoFrame\.src\s*=\s*["\'](/jm/[^"\']+)["\']',
            vv_page, 'player token')

        jm_url = f'https://www.njav.com{jm_path}'
        upload18_page, upload18_urlh = self._download_webpage_handle(
            jm_url, video_id, 'Downloading video player',
            headers={'Referer': vv_url})
        upload18_url = upload18_urlh.url
        upload18_origin = re.match(r'https?://[^/]+', upload18_url).group()

        m3u8_path = self._search_regex(
            r'''m3u8\s*:\s*['"](/play/token_hash\?[^'"]+)['"]''',
            upload18_page, 'm3u8 path')
        m3u8_url = upload18_origin + m3u8_path

        # upload18.org blocks requests with Sec-Fetch-Mode: navigate (yt-dlp's default).
        # The m3u8 endpoint is fetched by JS in the player, so no-cors is the correct mode.
        player_headers = {
            'Referer': upload18_url,
            'Sec-Fetch-Mode': 'no-cors',
        }

        formats, subtitles = self._extract_m3u8_formats_and_subtitles(
            m3u8_url, video_id, 'mp4', m3u8_id='hls',
            headers=player_headers)

        return {
            'id': video_id,
            'title': title,
            'thumbnail': thumbnail,
            'duration': parse_duration(json_ld.get('duration')),
            'upload_date': unified_strdate(json_ld.get('uploadDate')),
            'formats': formats,
            'subtitles': subtitles,
            'http_headers': player_headers,
        }
