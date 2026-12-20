# channel_utils.py

import os
import re
import json
import urllib.parse
import time
import threading
import addonHandler
from .Download_core import log, getAddonConfigBaseDir

addonHandler.initTranslation()

_addonConfigBaseDir = getAddonConfigBaseDir()

CHANNEL_DATA_DIR = os.path.join(
	_addonConfigBaseDir,
	'ChaiChaimee', 'AbsoluteYoutube', 'Channel'
)
PINNED_ORDER_FILE = os.path.join(
	_addonConfigBaseDir,
	'ChaiChaimee', 'AbsoluteYoutube', 'pinned_order.json'
)
VIDEO_CACHE_FILE = os.path.join(
	_addonConfigBaseDir,
	'ChaiChaimee', 'AbsoluteYoutube', 'video_cache.json'
)

_cache_lock = threading.RLock()
_cache_load_lock = threading.Lock()
_cache_write_lock = threading.Lock()
_cache_dirty = False
_cache_debounce_timer = None
_internal_cache = None
CACHE_SAVE_DELAY_SECONDS = 5.0
LISTING_CACHE_TTL_SECONDS = 1800
LISTING_CACHE_MAX_ENTRIES = 12
_listing_cache = {}
_listing_cache_lock = threading.Lock()
MAX_CACHE_SIZE_BYTES = 3 * 1024 * 1024
CACHE_TARGET_SIZE_BYTES = 2 * 1024 * 1024

def _atomic_write_json(filepath, data):
	# Writing straight to the target file means a crash or forced process
	# kill mid-write leaves a truncated/corrupt json file that fails to load
	# next time. Write to a temp file first and os.replace() into place --
	# that rename is atomic on both Windows and POSIX, so the target file is
	# always either the complete old version or the complete new one.
	os.makedirs(os.path.dirname(filepath), exist_ok=True)
	tmp_path = filepath + f'.{os.getpid()}.tmp'
	with open(tmp_path, 'w', encoding='utf-8') as f:
		json.dump(data, f, ensure_ascii=False, indent=2)
	os.replace(tmp_path, filepath)

def _atomic_write_text(filepath, text):
	os.makedirs(os.path.dirname(filepath), exist_ok=True)
	tmp_path = filepath + f'.{os.getpid()}.tmp'
	with open(tmp_path, 'w', encoding='utf-8') as f:
		f.write(text)
	os.replace(tmp_path, filepath)

def ensure_channel_dir():
	if not os.path.exists(CHANNEL_DATA_DIR):
		os.makedirs(CHANNEL_DATA_DIR, exist_ok=True)
		log(f"Created channel data directory: {CHANNEL_DATA_DIR}")

def sanitize_filename(name):
	invalid_chars = r'[\\/*?:"<>|]'
	name = re.sub(invalid_chars, '_', name)
	name = ''.join(c if ord(c) >= 32 else '_' for c in name)
	name = name.strip(' .')
	if not name:
		name = 'unnamed'
	return name

CONTENT_TYPES = ("videos", "shorts", "streams", "podcasts", "playlists")

def get_channel_filepath(channel_identifier, content_type="videos"):
	base_filename = sanitize_filename(channel_identifier)
	if content_type and content_type != "videos":
		base_filename += f"__{content_type}"
	return os.path.join(CHANNEL_DATA_DIR, base_filename + '.json')

def load_channel_videos(filepath):
	if os.path.exists(filepath):
		try:
			with open(filepath, 'r', encoding='utf-8') as f:
				return json.load(f)
		except Exception as e:
			log(f"Error loading {filepath}: {e}")
	return []

def save_channel_videos(filepath, videos, channel_url=None, content_type="videos", playlist_data=None):
	data = {
		'channel_url': channel_url,
		'videos': videos,
		'content_type': content_type
	}
	if playlist_data:
		data['playlist_data'] = playlist_data
	try:
		_atomic_write_json(filepath, data)
		log(f"Saved {len(videos)} videos to {filepath}")
	except Exception as e:
		log(f"Error saving {filepath}: {e}")

