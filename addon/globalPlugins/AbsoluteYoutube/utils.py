# utils.py

import re
import glob
import os
import urllib.parse
import api
import controlTypes
import logging

log = logging.getLogger("AbsoluteYoutube")

def _find_next_trim_number(save_path):
	try:
		existing_files = glob.glob(os.path.join(save_path, "Trimmed Clip *.mp3"))
		existing_files.extend(glob.glob(os.path.join(save_path, "Trimmed Clip *.mp4")))
		existing_files.extend(glob.glob(os.path.join(save_path, "Trimmed Clip *.wav")))
		numbers = []
		for file_path in existing_files:
			match = re.search(r"Trimmed Clip (\d+).(mp3|mp4|wav)$", os.path.basename(file_path))
			if match:
				numbers.append(int(match.group(1)))
		return max(numbers) + 1 if numbers else 1
	except Exception:
		return 1

def _format_timedelta(seconds):
	hours = seconds // 3600
	minutes = (seconds % 3600) // 60
	seconds = seconds % 60
	return f"{int(hours):02d}:{int(minutes):02d}:{int(seconds):02d}"

def getLinkURL():
	obj = api.getNavigatorObject()
	if obj and obj.role == controlTypes.Role.LINK:
		url = getattr(obj, 'value', None)
		if url:
			url = urllib.parse.unquote(url)
			return url[:-1] if url.endswith("/") else url
	return ""

def getLinkName():
	obj = api.getNavigatorObject()
	if obj and obj.role == controlTypes.Role.LINK:
		return obj.name
	return ""

def formatClockTime(totalSeconds, separator=":"):
	hours, remainder = divmod(max(0, int(totalSeconds)), 3600)
	minutes, seconds = divmod(remainder, 60)
	return separator.join("{:02d}".format(part) for part in (hours, minutes, seconds))

def is_youtube_url(url):
	if not url:
		return False
	lower_url = url.lower()
	return any(domain in lower_url for domain in ["youtube.com", "youtu.be"])

def is_youtube_video_url(url):
	if not url:
		return False
	if is_youtube_homepage(url):
		return False
	lower_url = url.lower()
	return any(x in lower_url for x in ["youtube.com/watch", "youtu.be/", "youtube.com/shorts/"])

def is_youtube_homepage(url):
	if not url:
		return False
	lower_url = url.lower().rstrip('/')
	return lower_url in ["https://www.youtube.com", "https://youtube.com", "http://www.youtube.com", "http://youtube.com", "https://www.youtube.com/", "https://youtube.com/"]

def is_channel_or_playlist_url(url):
	if not url:
		return False
	lower_url = url.lower()
	channel_pattern = r'(youtube\.com/(@|channel/|c/|user/))'
	playlist_pattern = r'(youtube\.com/playlist\?.*list=)'
	return bool(re.search(channel_pattern, lower_url) or re.search(playlist_pattern, lower_url))

def _isDownloadableLinkUrl(url):
	if not url:
		return False
	lowered = url.lower()
	if is_youtube_video_url(url) or "/playlist?" in lowered:
		return True
	return bool(get_youtube_list_id(url))

def _find_link_in_parents(obj, max_depth=10):
	current = obj
	fallback = (None, None)
	for _ in range(max_depth):
		if not current:
			break
		if current.role == controlTypes.Role.LINK:
			url = getattr(current, 'value', None)
			if url and is_youtube_url(url):
				if _isDownloadableLinkUrl(url):
					return url, getattr(current, 'name', None)
				if not fallback[0]:
					fallback = (url, getattr(current, 'name', None))
		current = current.parent
	return fallback

CHILD_SCAN_NODE_BUDGET = 80

def _find_link_in_children(obj, max_depth=5):
	scan = {"left": CHILD_SCAN_NODE_BUDGET, "fallback": (None, None)}
	best = _scanChildLinks(obj, max_depth, scan)
	return best if best[0] else scan["fallback"]

def _scanChildLinks(obj, depth, scan):
	if not obj or depth == 0:
		return None, None
	for child in obj.children:
		if scan["left"] <= 0:
			return None, None
		scan["left"] -= 1
		if child.role == controlTypes.Role.LINK:
			url = getattr(child, 'value', None)
			if url and is_youtube_url(url):
				if _isDownloadableLinkUrl(url):
					return url, getattr(child, 'name', None)
				if not scan["fallback"][0]:
					scan["fallback"] = (url, getattr(child, 'name', None))
		subUrl, subTitle = _scanChildLinks(child, depth - 1, scan)
		if subUrl:
			return subUrl, subTitle
	return None, None

