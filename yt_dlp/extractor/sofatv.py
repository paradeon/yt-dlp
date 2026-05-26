import json
import re

from .common import InfoExtractor
from ..utils import int_or_none


_DOMAINS = r'(?:52sofa\.(?:vip|com|tv|tw|top|xyz)|52sofa0\.xyz|sofatv\.vip|shafatv\.(?:vip|com)|sftv777\.com)'


class SofaTVIE(InfoExtractor):
    IE_NAME = 'sofatv'
    _VALID_URL = rf'https?://(?:www\.)?{_DOMAINS}/home/detail/(?P<id>[0-9a-f]+)/(?P<lid>[0-9a-f]+)'
    _TESTS = [{
        'url': 'https://52sofa.vip/home/detail/0fc4a88202c8cef7/2e769ef2e4f72c279bf6050eb732fd95',
        'info_dict': {
            'id': '2e769ef2e4f72c279bf6050eb732fd95',
            'ext': 'mp4',
            'title': '飞鹰计划(粤) 第1集',
            'description': str,
            'thumbnail': r're:^https?://.*\.jpg',
            'release_year': 1991,
        },
        'params': {'skip_download': True},
    }]

    @staticmethod
    def _nuxt_resolve(arr, val, depth=0):
        if depth > 20:
            return val
        if isinstance(val, int):
            if 0 <= val < len(arr):
                return SofaTVIE._nuxt_resolve(arr, arr[val], depth + 1)
            return None
        if isinstance(val, dict):
            return {k: SofaTVIE._nuxt_resolve(arr, v, depth + 1) for k, v in val.items()}
        if isinstance(val, list):
            if val and isinstance(val[0], str) and val[0] in ('ShallowReactive', 'Reactive'):
                return SofaTVIE._nuxt_resolve(arr, val[1], depth + 1) if len(val) > 1 else {}
            if val and isinstance(val[0], str) and val[0] in ('Set', 'Map'):
                return []
            return [SofaTVIE._nuxt_resolve(arr, v, depth + 1) for v in val]
        return val

    @staticmethod
    def _parse_nuxt_detail(webpage, movie_id, lid):
        m = re.search(
            r'<script[^>]+id=["\']__NUXT_DATA__["\'][^>]*>(\[[\s\S]+?\])</script>',
            webpage)
        if not m:
            return None
        arr = json.loads(m.group(1))
        # arr[3] is the API response cache (arr[2] is a ShallowReactive wrapper around it)
        cache = arr[3] if len(arr) > 3 and isinstance(arr[3], dict) else {}
        key = f'/movie/detail-POST-{{"id":"{movie_id}","lid":"{lid}","code":"","nav_code":"home"}}'
        idx = cache.get(key)
        if idx is None:
            return None
        return SofaTVIE._nuxt_resolve(arr, arr[idx])

    def _real_extract(self, url):
        mobj = self._match_valid_url(url)
        movie_id = mobj.group('id')
        lid = mobj.group('lid')

        webpage = self._download_webpage(url, lid)
        detail = self._parse_nuxt_detail(webpage, movie_id, lid)
        if detail is None:
            self.raise_no_formats('Movie detail not found in page data')

        title = detail.get('name') or lid
        description = detail.get('description')
        thumbnail = detail.get('img')
        year = int_or_none(detail.get('issue_year'))

        ep_name = next((
            ep.get('name') for ep in (detail.get('all_links') or [])
            if isinstance(ep, dict) and ep.get('id') == lid
        ), None)
        if ep_name:
            title = f'{title} {ep_name}'

        base_url = url.split('/home/detail/')[0]
        headers = {'Referer': url}

        formats = []
        for link in (detail.get('play_links') or []):
            m3u8_path = link.get('m3u8_url')
            if not m3u8_path:
                continue
            m3u8_url = base_url + m3u8_path if m3u8_path.startswith('/') else m3u8_path
            fmt_id = link.get('code') or link.get('name') or 'src'
            fmt_label = link.get('name') or fmt_id
            is_current = link.get('current_line') in ('y', True, 1)
            fmts, _ = self._extract_m3u8_formats_and_subtitles(
                m3u8_url, lid, 'mp4', m3u8_id=fmt_id, fatal=False, headers=headers)
            for f in fmts:
                f['http_headers'] = headers
                f['format_note'] = fmt_label
                f['quality'] = 1 if is_current else 0
            formats.extend(fmts)

        if not formats:
            self.raise_no_formats('No video formats found')

        return {
            'id': lid,
            'title': title,
            'description': description,
            'thumbnail': thumbnail,
            'release_year': year,
            'formats': formats,
        }


class SofaTVSeriesIE(InfoExtractor):
    IE_NAME = 'sofatv:series'
    _VALID_URL = rf'https?://(?:www\.)?{_DOMAINS}/home/detail/(?P<id>[0-9a-f]+)/?$'
    _TESTS = [{
        'url': 'https://52sofa.vip/home/detail/0fc4a88202c8cef7',
        'info_dict': {
            'id': '0fc4a88202c8cef7',
            'title': '飞鹰计划(粤)',
            'thumbnail': r're:^https?://.*\.jpg',
        },
        'playlist_count': 1,
    }]

    def _real_extract(self, url):
        movie_id = self._match_id(url)
        webpage = self._download_webpage(url, movie_id)

        detail = SofaTVIE._parse_nuxt_detail(webpage, movie_id, '')
        if detail is None:
            # The server may have loaded the page with the first episode's lid.
            # Fall back to searching for any /movie/detail-POST- key for this movie.
            m = re.search(
                r'<script[^>]+id=["\']__NUXT_DATA__["\'][^>]*>(\[[\s\S]+?\])</script>',
                webpage)
            if m:
                arr = json.loads(m.group(1))
                cache = arr[3] if len(arr) > 3 and isinstance(arr[3], dict) else {}
                for key, idx in cache.items():
                    if f'"id":"{movie_id}"' in key and '/movie/detail-POST-' in key:
                        detail = SofaTVIE._nuxt_resolve(arr, arr[idx])
                        break

        if detail is None:
            self.raise_no_formats('Movie detail not found in page data')

        title = detail.get('name') or movie_id
        thumbnail = detail.get('img')
        base_url = url.split('/home/detail/')[0]

        entries = []
        for ep in (detail.get('all_links') or []):
            if not isinstance(ep, dict):
                continue
            ep_lid = ep.get('id')
            ep_name = ep.get('name')
            if not ep_lid:
                continue
            ep_url = f'{base_url}/home/detail/{movie_id}/{ep_lid}'
            entries.append(self.url_result(ep_url, SofaTVIE, ep_lid, ep_name))

        return self.playlist_result(entries, movie_id, title, thumbnail=thumbnail)