def get_all_channel_files():
	# Each channel can now have a separate file per content type
	# (name.json for videos, name__shorts.json, name__playlists.json, etc.)
	# so they stop clobbering each other. The channel picker should still
	# show one entry per channel though, so group by base name here and
	# prefer the "videos" file as the representative path for that entry.
	ensure_channel_dir()
	suffix_pattern = re.compile(r'^(.*)__(' + '|'.join(t for t in CONTENT_TYPES if t != "videos") + r')$')
	grouped = {}
	for f in os.listdir(CHANNEL_DATA_DIR):
		if not f.endswith('.json'):
			continue
		name = f[:-5]
		match = suffix_pattern.match(name)
		base_name = match.group(1) if match else name
		is_videos_file = match is None
		path = os.path.join(CHANNEL_DATA_DIR, f)
		if base_name not in grouped or is_videos_file:
			grouped[base_name] = path
	return list(grouped.items())

def _get_internal_cache():
	global _internal_cache
	if _internal_cache is None:
		# Two threads asking at the same moment must not both parse the file.
		with _cache_load_lock:
			if _internal_cache is None:
				_internal_cache = load_video_cache()
	return _internal_cache

def warm_video_cache():
	# Loads the cache file ahead of the first dialog so opening one never
	# waits on the file; safe to call from any thread, repeated calls do nothing.
	_get_internal_cache()

def load_video_cache():
	if os.path.exists(VIDEO_CACHE_FILE):
		try:
			with open(VIDEO_CACHE_FILE, 'r', encoding='utf-8') as f:
				cache_data = json.load(f)
				if not isinstance(cache_data, dict):
					log("Cache file corrupted, resetting.")
					return {}
				return cache_data
		except Exception as e:
			log(f"Error loading video cache: {e}")
	return {}

def _trim_cache_snapshot(snapshot):
	# Keeps the most recently used entries within the target size. Sizes are
	# measured once per entry (linear), and only when the whole snapshot is
	# over the limit. Returns the kept snapshot and the evicted urls.
	sorted_items = sorted(
		snapshot.items(),
		key=lambda item: item[1].get('last_accessed', 0),
		reverse=True
	)
	kept = {}
	evicted = []
	running_size = 2
	for url, info in sorted_items:
		try:
			entry_size = len(json.dumps({url: info}, ensure_ascii=False, separators=(',', ':')).encode('utf-8'))
		except Exception:
			entry_size = 0
		if running_size + entry_size > CACHE_TARGET_SIZE_BYTES:
			evicted.append(url)
			continue
		kept[url] = info
		running_size += entry_size
	return kept, evicted

def _serialize_cache_snapshot(snapshot):
	payload = json.dumps(snapshot, ensure_ascii=False, separators=(',', ':'))
	if len(payload.encode('utf-8')) <= MAX_CACHE_SIZE_BYTES:
		return payload
	kept, evicted = _trim_cache_snapshot(snapshot)
	with _cache_lock:
		for url in evicted:
			_internal_cache.pop(url, None)
	log(f"Trimmed cache to {len(kept)} items.")
	return json.dumps(kept, ensure_ascii=False, separators=(',', ':'))

def _do_save_video_cache():
	global _cache_dirty
	# The lock is held only long enough to copy the entries. Serialising and
	# writing happen outside it, so a save never makes a dialog wait for it.
	with _cache_lock:
		if not _cache_dirty or _internal_cache is None:
			return
		_cache_dirty = False
		snapshot = {url: dict(info) for url, info in _internal_cache.items()}
	try:
		with _cache_write_lock:
			_atomic_write_text(VIDEO_CACHE_FILE, _serialize_cache_snapshot(snapshot))
	except Exception as e:
		log(f"Error saving video cache: {e}")
		with _cache_lock:
			_cache_dirty = True

def _run_scheduled_save():
	global _cache_debounce_timer
	with _cache_lock:
		_cache_debounce_timer = None
	_do_save_video_cache()

def schedule_video_cache_save(delay=CACHE_SAVE_DELAY_SECONDS):
	global _cache_debounce_timer
	# One pending save already covers every change made before it runs, so a
	# burst of updates (a whole playlist merged) creates one timer, not one
	# per video.
	with _cache_lock:
		if _cache_debounce_timer is not None:
			return
		_cache_debounce_timer = threading.Timer(delay, _run_scheduled_save)
		_cache_debounce_timer.daemon = True
		_cache_debounce_timer.start()

def update_video_cache(video_url, video_info):
	global _cache_dirty
	cache = _get_internal_cache()
	with _cache_lock:
		current_info = cache.get(video_url)
		if current_info is None:
			current_info = {}
			cache[video_url] = current_info
		current_info.update(video_info)
		current_info['last_accessed'] = time.time()
		_cache_dirty = True
	schedule_video_cache_save()