def get_url_from_object(obj):
	if not obj:
		return None, None

	if obj.role == controlTypes.Role.LINK:
		url = getattr(obj, 'value', None)
		if url and is_youtube_url(url):
			return url, getattr(obj, 'name', None)

	url = getattr(obj, 'value', None)
	if url and is_youtube_url(url):
		return url, getattr(obj, 'name', None)

	try:
		ia2_attrs = getattr(obj, 'IAccessible2Attributes', {})
		if isinstance(ia2_attrs, dict):
			for key in ['href', 'url', 'data-url', 'data-video-url']:
				if key in ia2_attrs and is_youtube_url(ia2_attrs[key]):
					url = ia2_attrs[key]
					return url, getattr(obj, 'name', None)
	except Exception:
		pass

	child_url, child_title = _find_link_in_children(obj)
	if child_url:
		return child_url, child_title

	parent_url, parent_title = _find_link_in_parents(obj)
	if parent_url:
		return parent_url, parent_title

	return None, None

def get_focused_youtube_link():
	nav_obj = api.getNavigatorObject()
	url, title = get_url_from_object(nav_obj)
	if url:
		return url, title

	focused = api.getFocusObject()
	url, title = get_url_from_object(focused)
	if url:
		return url, title

	legacy_url = getLinkURL()
	if legacy_url and is_youtube_url(legacy_url):
		return legacy_url, getLinkName()

	return None, None

def remove_playlist_params(url):
	if not url or not is_youtube_url(url):
		return url
	try:
		parsed = urllib.parse.urlparse(url)
		query_params = urllib.parse.parse_qs(parsed.query)
		if 'list' in query_params:
			del query_params['list']
		if 'index' in query_params:
			del query_params['index']
		new_query = urllib.parse.urlencode(query_params, doseq=True)
		clean_url = urllib.parse.urlunparse((
			parsed.scheme, parsed.netloc, parsed.path,
			parsed.params, new_query, parsed.fragment
		))
		return clean_url
	except Exception:
		return url

_DURATION_TOKEN_PATTERN = re.compile(r'(?<!\d)\d{1,2}:\d{2}(?::\d{2})?(?!\d)')

def has_duration_text(text):
	"""Detects a video-length timestamp (e.g. '10:32' or '1:23:45') in a
	thumbnail/link's accessible name. YouTube shows this for an actual single
	video (even one that also queues a Mix afterwards), but never for a
	Mix/Radio collection tile itself, since a collection has no single length."""
	if not text:
		return False
	return bool(_DURATION_TOKEN_PATTERN.search(text))

def get_youtube_list_id(url):
	if not url:
		return None
	try:
		parsed = urllib.parse.urlparse(url)
		query_params = urllib.parse.parse_qs(parsed.query)
		values = query_params.get('list')
		if values:
			return values[0]
	except Exception:
		pass
	return None

def is_real_playlist_url(url):
	list_id = get_youtube_list_id(url)
	if not list_id:
		return False
	upper_id = list_id.upper()
	# These list-id prefixes are YouTube's own auto-attached context markers,
	# not playlists the user deliberately chose to download in full:
	#  - RD: Mix/Radio, auto-generated from a single video
	#  - UU: a channel's full uploads feed, silently attached to video links
	#    when browsing that channel's Videos tab -- this is what was causing
	#    a "single video" download to actually pull in many videos from the
	#    same channel
	#  - LL / WL: the personal "Liked videos" / "Watch Later" lists
	if upper_id.startswith("RD") or upper_id.startswith(("UU", "LL", "WL")):
		return False
	return True

def extract_video_id_from_url(url):
	if not url:
		return None
	patterns = [
		r'(?:youtube\.com\/watch\?v=)([\w-]+)',
		r'(?:youtu\.be\/)([\w-]+)',
		r'(?:youtube\.com\/shorts\/)([\w-]+)'
	]
	for pattern in patterns:
		match = re.search(pattern, url)
		if match:
			return match.group(1)
	return None