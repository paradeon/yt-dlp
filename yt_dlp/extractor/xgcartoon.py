import re

from .common import InfoExtractor
from ..utils import (
    int_or_none,
    traverse_obj,
    unified_strdate,
)


class XgCartoonIE(InfoExtractor):
    IE_NAME = 'xgcartoon'
    _VALID_URL = r'''(?x)
        https?://(?:www\.)?
        (?:
            (?:(?:xgcartoon|twxgct|cnxgct)\.com/video/[^/]+/(?P<id>[A-Za-z0-9]+)\.html)
            |(?:xgcartoon\.com/user/page_direct\?(?:[^#]*&|)chapter_id=(?P<chapter_id>[A-Za-z0-9]+))
        )
    '''
    _TESTS = [{
        'url': 'https://www.twxgct.com/video/siyueshinidehuangyanriyu-shiheigongping/AfLas2SgWG.html',
        'info_dict': {
            'id': 'AfLas2SgWG',
            'ext': 'mp4',
            'title': '第04话 启程',
            'thumbnail': r're:^https?://.*\.jpg',
            'upload_date': '20230321',
        },
    }, {
        # episode with VTT captions listed in video_info.json
        'url': 'https://www.twxgct.com/video/gongqijunzuopindianyinghejiriyu-gongqijun/oRiA2SnnhS.html',
        'info_dict': {
            'id': 'oRiA2SnnhS',
            'ext': 'mp4',
            'title': str,
            'thumbnail': r're:^https?://.*',
            'subtitles': {
                'zh-Hant': [{'ext': 'vtt'}],
                'zh-Hans': [{'ext': 'vtt'}],
            },
        },
        'params': {'skip_download': True},
    }, {
        'url': 'https://www.xgcartoon.com/user/page_direct?cartoon_id=mingzhentankenanjuchangbanhejiriyu-qingshangangchang&chapter_id=486aGGTZLR',
        'info_dict': {
            'id': '486aGGTZLR',
            'ext': 'mp4',
            'title': str,
            'thumbnail': r're:^https?://.*',
        },
        'params': {'skip_download': True},
    }, {
        'url': 'https://www.xgcartoon.com/video/siyueshinidehuangyanriyu-shiheigongping/AfLas2SgWG.html',
        'only_matching': True,
    }, {
        'url': 'https://www.cnxgct.com/video/mingzhentankenanjuchangbanhejiriyu-qingshangangchang/486aGGTZLR.html',
        'only_matching': True,
    }]

    # All three domains (xgcartoon, twxgct, cnxgct) serve the same content
    _PLAYER_HOST = 'pframe.xgcartoon.com'
    _CDN_HOST = 'xgct-video.bzcdn.net'

    # Maps the site's srclang codes (video_info.json captions[].srclang) to BCP 47
    _CAPTION_LANG_MAP = {
        'TW': 'zh-Hant',
        'CN': 'zh-Hans',
        'EN': 'en',
        'JP': 'ja',
        'JA': 'ja',
        'KR': 'ko',
        'KO': 'ko',
    }

    def _real_extract(self, url):
        mobj = self._match_valid_url(url)
        video_id = mobj.group('id') or mobj.group('chapter_id')

        if mobj.group('chapter_id'):
            # xgcartoon.com origin is unreliable (times out); reconstruct the
            # equivalent twxgct.com URL directly from the query parameters so
            # we never touch the origin server at all.
            cartoon_id = self._search_regex(
                r'[?&]cartoon_id=([^&#]+)', url, 'cartoon ID')
            fetch_url = f'https://www.twxgct.com/video/{cartoon_id}/{video_id}.html'
        else:
            fetch_url = url

        webpage = self._download_webpage(fetch_url, video_id)

        # The site now serves an AMP page with no player URL embedded in the HTML;
        # the player (containing the CDN UUID: player.htm?vid={uuid}) is fetched
        # client-side via this JSON endpoint (see /xgct/js/chapter.min.js)
        player_info = self._download_json(
            f'https://www.twxgct.com/user/amp/content_pframe_url?chapter_id={video_id}&level=middle&expires=3600',
            video_id, 'Downloading player URL')
        player_url = traverse_obj(player_info, ('data', {str}))
        vid_uuid = self._search_regex(r'[?&]vid=([0-9a-f-]{36})', player_url or '', 'video UUID')

        # Fetch metadata JSON served directly from the CDN (non-fatal: some videos
        # may have an accessible playlist but a missing or not-yet-uploaded info file)
        info = self._download_json(
            f'https://{self._CDN_HOST}/{vid_uuid}/video_info.json',
            video_id, 'Downloading video info', fatal=False) or {}

        m3u8_url = f'https://{self._CDN_HOST}/{vid_uuid}/playlist.m3u8'
        formats, subtitles = self._extract_m3u8_formats_and_subtitles(
            m3u8_url, video_id, 'mp4', m3u8_id='hls')

        # The site's own asset database has been observed to map a chapter_id to a
        # vid_uuid whose video_info.json title/length metadata is correct for that
        # chapter, but whose actual HLS stream for one particular resolution is a
        # completely different (and much longer) video while other resolutions of
        # the same vid_uuid are unaffected. Cross-check each format's real stream
        # duration against the declared metadata length and drop any format that's
        # a gross mismatch, so a corrupted high-quality rendition doesn't get
        # silently auto-selected as "best" over the unaffected lower-quality ones.
        declared_duration = int_or_none(info.get('length'))
        if formats and declared_duration:
            verified_formats = []
            for f in formats:
                actual_duration = self._extract_m3u8_vod_duration(
                    f['url'], video_id,
                    note=f'Verifying {f.get("format_id")} stream duration',
                    errnote=f'Could not verify {f.get("format_id")} stream duration')
                if actual_duration and actual_duration > declared_duration * 1.5:
                    self.report_warning(
                        f'{f.get("format_id")} HLS duration ({actual_duration}s) is significantly '
                        f'longer than this chapter\'s declared duration ({declared_duration}s); the '
                        'site appears to have mapped this quality to the wrong video -- dropping it')
                    continue
                verified_formats.append(f)
            if verified_formats:
                formats = verified_formats
            else:
                self.report_warning(
                    'All extracted formats failed stream-duration verification; '
                    'the returned formats may not match the expected content')

        for cap in (info.get('captions') or []):
            code = cap.get('srclang')
            if not code:
                continue
            lang = self._CAPTION_LANG_MAP.get(code, code.lower())
            subtitles.setdefault(lang, []).append({
                'url': f'https://{self._CDN_HOST}/{vid_uuid}/captions/{code}.vtt',
                'ext': 'vtt',
                'name': cap.get('label'),
            })

        # Use the canonical video page URL as Referer (always xgcartoon.com/video/...)
        # regardless of which domain or URL format was originally requested
        canonical_url = self._html_search_regex(
            r'<link[^>]+rel=["\']canonical["\'][^>]+href=["\']([^"\']+)["\']',
            webpage, 'canonical URL', default=url)
        thumbnail = f'https://{self._CDN_HOST}/{vid_uuid}/{info.get("thumbnailFileName", "thumbnail.jpg")}'

        return {
            'id': video_id,
            'title': info.get('title') or self._og_search_title(webpage),
            'thumbnail': thumbnail,
            'duration': int_or_none(info.get('length')),
            'upload_date': unified_strdate(traverse_obj(info, 'dateUploaded')),
            'view_count': int_or_none(info.get('views')),
            'formats': formats,
            'subtitles': subtitles,
            'http_headers': {'Referer': canonical_url},
        }