def get_video_from_cache(video_url):
	cache = _get_internal_cache()
	entry = cache.get(video_url)
	if entry:
		entry['last_accessed'] = time.time()
		return entry
	return None

def get_cached_listing(listing_key):
	# Returns a private copy of a recent listing, so reopening the same
	# playlist shows it at once instead of fetching it again.
	with _listing_cache_lock:
		entry = _listing_cache.get(listing_key)
		if entry is None:
			return None
		stored_at, items = entry
		if time.monotonic() - stored_at > LISTING_CACHE_TTL_SECONDS:
			del _listing_cache[listing_key]
			return None
		return [dict(item) for item in items]

def store_listing(listing_key, items):
	if not items:
		return
	snapshot = [dict(item) for item in items]
	with _listing_cache_lock:
		_listing_cache[listing_key] = (time.monotonic(), snapshot)
		while len(_listing_cache) > LISTING_CACHE_MAX_ENTRIES:
			oldest_key = min(_listing_cache, key=lambda key: _listing_cache[key][0])
			del _listing_cache[oldest_key]

def flush_video_cache():
	global _cache_debounce_timer
	with _cache_lock:
		if _cache_debounce_timer:
			_cache_debounce_timer.cancel()
			_cache_debounce_timer = None
	_do_save_video_cache()

def merge_videos(old_videos, new_videos):
	cache = _get_internal_cache()
	old_by_url = {v['url']: v for v in old_videos}
	seen_urls = set()
	merged = []

	for new_v in new_videos:
		url = new_v['url']
		cached_info = get_video_from_cache(url)
		if cached_info:
			video = {
				'url': url,
				'title': cached_info.get('title', new_v.get('title', 'Untitled')),
				'duration': cached_info.get('duration', new_v.get('duration', '')),
				'title_finalized': True
			}
			if 'is_playlist' in new_v:
				video['is_playlist'] = new_v['is_playlist']
		else:
			video = new_v.copy()
			update_video_cache(url, {
				'title': video.get('title', ''),
				'duration': video.get('duration', ''),
				'title_finalized': video.get('title_finalized', False)
			})

		if url in old_by_url:
			old_v = old_by_url[url]
			if url not in seen_urls:
				merged.append(old_v)
				seen_urls.add(url)
		else:
			if url not in seen_urls:
				merged.append(video)
				seen_urls.add(url)

	for old_v in old_videos:
		if old_v['url'] not in seen_urls:
			merged.append(old_v)
			seen_urls.add(old_v['url'])

	return merged

def create_short_youtube_url(full_url):
	try:
		parsed = urllib.parse.urlparse(full_url)
		params = urllib.parse.parse_qs(parsed.query)
		video_id = params.get('v', [None])[0]
		if not video_id:
			if "youtu.be" in full_url:
				path = parsed.path.lstrip('/')
				if path and '/' not in path:
					video_id = path
		if not video_id:
			return None
		short_url = f"https://youtu.be/{video_id}"
		parts = []
		if 'list' in params:
			parts.append(f"list={params['list'][0]}")
		if parts:
			short_url += "?" + "&".join(parts)
		return short_url
	except Exception:
		return None

def load_pinned_order():
	if os.path.exists(PINNED_ORDER_FILE):
		try:
			with open(PINNED_ORDER_FILE, 'r', encoding='utf-8') as f:
				return json.load(f)
		except Exception as e:
			log(f"Error loading pinned order: {e}")
	return []

def save_pinned_order(order_list):
	try:
		_atomic_write_json(PINNED_ORDER_FILE, order_list)
		log(f"Saved pinned order: {order_list}")
	except Exception as e:
		log(f"Error saving pinned order: {e}")

def update_pinned_after_rename(old_id, new_id):
	order = load_pinned_order()
	if old_id in order:
		order[order.index(old_id)] = new_id
		save_pinned_order(order)

def update_pinned_after_delete(channel_id):
	order = load_pinned_order()
	if channel_id in order:
		order.remove(channel_id)
		save_pinned_order(order)

def get_base_channel_url(url):
	if not url:
		return None
	base = url.split('?')[0]
	base = re.sub(r'/(videos|shorts|streams|podcasts|playlists)$', '', base)
	return base



