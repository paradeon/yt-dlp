import re

from .common import InfoExtractor
from ..utils import int_or_none


class Hanime1IE(InfoExtractor):
    IE_NAME = 'hanime1'
    _VALID_URL = r'https?://(?:www\.)?hanime1\.me/watch\?(?:[^#]*&)?v=(?P<id>\d+)'
    _TESTS = [{
        'url': 'https://hanime1.me/watch?v=94799',
        'info_dict': {
            'id': '94799',
            'ext': 'mp4',
            'title': str,
            'thumbnail': r're:^https?://.*\.jpg',
            'duration': 2864,
        },
        'params': {'skip_download': True},
    }]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        webpage = self._download_webpage(url, video_id)

        formats = []
        # <source src="..." type="video/mp4" size="720">
        for m in re.finditer(r'<source\b[^>]+>', webpage):
            tag = m.group(0)
            src = self._search_regex(r'\bsrc=["\']([^"\']+)["\']', tag, 'src', default=None)
            size = self._search_regex(r'\bsize=["\']?(\d+)["\']?', tag, 'size', default=None)
            if not src:
                continue
            fmt = {
                'url': src,
                'ext': 'mp4',
            }
            if size:
                fmt['height'] = int(size)
                fmt['format_id'] = f'{size}p'
            formats.append(fmt)

        title = self._og_search_title(webpage, default=None) or self._html_search_regex(
            r'<h3[^>]+id=["\']shareBtn-title["\'][^>]*>([^<]+)<', webpage, 'title')
        title = re.sub(r'\s*[-–]\s*Hanime1\.me\s*$', '', title).strip()

        thumbnail = self._og_search_thumbnail(webpage)
        duration = int_or_none(self._html_search_meta('og:video:duration', webpage, default=None))

        # 觀看次數：30.8萬次　1996-01-19
        info_m = re.search(r'觀看次數：([\d.]+)([萬千]?)次[^<]*?(\d{4}-\d{2}-\d{2})', webpage)
        upload_date = view_count = None
        if info_m:
            num, unit, date_str = info_m.group(1), info_m.group(2), info_m.group(3)
            multiplier = {'萬': 10000, '千': 1000}.get(unit, 1)
            view_count = int(float(num) * multiplier)
            upload_date = date_str.replace('-', '')

        return {
            'id': video_id,
            'title': title,
            'thumbnail': thumbnail,
            'duration': duration,
            'upload_date': upload_date,
            'view_count': view_count,
            'formats': formats,
        }