class XgCartoonSeriesIE(InfoExtractor):
    IE_NAME = 'xgcartoon:series'
    _VALID_URL = r'https?://(?:www\.)?(?:xgcartoon|twxgct|cnxgct)\.com/detail/(?P<id>[^/?#]+)'
    _TESTS = [{
        'url': 'https://www.xgcartoon.com/detail/guaiwumochayueyu-puzezhishu',
        'info_dict': {
            'id': 'guaiwumochayueyu-puzezhishu',
            'title': '怪物（魔剎）【粵語】',
        },
        'playlist_count': 74,
    }, {
        # multi-season series: 4 seasons, 140 episodes total
        'url': 'https://www.xgcartoon.com/detail/chengshilierenxiatanhanyuliang1-4jiriyu-beitiaosi',
        'info_dict': {
            'id': 'chengshilierenxiatanhanyuliang1-4jiriyu-beitiaosi',
            'title': str,
        },
        'playlist_count': 140,
    }]

    def _real_extract(self, url):
        cartoon_id = self._match_id(url)
        webpage = self._download_webpage(url, cartoon_id)

        title = self._html_search_regex(r'<h1[^>]*>([^<]+)</h1>', webpage, 'title', default=cartoon_id).strip()

        entries = []
        seen = set()
        current_season = None
        season_number = 0

        # Match volume-title headers (season labels) and episode links in document order.
        # Capture cartoon_id from each link because it may differ from the detail-page slug
        # (e.g. the slug contains a disambiguation suffix not recognised by twxgct.com).
        token_re = re.compile(
            r'class="[^"]*\bvolume-title\b[^"]*"[^>]*>([^<]+)<'
            r'|(?:cartoon_id=([^"&\s]+)(?:&amp;|&))?chapter_id=([A-Za-z0-9]+)" title="([^"]+)"')
        for m in token_re.finditer(webpage):
            if m.group(1) is not None:
                current_season = m.group(1).strip()
                season_number += 1
            else:
                link_cartoon_id, chapter_id, ep_title = m.group(2), m.group(3), m.group(4).strip()
                ep_cartoon_id = link_cartoon_id or cartoon_id
                if chapter_id in seen:
                    continue
                seen.add(chapter_id)
                ep_url = f'https://www.twxgct.com/video/{ep_cartoon_id}/{chapter_id}.html'
                extra = {}
                if current_season is not None:
                    extra['season'] = current_season
                    extra['season_number'] = season_number
                entry = self.url_result(
                    ep_url, XgCartoonIE, chapter_id, ep_title,
                    url_transparent=True, **extra)
                entries.append(entry)

        return self.playlist_result(entries, cartoon_id, title)
