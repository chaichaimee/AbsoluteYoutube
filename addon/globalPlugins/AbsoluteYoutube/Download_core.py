# Download_core.py

import wx
import os
import json
import time
import urllib.parse
import threading
import subprocess
import datetime
import glob
import winsound
import api
import controlTypes
import speech
import ui
import config
import addonHandler
from scriptHandler import script
import gui
import core
import re
import uuid
import tones
import shutil
import tempfile
import psutil
import sys
import urllib.request
import zipfile
import hashlib
from queue import Queue, Empty

from .netUtils import openUrl
from .utils import formatClockTime

addonHandler.initTranslation()

AddOnSummary = _("Absolute YouTube")
AddOnName = "AbsoluteYoutube"

if sys.version_info.major >= 3 and sys.version_info.minor >= 10:
	AddOnPath = os.path.dirname(__file__)
else:
	AddOnPath = os.path.dirname(__file__)

ToolsPath = os.path.join(AddOnPath, "lib")
SoundPath = os.path.join(AddOnPath, "sounds")
def _roamingAppData():
	appData = os.environ.get("APPDATA")
	if appData:
		return appData
	return os.path.join(os.environ.get("USERPROFILE", ""), "AppData", "Roaming")

AppData = _roamingAppData()
DownloadPath = None
sectionName = AddOnName

_download_queue = Queue()

_global_state_lock = threading.Lock()
_global_active_downloads = 0
_global_active_lock = threading.Lock()
_activeProcesses = []
_processLock = threading.Lock()
_shuttingDown = False
_num_workers = 1
_pending_lock = threading.Lock()
_failed_lock = threading.Lock()

def clean_youtube_url(url, is_playlist=False):
	if not url or ("youtube.com" not in url and "youtu.be" not in url):
		return url
	parsed = urllib.parse.urlparse(url)
	query_params = urllib.parse.parse_qs(parsed.query)
	unwanted = ['start_radio', 'pp', 'feature', 'index', 'playnext', 'sp', 'si', 'src_vid', 'rv']
	for param in unwanted:
		if param in query_params:
			del query_params[param]
	if not is_playlist and 'list' in query_params:
		del query_params['list']
	if 'v' not in query_params and "youtu.be" in url:
		video_id = parsed.path.lstrip('/')
		if video_id and '/' not in video_id:
			query_params['v'] = [video_id]
			new_netloc = "www.youtube.com"
			new_path = "/watch"
			parsed = parsed._replace(netloc=new_netloc, path=new_path)
	new_query = urllib.parse.urlencode(query_params, doseq=True)
	clean_url = urllib.parse.urlunparse((
		parsed.scheme, parsed.netloc, parsed.path,
		parsed.params, new_query, parsed.fragment
	))
	return clean_url

def getAddonConfigBaseDir():
	try:
		import globalVars
		if globalVars.appArgs.secure:
			return os.path.join(_roamingAppData(), 'nvda')
		return config.getUserDefaultConfigPath()
	except Exception:
		return os.path.join(_roamingAppData(), 'nvda')

def getSettingsFilePath():
	base = getAddonConfigBaseDir()
	new_dir = os.path.join(base, 'ChaiChaimee', 'AbsoluteYoutube')
	return os.path.join(new_dir, 'AbsoluteYoutube.json')

SettingsFilePath = getSettingsFilePath()
StateFilePath = os.path.join(os.path.dirname(SettingsFilePath), 'AbsoluteYoutubeQueue.json')
FAILED_DOWNLOADS_FILE = os.path.join(os.path.dirname(StateFilePath), 'AbsoluteYoutubeFail.json')
VIDEO_HISTORY_FILE = os.path.join(os.path.dirname(StateFilePath), 'VideoHistory.json')
# SharedBinDir is deliberately one level above this add-on's own config
# folder -- userConfig\ChaiChaimee\bin\, not
# userConfig\ChaiChaimee\AbsoluteYoutube\bin\ -- so it acts as a shared
# library hub any of Chai's "ChaiChaimee"-namespaced add-ons can point to
# for auxiliary binaries (yt-dlp, Deno, aria2c, and optionally a newer
# ffmpeg -- see ConverterEXE below), instead of every add-on downloading
# and keeping its own separate copy of the same tools.
SharedBinDir = os.path.join(os.path.dirname(os.path.dirname(StateFilePath)), 'bin')
# Kept as an alias (rather than renaming every call site) since this name
# was already used throughout this module before the shared-hub folder
# existed; it is exactly SharedBinDir now, not a separate directory.
Aria2cDir = SharedBinDir
Aria2cEXE = os.path.join(Aria2cDir, 'aria2c.exe')
Aria2cReleaseAPI = "https://api.github.com/repos/aria2/aria2/releases/latest"
DenoDir = SharedBinDir
DenoEXE = os.path.join(DenoDir, 'deno.exe')
DenoReleaseAPI = "https://api.github.com/repos/denoland/deno/releases/latest"
YouTubeEXE = os.path.join(SharedBinDir, "yt-dlp.exe")
YtDlpReleaseAPI = "https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest"
# The folder build of yt-dlp (yt-dlp.exe plus an _internal folder beside it)
# starts without unpacking itself into a temp folder on every launch, which
# the single-file build does. Both live in the shared hub, so every add-on
# that reads bin\yt-dlp.exe keeps the same path and shares one copy.
YtDlpFolderZipURL = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp_win.zip"
YtDlpSumsURL = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/SHA2-256SUMS"
YtDlpInternalDir = os.path.join(SharedBinDir, "_internal")
# ffmpeg now follows the same "shared bin\ hub is the real home" model as
# yt-dlp/Deno/aria2c, but seeded from the bundled 58MB copy instead of a
# fresh download -- current upstream ffmpeg builds have grown to roughly
# 200MB, which would be a needless download for every fresh install when
# the smaller, already-bundled build does the job just as well.
BundledConverterEXE = os.path.join(ToolsPath, "ffmpeg.exe")
SharedConverterEXE = os.path.join(SharedBinDir, "ffmpeg.exe")
# ffprobe.exe travels with ffmpeg.exe: yt-dlp looks for it in the same folder
# as the ffmpeg location it is given, so both must end up in bin\ together.
BundledProbeEXE = os.path.join(ToolsPath, "ffprobe.exe")
SharedProbeEXE = os.path.join(SharedBinDir, "ffprobe.exe")

def _fileSha256(filePath):
	digest = hashlib.sha256()
	with open(filePath, "rb") as fileHandle:
		for chunk in iter(lambda: fileHandle.read(1024 * 1024), b""):
			digest.update(chunk)
	return digest.hexdigest()

def _readToolVersion(exePath):
	# First output line is "ffmpeg version 7.1.1-essentials_build-..." for a
	# release or "ffmpeg version N-118000-g..." for a git build.
	try:
		versionOutput = subprocess.run(
			[exePath, "-version"], capture_output=True, timeout=15, check=False,
			creationflags=subprocess.CREATE_NO_WINDOW
		).stdout
		firstLine = versionOutput.decode("utf-8", "replace").splitlines()[0]
	except Exception:
		return None
	match = re.search(r"version\s+(\S+)", firstLine)
	if not match:
		return None
	versionToken = match.group(1)
	release = re.match(r"(\d+(?:\.\d+)*)", versionToken)
	if release:
		return ("release", tuple(int(part) for part in release.group(1).split(".")))
	build = re.match(r"N-(\d+)", versionToken)
	if build:
		return ("build", (int(build.group(1)),))
	return None

def _isBundledToolNewer(bundledPath, sharedPath):
	bundledVersion = _readToolVersion(bundledPath)
	sharedVersion = _readToolVersion(sharedPath)
	if bundledVersion and sharedVersion and bundledVersion[0] == sharedVersion[0]:
		return bundledVersion[1] > sharedVersion[1]
	# A release against a git build, or an unreadable version, cannot be
	# ranked by number: the more recent file time decides.
	return os.path.getmtime(bundledPath) > os.path.getmtime(sharedPath)

def _replaceSharedTool(bundledPath, sharedPath):
	# Staged next to the target so the swap is one atomic replace and a
	# failure (file in use) leaves the old bin\ copy untouched.
	stagedPath = sharedPath + ".new"
	try:
		shutil.copy2(bundledPath, stagedPath)
		os.replace(stagedPath, sharedPath)
	finally:
		if os.path.exists(stagedPath):
			os.remove(stagedPath)
	os.remove(bundledPath)

def _reconcileBundledTool(bundledPath, sharedPath, moveOnly):
	# Never touches the network. Uses api.log directly: this can run at
	# import time, before the module's own log() helper exists.
	#
	# 1. bin\ has no copy yet but lib\ (the bundled copy) does -- move it
	#    into the shared hub.
	# 2. Both exist (fresh install or add-on update re-bundled the file):
	#    identical hash -> delete the lib\ copy; different and the bundled
	#    one is newer -> replace the bin\ copy with it; otherwise keep the
	#    bin\ copy and delete the lib\ one. A failure (for example the
	#    bin\ file is in use) keeps the lib\ copy and retries next load.
	toolName = os.path.basename(sharedPath)
	try:
		if not os.path.exists(bundledPath):
			return
		if not os.path.exists(sharedPath):
			shutil.move(bundledPath, sharedPath)
			api.log.info(f"AbsoluteYoutube: Migrated bundled {toolName} to shared bin: {sharedPath}")
			return
		if moveOnly:
			return
		if _fileSha256(bundledPath) == _fileSha256(sharedPath):
			os.remove(bundledPath)
			api.log.info(f"AbsoluteYoutube: Removed duplicate bundled {toolName} from {bundledPath} (identical copy in shared bin)")
			return
		if not _isBundledToolNewer(bundledPath, sharedPath):
			os.remove(bundledPath)
			api.log.info(f"AbsoluteYoutube: Kept shared bin {toolName} (bundled copy is not newer), removed {bundledPath}")
			return
		_replaceSharedTool(bundledPath, sharedPath)
		api.log.info(f"AbsoluteYoutube: Replaced shared bin {toolName} with the newer bundled copy")
	except Exception as e:
		api.log.error(f"AbsoluteYoutube: Error updating {toolName} in shared bin: {e}")

def _reconcilePendingTools(toolPairs):
	for bundledPath, sharedPath in toolPairs:
		_reconcileBundledTool(bundledPath, sharedPath, False)

def _migrate_bundled_converter_tools_to_shared_bin():
	try:
		os.makedirs(SharedBinDir, exist_ok=True)
	except Exception as e:
		api.log.error(f"AbsoluteYoutube: Cannot create shared bin folder {SharedBinDir}: {e}")
		return
	toolPairs = (
		(BundledConverterEXE, SharedConverterEXE),
		(BundledProbeEXE, SharedProbeEXE),
	)
	# The quick move into an empty bin\ runs now so ConverterEXE exists
	# before the first download; hashing and version checks (slow) run in a
	# background thread so NVDA start-up is never blocked.
	for bundledPath, sharedPath in toolPairs:
		_reconcileBundledTool(bundledPath, sharedPath, True)
	pendingPairs = [pair for pair in toolPairs if os.path.exists(pair[0])]
	if not pendingPairs:
		return
	threading.Thread(target=_reconcilePendingTools, args=(pendingPairs,), name="AbsoluteYoutubeToolCheck", daemon=True).start()

_migrate_bundled_converter_tools_to_shared_bin()
# bin\ is the path used from here on regardless of which branch above ran
# (or whether neither did, e.g. on a system where nothing was ever
# bundled and nothing has been fetched into the shared hub either --
# see the pre-delivery note on that edge case).
ConverterEXE = SharedConverterEXE
ConverterPath = os.path.dirname(ConverterEXE)

def js_runtime_args():
	# Shared by every yt-dlp invocation that talks to YouTube -- the main
	# download command (build_ytdlp_command), and the two metadata-only
	# probes below (get_video_duration, get_estimated_filesize) that were
	# found to be missing this during the same investigation that added it
	# to build_ytdlp_command: without it, a metadata-only call fails the
	# same "no JS runtime" way a full download did, which silently shows
	# up as "Duration: Unknown" rather than an obvious error, since these
	# two callers already treat any failure as "value unavailable" rather
	# than surfacing it. Returns an empty list (not a hard requirement)
	# when deno.exe hasn't finished its background download yet, so none
	# of these callers behave any worse than before Deno support existed.
	if os.path.exists(DenoEXE):
		return ["--js-runtimes", f"deno:{DenoEXE}"]
	return []

def _migrate_old_json_files():
	try:
		old_base = getAddonConfigBaseDir()
		old_state = os.path.join(old_base, 'AbsoluteYoutube.json')
		old_fail = os.path.join(old_base, 'AbsoluteYoutubeFail.json')
		new_dir = os.path.dirname(StateFilePath)
		if not os.path.exists(new_dir):
			os.makedirs(new_dir, exist_ok=True)
		if os.path.exists(old_state):
			try:
				shutil.move(old_state, StateFilePath)
				log(f"Migrated old state file to {StateFilePath}")
			except Exception as e:
				log(f"Failed to migrate old state file: {e}")
		if os.path.exists(old_fail):
			try:
				shutil.move(old_fail, FAILED_DOWNLOADS_FILE)
				log(f"Migrated old fail file to {FAILED_DOWNLOADS_FILE}")
			except Exception as e:
				log(f"Failed to migrate old fail file: {e}")
	except Exception as e:
		log(f"Error during migration of old JSON files: {e}")

def _safe_write_json(path, data):
	# Atomic write: write to a temp file, fsync it, keep a .bak copy of the
	# previous good file, then atomically replace the real path with
	# os.replace() (atomic on both Windows and POSIX). Without this, a
	# crash or forced NVDA termination exactly mid-write leaves a
	# truncated/corrupted file, and the next load silently returns an
	# empty list -- losing every pending/queued/failed download with no
	# warning. This pattern is already proven working elsewhere in this
	# project (another add-on's settings/playlist persistence).
	tmpPath = path + ".tmp"
	bakPath = path + ".bak"
	try:
		folder = os.path.dirname(path)
		if folder and not os.path.exists(folder):
			os.makedirs(folder, exist_ok=True)
		with open(tmpPath, 'w', encoding='utf-8') as f:
			json.dump(data, f, ensure_ascii=False, indent=4)
			f.flush()
			try:
				os.fsync(f.fileno())
			except Exception:
				pass
		if os.path.exists(path):
			try:
				os.replace(path, bakPath)
			except Exception:
				pass
		os.replace(tmpPath, path)
		return True
	except Exception as e:
		log(f"Error writing JSON ({path}): {e}")
		try:
			if os.path.exists(tmpPath):
				os.remove(tmpPath)
		except Exception:
			pass
		return False

def load_failed_downloads():
	try:
		if os.path.exists(FAILED_DOWNLOADS_FILE):
			with open(FAILED_DOWNLOADS_FILE, 'r', encoding='utf-8') as f:
				return json.load(f)
	except Exception as e:
		log(f"Error loading failed downloads: {e}")
	return []

def save_failed_downloads(failed_list):
	_safe_write_json(FAILED_DOWNLOADS_FILE, failed_list)

VIDEO_HISTORY_MAX = 500
_historyLock = threading.Lock()

def _historyKey(url):
	text = (url or "").strip()
	parsed = urllib.parse.urlparse(text)
	videoId = urllib.parse.parse_qs(parsed.query).get("v", [None])[0]
	if not videoId and "youtu.be" in parsed.netloc:
		videoId = parsed.path.strip("/") or None
	return videoId or text

def _historyAddEntry(entries, entry, maxItems):
	key = _historyKey(entry["url"])
	pinned = False
	keptTitle = ""
	remaining = []
	for existing in entries:
		if _historyKey(existing.get("url")) == key:
			pinned = bool(existing.get("pinned"))
			keptTitle = existing.get("title") or ""
		else:
			remaining.append(existing)
	newEntry = dict(entry)
	newEntry["pinned"] = pinned
	newEntry["title"] = keptTitle or entry.get("title") or ""
	result = [newEntry] + remaining
	while len(result) > maxItems:
		for pos in range(len(result) - 1, 0, -1):
			if not result[pos].get("pinned"):
				del result[pos]
				break
		else:
			del result[-1]
	return result

def load_video_history():
	for candidate in (VIDEO_HISTORY_FILE, VIDEO_HISTORY_FILE + ".bak"):
		if not os.path.exists(candidate):
			continue
		try:
			with open(candidate, 'r', encoding='utf-8') as f:
				data = json.load(f)
		except (OSError, ValueError) as e:
			log(f"Error loading video history ({candidate}): {e}")
			continue
		if isinstance(data, list):
			return [e for e in data if isinstance(e, dict) and e.get("url")]
	return []

def record_video_history(url, title, formatType, isPlaylist=False):
	if not url:
		return
	entry = {
		"url": str(url),
		"title": str(title or ""),
		"format": str(formatType or "mp3"),
		"is_playlist": bool(isPlaylist),
		"added_time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
	}
	with _historyLock:
		entries = load_video_history()
		_safe_write_json(VIDEO_HISTORY_FILE, _historyAddEntry(entries, entry, VIDEO_HISTORY_MAX))

def remove_video_history_entries(urls):
	keys = {_historyKey(u) for u in urls}
	with _historyLock:
		entries = load_video_history()
		kept = [e for e in entries if _historyKey(e.get("url")) not in keys]
		if len(kept) == len(entries):
			return 0
		_safe_write_json(VIDEO_HISTORY_FILE, kept)
		return len(entries) - len(kept)

def toggle_video_history_pin(urls):
	keys = {_historyKey(u) for u in urls}
	changed = []
	with _historyLock:
		entries = load_video_history()
		for e in entries:
			if _historyKey(e.get("url")) in keys:
				e["pinned"] = not e.get("pinned")
				changed.append((e["url"], e["pinned"]))
		if changed:
			_safe_write_json(VIDEO_HISTORY_FILE, entries)
	return changed

def clear_video_history():
	with _historyLock:
		return _safe_write_json(VIDEO_HISTORY_FILE, [])

_SETTING_DEFAULTS = {
	"BeepWhileConverting": True,
	"ConvertingBeepVolume": 50,
	"ProgressBeepIntervalSeconds": 10,
	"ResultFolder": "",
	"MP3Quality": 320,
	"TrimMP3Quality": 320,
	"Logging": False,
	"PlaylistMode": False,
	"PlaylistNumbering": True,
	"SkipExisting": True,
	"ResumeOnRestart": True,
	"MaxConcurrentDownloads": 1,
	"TrimLastFormat": "mp3",
	"TrimLastStartTime": "00:00:00",
	"TrimLastEndTime": "00:00:00",
	"TrimLastURL": "",
	"TrimLastDuration": "",
	"TrimLastQuality": -1,
	"UseMultiPart": True,
	"MultiPartConnections": 16,
	"SayDownloadComplete": True,
	"AutoUpdateYtDlp": False,
	"LastYtDlpCheckTime": 0,
	"UseCookies": True,
	"CookiesFile": "",
	"UseCustomUserAgent": False,
	"CustomUserAgent": "",
	"ThrottleRate": 0,
	"SleepBetweenRequests": 0,
	"RetryCount": 3,
	"FragmentRetries": 10,
	"SkipUnavailableFragments": True,
	"AbortOnError": False,
	"UseProxy": False,
	"ProxyURL": "",
	"MarkWatched": True,
	"ForceIpv4": False,
	"ForceIpv6": False,
	"UseSponsorBlock": False,
	"SponsorBlockCategories": "all",
	"ImmediateDownload": True,
	"AnnounceDownloadProgress": False,
	"SaveDescriptionText": False,
	"SaveSubtitleText": False,
	"SubtitleLanguages": "th,en",
	"AutoReadSubtitles": False,
	"AutoSkipAds": True,
	"DisableAnnouncementHold": True,
	"AdSkipExtraWords": "",
}

_SETTINGS_SCHEMA_VERSION = 2

_settingsLock = threading.RLock()
_settingsCache = None
_settingsLoading = False
_settingsPersistBlocked = False

# The settings store deliberately logs through api.log and never through
# log(): log() itself calls getINI("Logging"), so using it while the store
# is still loading would recurse straight back into the loader.

def _coerceSetting(key, value):
	default = _SETTING_DEFAULTS[key]
	if isinstance(default, bool):
		if isinstance(value, bool):
			return value
		if isinstance(value, str) and value.strip().lower() in ("true", "false"):
			return value.strip().lower() == "true"
		raise ValueError(key)
	if isinstance(default, int):
		if isinstance(value, bool):
			raise ValueError(key)
		if isinstance(value, int):
			return value
		if isinstance(value, str):
			return int(value.strip())
		raise ValueError(key)
	if isinstance(value, str):
		return value
	raise ValueError(key)

def _readLegacyIniValues():
	# Only keys that are explicitly present in the base profile are taken,
	# so a user who never changed a setting keeps the new default.
	try:
		section = config.conf.profiles[0].get(AddOnName)
	except (AttributeError, IndexError, KeyError) as e:
		api.log.error(f"AbsoluteYoutube: could not read legacy settings from nvda.ini: {e}")
		return {}
	if not section:
		return {}
	found = {}
	for key in _SETTING_DEFAULTS:
		if key not in section:
			continue
		try:
			found[key] = _coerceSetting(key, section[key])
		except (ValueError, TypeError):
			api.log.warning(f"AbsoluteYoutube: ignored invalid legacy value for {key}")
	return found

def _readSettingsDocument():
	if os.path.exists(SettingsFilePath):
		try:
			with open(SettingsFilePath, 'r', encoding='utf-8') as f:
				return json.load(f)
		except (OSError, ValueError) as e:
			api.log.error(f"AbsoluteYoutube: settings file unreadable ({SettingsFilePath}): {e}")
	bakPath = SettingsFilePath + ".bak"
	if os.path.exists(bakPath):
		try:
			with open(bakPath, 'r', encoding='utf-8') as f:
				bakDoc = json.load(f)
			if isinstance(bakDoc, dict):
				api.log.warning("AbsoluteYoutube: restored settings from backup copy")
				return bakDoc
		except (OSError, ValueError) as e:
			api.log.error(f"AbsoluteYoutube: settings backup unreadable: {e}")
	return None

def _persistSettings(settings):
	return _safe_write_json(SettingsFilePath, {"schemaVersion": _SETTINGS_SCHEMA_VERSION, "settings": settings})

def _buildSettingsCache():
	global _settingsPersistBlocked
	settings = dict(_SETTING_DEFAULTS)
	doc = _readSettingsDocument()
	storedSettings = None
	storedVersion = 0
	legacyQueue = None
	if isinstance(doc, list):
		# Older builds kept the download queue itself in AbsoluteYoutube.json.
		legacyQueue = doc
	elif isinstance(doc, dict) and isinstance(doc.get("settings"), dict):
		storedSettings = doc["settings"]
		storedVersion = doc.get("schemaVersion")
		if not isinstance(storedVersion, int) or isinstance(storedVersion, bool):
			storedVersion = 0

	if legacyQueue is not None:
		if os.path.exists(StateFilePath):
			api.log.warning("AbsoluteYoutube: queue file already exists, old queue data stays in the .bak copy")
		elif _safe_write_json(StateFilePath, legacyQueue):
			api.log.info(f"AbsoluteYoutube: moved download queue to {StateFilePath}")
		else:
			# Writing settings over this file now would destroy the only copy of the queue.
			_settingsPersistBlocked = True
			api.log.error("AbsoluteYoutube: could not move the download queue, settings will not be saved this session")

	if storedSettings is not None:
		for key in _SETTING_DEFAULTS:
			if key not in storedSettings:
				continue
			try:
				settings[key] = _coerceSetting(key, storedSettings[key])
			except (ValueError, TypeError):
				api.log.warning(f"AbsoluteYoutube: invalid stored value for {key}, using default")
		if storedVersion < _SETTINGS_SCHEMA_VERSION:
			# One-time upgrade: cookies are now on by default to avoid blocked
			# downloads, and an older saved "off" must not keep overriding that.
			# The version stamp is rewritten, so a later manual opt-out sticks.
			settings["UseCookies"] = True
			api.log.info("AbsoluteYoutube: settings upgrade enabled UseCookies")
			if not _settingsPersistBlocked:
				_persistSettings(settings)
		return settings

	legacyValues = _readLegacyIniValues()
	settings.update(legacyValues)
	settings["UseCookies"] = True
	api.log.info(f"AbsoluteYoutube: migrated {len(legacyValues)} setting(s) from nvda.ini to {SettingsFilePath}")
	if not _settingsPersistBlocked:
		_persistSettings(settings)
	return settings

def _ensureSettingsLoaded():
	global _settingsCache, _settingsLoading
	if _settingsCache is not None:
		return
	with _settingsLock:
		if _settingsCache is not None or _settingsLoading:
			return
		_settingsLoading = True
		try:
			_settingsCache = _buildSettingsCache()
		finally:
			_settingsLoading = False

def getINI(key):
	_ensureSettingsLoaded()
	with _settingsLock:
		if _settingsCache is None:
			return _SETTING_DEFAULTS[key]
		return _settingsCache[key]

def setINI(key, value):
	if key not in _SETTING_DEFAULTS:
		raise KeyError(key)
	_ensureSettingsLoaded()
	try:
		coerced = _coerceSetting(key, value)
	except (ValueError, TypeError):
		api.log.error(f"AbsoluteYoutube: rejected invalid value for setting {key}")
		return
	with _settingsLock:
		if _settingsCache is None or _settingsCache[key] == coerced:
			return
		_settingsCache[key] = coerced
		if _settingsPersistBlocked:
			return
		_persistSettings(_settingsCache)

def PlayWave(filename, force=False):
	try:
		path = os.path.join(SoundPath, filename + ".wav")
		if os.path.exists(path) and (force or getINI("BeepWhileConverting")):
			winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC)
	except Exception as e:
		log(f"Error playing sound: {e}")

_ytDlpInstallLock = threading.Lock()

def isYtDlpFolderBuild():
	# The folder build is recognised by its _internal folder; the exe size is
	# not checked, so another add-on that drops the single-file exe into the
	# hub never makes this one download the folder build again on every load.
	return os.path.isfile(YouTubeEXE) and os.path.isfile(os.path.join(YtDlpInternalDir, "base_library.zip"))

def _verifyYtDlpZipHash(zipPath):
	try:
		sumsRequest = urllib.request.Request(YtDlpSumsURL, headers={'User-Agent': 'Mozilla/5.0'})
		with openUrl(sumsRequest, timeout=15) as response:
			sumsText = response.read().decode('utf-8', errors='replace')
	except Exception as e:
		log(f"yt-dlp checksum list unavailable, skipping hash check: {e}")
		return
	expectedHash = None
	for line in sumsText.splitlines():
		parts = line.split()
		if len(parts) == 2 and parts[1].lstrip('*') == "yt-dlp_win.zip":
			expectedHash = parts[0].lower()
			break
	if not expectedHash:
		log("yt-dlp checksum list has no entry for yt-dlp_win.zip, skipping hash check")
		return
	digest = hashlib.sha256()
	with open(zipPath, 'rb') as f:
		for chunk in iter(lambda: f.read(1024 * 1024), b''):
			digest.update(chunk)
	if digest.hexdigest() != expectedHash:
		raise RuntimeError("yt-dlp archive hash does not match the published checksum")

def _installYtDlpFolderBuild(zipPath):
	stageDir = os.path.join(SharedBinDir, "yt-dlp_stage")
	oldInternalDir = YtDlpInternalDir + ".old"
	# Startup can reach this from the first-run fetch and the auto-update at
	# the same moment; they share one staging folder, so they take turns.
	_ytDlpInstallLock.acquire()
	try:
		shutil.rmtree(stageDir, ignore_errors=True)
		os.makedirs(stageDir, exist_ok=True)
		stageRoot = os.path.realpath(stageDir)
		with zipfile.ZipFile(zipPath, 'r') as archive:
			for memberName in archive.namelist():
				targetPath = os.path.realpath(os.path.join(stageDir, memberName))
				if targetPath != stageRoot and not targetPath.startswith(stageRoot + os.sep):
					raise RuntimeError(f"unsafe path in yt-dlp archive: {memberName}")
			archive.extractall(stageDir)
		newExe = os.path.join(stageDir, "yt-dlp.exe")
		newInternalDir = os.path.join(stageDir, "_internal")
		if not (os.path.isfile(newExe) and os.path.getsize(newExe) > 1000000
				and os.path.isfile(os.path.join(newInternalDir, "base_library.zip"))):
			raise RuntimeError("yt-dlp archive is missing yt-dlp.exe or its _internal folder")
		shutil.rmtree(oldInternalDir, ignore_errors=True)
		hadOldInternal = os.path.isdir(YtDlpInternalDir)
		if hadOldInternal:
			# Fails while a download is still running from the old folder; the
			# caller's retry or the next load tries again.
			os.replace(YtDlpInternalDir, oldInternalDir)
		try:
			os.replace(newInternalDir, YtDlpInternalDir)
			os.replace(newExe, YouTubeEXE)
		except Exception:
			shutil.rmtree(YtDlpInternalDir, ignore_errors=True)
			if hadOldInternal and os.path.isdir(oldInternalDir):
				os.replace(oldInternalDir, YtDlpInternalDir)
			raise
		shutil.rmtree(oldInternalDir, ignore_errors=True)
	finally:
		shutil.rmtree(stageDir, ignore_errors=True)
		_ytDlpInstallLock.release()

def download_and_replace_yt_dlp_binary():
	# Single source of truth for the actual "fetch latest yt-dlp.exe and put
	# it in place" work. This used to be implemented twice -- once in
	# __init__.py for the on-startup auto-update path, once again inline in
	# Youtube_settings.py's "Update yt-dlp now" button -- which is exactly
	# the kind of duplication that already bit this add-on once before with
	# build_ytdlp_command(): a fix applied to one copy (clearing yt-dlp's
	# own extraction cache after replacing the binary, below) would
	# silently not apply to the other. Those two callers, and now also
	# ensure_yt_dlp_available() below (the first-run fetch into the shared
	# bin\ hub), all call this and only handle their own UI/speech/retry
	# feedback around it.
	os.makedirs(SharedBinDir, exist_ok=True)
	zipRequest = urllib.request.Request(YtDlpFolderZipURL, headers={'User-Agent': 'Mozilla/5.0'})
	tempZip = os.path.join(tempfile.gettempdir(), f"yt-dlp_win_{uuid.uuid4().hex}.zip")
	try:
		with openUrl(zipRequest, timeout=120) as response, open(tempZip, 'wb') as outFile:
			shutil.copyfileobj(response, outFile)
		_verifyYtDlpZipHash(tempZip)
		_installYtDlpFolderBuild(tempZip)
	finally:
		try:
			if os.path.exists(tempZip):
				os.remove(tempZip)
		except OSError as e:
			log(f"Could not remove temporary yt-dlp archive: {e}")
	# yt-dlp caches per-player-version extraction results (signature and
	# n-parameter decryption functions, PO token data) in its own cache
	# directory, entirely separate from yt-dlp.exe itself. Replacing the
	# binary does not clear this cache, so a build that ships a fix for a
	# broken/changed YouTube player can still keep using stale cached
	# extraction results left over from before the update and fail the
	# exact same way it did before updating -- yt-dlp's own documentation
	# names this as the most common cause of a false "video unavailable"
	# that updating the binary alone doesn't resolve. `--rm-cache-dir` is
	# yt-dlp's own command for finding and clearing that directory
	# correctly, rather than this add-on guessing the path itself.
	try:
		# creationflags=CREATE_NO_WINDOW is required here, matching every
		# other yt-dlp subprocess call in this file (get_yt_dlp_versions,
		# the trim/probe calls, and run_download's Popen). Without it, this
		# specific call was the one place that launched yt-dlp.exe (a
		# console app) with no flag suppressing its console window, so a
		# real conhost window popped up and briefly took the foreground.
		# NVDA's own foreground-window handling has a known slow path for a
		# freshly-appeared console window (_getConhostAPILevel), which is
		# exactly what the watchdog logged as a freeze right after this
		# call ran -- self-inflicted by this omission, not anything wrong
		# with --rm-cache-dir itself.
		subprocess.run(
			[YouTubeEXE, "--rm-cache-dir"],
			capture_output=True, timeout=30, check=False,
			creationflags=subprocess.CREATE_NO_WINDOW
		)
		log("yt-dlp cache directory cleared after update")
	except Exception as cache_error:
		log(f"Could not clear yt-dlp cache directory after update: {cache_error}")

def ensure_yt_dlp_available(statusCallback=None):
	# Same shape as ensure_aria2c_available()/ensure_deno_available(): a
	# fast exists-check that's a no-op once yt-dlp.exe is present, and a
	# background-thread fetch (never blocking NVDA's startup) otherwise.
	#
	# yt-dlp.exe moved here, into the shared bin\ hub (SharedBinDir),
	# rather than staying bundled inside this add-on's own lib\ folder the
	# way ffmpeg still does (see ConverterEXE above) -- unlike ffmpeg,
	# yt-dlp needs to be replaced far more often (it ships new releases
	# frequently to keep up with YouTube's own changes, as this add-on's
	# whole JS-runtime saga demonstrated), and a copy bundled inside the
	# add-on's own install folder gets silently reset back to whatever
	# shipped in the package every time the add-on itself is
	# reinstalled/updated -- exactly the durability aria2c and Deno
	# already got right by living under the add-on's config directory
	# instead. This also means a fresh install now fetches yt-dlp.exe on
	# first load rather than shipping it in the package at all.
	if isYtDlpFolderBuild():
		if statusCallback:
			wx.CallAfter(statusCallback, True)
		return
	def _worker():
		maxRetries = 3
		backoffSeconds = 2
		for attempt in range(1, maxRetries + 1):
			try:
				download_and_replace_yt_dlp_binary()
				log(f"yt-dlp (folder build) installed in {SharedBinDir}")
				if statusCallback:
					wx.CallAfter(statusCallback, True)
				return
			except Exception as e:
				log(f"Error downloading yt-dlp.exe (attempt {attempt}/{maxRetries}): {e}")
				if attempt < maxRetries:
					time.sleep(backoffSeconds)
					backoffSeconds *= 2
		log("yt-dlp.exe download failed after all retries; YouTube downloads will stay unavailable until the next add-on load.")
		if statusCallback:
			wx.CallAfter(statusCallback, False)
	threading.Thread(target=_worker, daemon=True).start()

def get_yt_dlp_versions():
	# Blocking network + subprocess work, deliberately not wrapped in its
	# own thread here -- callers that are already on the main thread must
	# use check_yt_dlp_update() below instead of calling this directly,
	# while callers already running on a background thread (see __init__.py)
	# can call this synchronously without spawning a redundant thread.
	if not os.path.exists(YouTubeEXE):
		return None, None
	try:
		current_version = subprocess.check_output(
			[YouTubeEXE, "--version"],
			stderr=subprocess.STDOUT,
			creationflags=subprocess.CREATE_NO_WINDOW
		).decode().strip()
		req = urllib.request.Request(
			"https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest",
			headers={'User-Agent': 'Mozilla/5.0'}
		)
		with openUrl(req, timeout=10) as response:
			data = json.loads(response.read().decode())
			latest_version = data['tag_name']
		return current_version, latest_version
	except Exception as e:
		log(f"Error checking yt-dlp update: {e}")
		return None, None

def _download_aria2c_worker(statusCallback=None):
	# Runs entirely on a background thread. This is called on every add-on
	# load, but os.path.exists(Aria2cEXE) makes it a no-op after the first
	# successful run -- Aria2cDir lives under the add-on's own config
	# directory, which an NVDA add-on install/update/uninstall never
	# touches, so the file downloaded here survives future add-on updates
	# without needing to be re-fetched or separately migrated.
	if os.path.exists(Aria2cEXE):
		return
	maxRetries = 3
	backoffSeconds = 2
	tmpZipPath = os.path.join(Aria2cDir, "aria2c_download.tmp")
	for attempt in range(1, maxRetries + 1):
		try:
			releaseReq = urllib.request.Request(
				Aria2cReleaseAPI,
				headers={'User-Agent': 'Mozilla/5.0'}
			)
			with openUrl(releaseReq, timeout=15) as response:
				releaseData = json.loads(response.read().decode())
			assetUrl = None
			for asset in releaseData.get('assets', []):
				assetName = asset.get('name', '').lower()
				if assetName.endswith('.zip') and 'win-64bit' in assetName:
					assetUrl = asset.get('browser_download_url')
					break
			if not assetUrl:
				log("Error: no matching win-64bit aria2c release asset found")
				return
			zipReq = urllib.request.Request(assetUrl, headers={'User-Agent': 'Mozilla/5.0'})
			with openUrl(zipReq, timeout=60) as response, open(tmpZipPath, 'wb') as f:
				shutil.copyfileobj(response, f)
			with zipfile.ZipFile(tmpZipPath, 'r') as archive:
				exeEntryName = next((n for n in archive.namelist() if n.lower().endswith("aria2c.exe")), None)
				if not exeEntryName:
					log("Error: aria2c.exe not found inside downloaded release archive")
					return
				extractedBytes = archive.read(exeEntryName)
			# A real aria2c.exe build is several hundred KB; anything far
			# smaller almost certainly means a truncated download or an
			# HTML error page saved as if it were the archive.
			if len(extractedBytes) < 200000:
				log(f"Error: extracted aria2c.exe looked too small ({len(extractedBytes)} bytes), discarding")
				return
			tmpExePath = Aria2cEXE + ".tmp"
			with open(tmpExePath, 'wb') as f:
				f.write(extractedBytes)
			os.replace(tmpExePath, Aria2cEXE)
			log(f"aria2c.exe downloaded successfully to {Aria2cEXE}")
			if statusCallback:
				wx.CallAfter(statusCallback, True)
			return
		except Exception as e:
			log(f"Error downloading aria2c.exe (attempt {attempt}/{maxRetries}): {e}")
			if attempt < maxRetries:
				time.sleep(backoffSeconds)
				backoffSeconds *= 2
		finally:
			try:
				if os.path.exists(tmpZipPath):
					os.remove(tmpZipPath)
			except Exception:
				pass
	log("aria2c.exe download failed after all retries; multi-part downloading will stay unavailable until the next add-on load.")
	if statusCallback:
		wx.CallAfter(statusCallback, False)

def ensure_aria2c_available(statusCallback=None):
	# Safe to call unconditionally: does nothing but a fast os.path.exists()
	# check when aria2c.exe is already present, and otherwise hands the
	# actual network fetch off to a background thread so this never blocks
	# NVDA's startup (Section 5.1/5.7).
	if os.path.exists(Aria2cEXE):
		if statusCallback:
			wx.CallAfter(statusCallback, True)
		return
	threading.Thread(target=_download_aria2c_worker, args=(statusCallback,), daemon=True).start()

def _fetch_and_install_deno():
	# The actual fetch-extract-validate-replace work, factored out so
	# _download_deno_worker() (retrying, skip-if-present, used at add-on
	# startup) and download_and_replace_deno_binary() (single-attempt,
	# always-refetch, used by the "Update Deno now" button) share one
	# implementation instead of drifting into two copies -- exactly the
	# mistake this add-on already made once with the yt-dlp binary
	# replace logic (see download_and_replace_yt_dlp_binary()'s comment)
	# and once with the download-command builder itself
	# (build_ytdlp_command()'s comment). Raises on any failure; callers
	# decide how to log/retry/report that.
	releaseReq = urllib.request.Request(
		DenoReleaseAPI,
		headers={'User-Agent': 'Mozilla/5.0'}
	)
	with openUrl(releaseReq, timeout=15) as response:
		releaseData = json.loads(response.read().decode())
	assetUrl = None
	for asset in releaseData.get('assets', []):
		assetName = asset.get('name', '').lower()
		# Deno's own release assets include both "deno-*" (the full CLI,
		# which bundles the JS engine yt-dlp needs) and
		# "denort-*"/"libdenort-*" (a runtime-only/embeddable variant).
		# yt-dlp's own EJS wiki explicitly says to fetch "deno", not
		# "denort", when pulling from Deno's GitHub releases -- an
		# exact-name match here (rather than a substring check) avoids
		# accidentally matching one of those other variants.
		if assetName == 'deno-x86_64-pc-windows-msvc.zip':
			assetUrl = asset.get('browser_download_url')
			break
	if not assetUrl:
		raise RuntimeError("No matching win-x64 deno release asset found")
	tmpZipPath = os.path.join(DenoDir, f"deno_download_{uuid.uuid4().hex}.tmp")
	try:
		zipReq = urllib.request.Request(assetUrl, headers={'User-Agent': 'Mozilla/5.0'})
		with openUrl(zipReq, timeout=120) as response, open(tmpZipPath, 'wb') as f:
			shutil.copyfileobj(response, f)
		with zipfile.ZipFile(tmpZipPath, 'r') as archive:
			exeEntryName = next((n for n in archive.namelist() if n.lower().endswith("deno.exe")), None)
			if not exeEntryName:
				raise RuntimeError("deno.exe not found inside downloaded release archive")
			extractedBytes = archive.read(exeEntryName)
		# A real deno.exe build is tens of megabytes; anything far smaller
		# almost certainly means a truncated download or an HTML error
		# page saved as if it were the archive.
		if len(extractedBytes) < 10000000:
			raise RuntimeError(f"extracted deno.exe looked too small ({len(extractedBytes)} bytes)")
		tmpExePath = DenoEXE + ".tmp"
		with open(tmpExePath, 'wb') as f:
			f.write(extractedBytes)
		os.replace(tmpExePath, DenoEXE)
	finally:
		try:
			if os.path.exists(tmpZipPath):
				os.remove(tmpZipPath)
		except Exception:
			pass

def download_and_replace_deno_binary():
	# Single-attempt, always-refetch entry point for the manual
	# "Update Deno now" button. Unlike _download_deno_worker() below, this
	# does not skip when deno.exe already exists (updating an existing
	# binary is the entire point) and does not retry internally -- the
	# button's own caller (Youtube_settings.py) already wraps this in its
	# own try/except for UI feedback, matching how
	# download_and_replace_yt_dlp_binary()'s caller works.
	_fetch_and_install_deno()
	log(f"deno.exe updated successfully to {DenoEXE}")

def _download_deno_worker(statusCallback=None):
	# Mirrors _download_aria2c_worker() above exactly -- background-thread
	# fetch of an auxiliary binary into this add-on's own bin folder,
	# no-op after the first successful run, survives add-on updates since
	# it lives under the add-on's config directory rather than its
	# install directory.
	#
	# This exists because a live --verbose yt-dlp trace (captured through
	# this add-on's own diagnostic logging, not a guess) showed yt-dlp
	# printing, verbatim: "WARNING: [youtube] No supported JavaScript
	# runtime could be found... YouTube extraction without a JS runtime
	# has been deprecated, and some formats may be missing." -- and yt-dlp
	# has required an external JS runtime for full YouTube support since
	# version 2025.11.12. Deno is the runtime yt-dlp itself recommends and
	# is the only one enabled by default. Without it, yt-dlp falls back to
	# a small set of player clients that don't need a JS runtime, and if
	# YouTube happens to be rejecting those specific clients (as confirmed
	# happening here), there is no working fallback left at all --
	# reordering or excluding player_client values cannot fix that, only
	# a working JS runtime can.
	if os.path.exists(DenoEXE):
		return
	maxRetries = 3
	backoffSeconds = 2
	for attempt in range(1, maxRetries + 1):
		try:
			_fetch_and_install_deno()
			log(f"deno.exe downloaded successfully to {DenoEXE}")
			if statusCallback:
				wx.CallAfter(statusCallback, True)
			return
		except Exception as e:
			log(f"Error downloading deno.exe (attempt {attempt}/{maxRetries}): {e}")
			if attempt < maxRetries:
				time.sleep(backoffSeconds)
				backoffSeconds *= 2
	log("deno.exe download failed after all retries; YouTube downloads needing a JS runtime will keep failing until the next add-on load.")
	if statusCallback:
		wx.CallAfter(statusCallback, False)

def ensure_deno_available(statusCallback=None):
	# Same unconditional-safety shape as ensure_aria2c_available(): a fast
	# exists-check when deno.exe is already present, otherwise a
	# background-thread fetch that never blocks NVDA's startup.
	if os.path.exists(DenoEXE):
		if statusCallback:
			wx.CallAfter(statusCallback, True)
		return
	threading.Thread(target=_download_deno_worker, args=(statusCallback,), daemon=True).start()

def check_yt_dlp_update(callback=None):
	# Main-thread-safe entry point: always hands the blocking work in
	# get_yt_dlp_versions() off to a background thread and reports back
	# through wx.CallAfter, so this is safe to call directly from UI code.
	def _worker():
		current_version, latest_version = get_yt_dlp_versions()
		if callback:
			wx.CallAfter(callback, current_version, latest_version)
	threading.Thread(target=_worker, daemon=True).start()

def _fractionToGain(fraction):
	# Human loudness perception is much closer to logarithmic than linear:
	# a straight linear multiplier barely changes perceived loudness
	# across the top half of the range and barely attenuates anything in
	# the bottom half either -- 5% linear amplitude still sounded "like
	# 20%" to a real listener, which is why "Beep volume" had so little
	# audible effect even when it was confirmed to be the exact number
	# reaching tones.beep(). Squaring the fraction is a standard, simple
	# approximation of a perceptual/audio-taper curve, matching the same
	# fix already proven in soundAlign's own tone renderer (its
	# fraction_to_gain()). This makes AbsoluteYoutube's own slider behave
	# correctly on its own -- e.g. without soundAlign installed, where
	# tones.beep() uses this add-on's left/right values directly. When
	# soundAlign IS installed and active, its own hook on tones.beep()
	# substitutes its own "Beep volume" setting for ADDON_BEEP-category
	# sounds regardless of what's passed in here -- that's soundAlign's
	# own intentional, centralized design for giving every add-on's beeps
	# a consistent volume, and is outside this add-on's control either
	# way. This curve is what's actually heard whenever soundAlign isn't
	# in the picture.
	fraction = max(0.0, min(1.0, fraction))
	return fraction * fraction

def _playConfiguredTone(frequency, length):
	# tones.beep(), dispatched via wx.CallAfter with a direct-call
	# fallback and a 150ms length -- the proven-reliable structure for
	# repeated background-thread-driven beeps.
	#
	# Going through tones.beep() (rather than this add-on generating and
	# feeding its own raw PCM) means AbsoluteYoutube's beeps get the same
	# soundAlign panning/enhancement treatment any other add-on's beeps
	# do when soundAlign is installed -- e.g. simpleCopy's speech-history
	# beep -- with no separate pan control needed here. soundAlign's own
	# "Beep volume" setting takes over from this add-on's own slider in
	# that case (see _fractionToGain above); without soundAlign, this
	# add-on's own slider and gain curve are what's actually heard.
	beepEnabled = getINI("BeepWhileConverting")
	if not beepEnabled:
		log(f"Beep skipped ({frequency}Hz): BeepWhileConverting is off")
		return
	try:
		volumePercent = max(0, min(100, getINI("ConvertingBeepVolume")))
	except Exception:
		volumePercent = 50
	if volumePercent <= 0:
		log(f"Beep skipped ({frequency}Hz): configured volume is 0")
		return
	volume = int(round(_fractionToGain(volumePercent / 100.0) * 100))
	volume = max(1, min(100, volume))

	def _beep():
		try:
			log(f"Beep attempting ({frequency}Hz, {length}ms, configured={volumePercent}%, gain-adjusted volume={volume})")
			tones.beep(frequency, length, left=volume, right=volume)
			log(f"Beep succeeded ({frequency}Hz)")
		except Exception as e:
			log(f"Error playing tone ({frequency}Hz): {e}")

	try:
		wx.CallAfter(_beep)
	except Exception as e:
		log(f"wx.CallAfter failed for tone ({frequency}Hz), falling back to direct call: {e}")
		_beep()

def PlayStartBeep():
	_playConfiguredTone(6000, 70)

def PlayProgressBeep(frequency=600):
	_playConfiguredTone(frequency, 150)

def PlayCompleteBeep():
	_playConfiguredTone(3000, 70)

def PlayFailBeep():
	_playConfiguredTone(120, 150)

def _kill_process_tree(pid):
	# process.terminate()/kill() only signal the immediate yt-dlp.exe
	# process; if yt-dlp (or the browser cookie-copy step) spawned a
	# grandchild (ffmpeg, etc.) that grandchild keeps running and, on
	# Windows, can keep inherited stderr file/pipe handles open, which is
	# what was leaving communicate() blocked indefinitely even after the
	# nominal process we launched had already exited. taskkill /T kills the
	# whole tree so nothing is left running or holding handles open.
	try:
		subprocess.run(
			["taskkill", "/F", "/T", "/PID", str(pid)],
			stdout=subprocess.DEVNULL,
			stderr=subprocess.DEVNULL,
			stdin=subprocess.DEVNULL,
			creationflags=subprocess.CREATE_NO_WINDOW,
			timeout=10
		)
	except Exception:
		pass

def PlayTrimCompleteBeep():
	_playConfiguredTone(6000, 70)

def initialize_folders():
	global DownloadPath, _num_workers
	folder = getINI("ResultFolder") or os.path.join(AppData, "AbsoluteYoutube")
	setINI("ResultFolder", folder)
	DownloadPath = folder
	if not os.path.exists(DownloadPath):
		os.makedirs(DownloadPath, exist_ok=True)
	if not os.path.exists(ToolsPath):
		os.makedirs(ToolsPath, exist_ok=True)
	if not os.path.exists(SoundPath):
		os.makedirs(SoundPath, exist_ok=True)
	json_dir = os.path.dirname(StateFilePath)
	if not os.path.exists(json_dir):
		os.makedirs(json_dir, exist_ok=True)
	if not os.path.exists(Aria2cDir):
		os.makedirs(Aria2cDir, exist_ok=True)
	_migrate_old_json_files()
	if not os.path.exists(StateFilePath):
		saveState([])
	if getINI("UseMultiPart"):
		ensure_aria2c_available()
	# Unlike aria2c (only needed for multipart), a JS runtime affects every
	# single YouTube download regardless of any other setting, so this is
	# unconditional.
	ensure_deno_available()
	# Also unconditional: yt-dlp.exe now lives in the shared bin\ hub
	# rather than being bundled with the add-on package (see
	# ensure_yt_dlp_available()'s comment), so a fresh install has to
	# fetch it before any download of any kind can work at all.
	ensure_yt_dlp_available()
	try:
		_num_workers = getINI("MaxConcurrentDownloads")
		if _num_workers < 1:
			_num_workers = 1
		elif _num_workers > 4:
			_num_workers = 4
	except Exception:
		_num_workers = 1
	log("Initialized folders")

def saveState(queue_list):
	_safe_write_json(StateFilePath, queue_list)

def loadState():
	try:
		if os.path.exists(StateFilePath):
			with open(StateFilePath, 'r', encoding='utf-8') as f:
				return json.load(f)
	except Exception as e:
		log(f"Error loading state: {e}")
	return []

def clearState():
	_safe_write_json(StateFilePath, [])

def addDownloadToQueue(download_obj):
	if not download_obj.get("trimming"):
		record_video_history(download_obj.get("url"), download_obj.get("title"), download_obj.get("format"), download_obj.get("is_playlist", False))
	with _global_state_lock:
		queue = loadState()
		download_obj["id"] = str(uuid.uuid4())
		download_obj["start_time"] = datetime.datetime.now().isoformat()
		download_obj["status"] = "queued"
		queue.append(download_obj)
		saveState(queue)
		log(f"Added download to queue: ID {download_obj['id']}")
		return download_obj["id"]

def updateDownloadStatusInQueue(download_id, status):
	with _global_state_lock:
		queue = loadState()
		updated = False
		for item in queue:
			if item.get("id") == download_id:
				item["status"] = status
				if status in ["completed", "failed", "cancelled"]:
					item["end_time"] = datetime.datetime.now().isoformat()
				updated = True
				break
		if updated:
			saveState(queue)
	log(f"Updated download status: ID {download_id} to {status}")

def removeCompletedOrFailedDownloadsFromQueue():
	with _global_state_lock:
		queue = loadState()
		new_queue = [item for item in queue if item.get("status") not in ["completed", "failed", "cancelled"]]
		if len(new_queue) < len(queue):
			saveState(new_queue)
			log(f"Removed {len(queue) - len(new_queue)} completed/failed downloads from queue")

def makePrintable(s):
	return "".join(c if c.isprintable() else " " for c in str(s))

def validFilename(s):
	return "".join(c if c not in ["/", "\\", ":", "*", "<", ">", "?", "\"", "|", "\n", "\r", "\t"] else "_" for c in s)

def log(s):
	try:
		api.log.info(f"AbsoluteYoutube: {makePrintable(s)}")
		if getINI("Logging"):
			path = getINI("ResultFolder") or DownloadPath
			os.makedirs(path, exist_ok=True)
			with open(os.path.join(path, "log.txt"), "a", encoding="utf-8") as f:
				f.write(f"{datetime.datetime.now()} - {makePrintable(s)}\n")
	except Exception as e:
		api.log.error(f"AbsoluteYoutube: Error writing log: {e}")

def createFolder(folder):
	if not os.path.isdir(folder):
		try:
			os.makedirs(folder, exist_ok=True)
			log(f"Created folder: {folder}")
			return True
		except Exception as e:
			core.callLater(0, ui.message, _("Cannot create folder"))
			log(f"Failed to create folder: {e}")
			return False
	return True

def getCurrentAppName():
	try:
		return api.getForegroundObject().appModule.appName
	except Exception:
		return "Unknown"

def isBrowser():
	obj = api.getFocusObject()
	return obj.treeInterceptor is not None

def getCurrentDocumentURL():
	try:
		obj = api.getFocusObject()
		if hasattr(obj, 'treeInterceptor') and obj.treeInterceptor:
			try:
				url = obj.treeInterceptor.documentConstantIdentifier
				if url:
					return urllib.parse.unquote(url)
			except Exception:
				pass
	except Exception as e:
		log(f"Error getting URL: {e}")
	return None

def getLinkURL():
	obj = api.getNavigatorObject()
	if obj.role == controlTypes.Role.LINK:
		url = obj.value
		if url:
			url = urllib.parse.unquote(url)
			return url[:-1] if url.endswith("/") else url
	return ""

def getLinkName():
	obj = api.getNavigatorObject()
	if obj.role == controlTypes.Role.LINK:
		return obj.name
	return ""

def getMultimediaURLExtension():
	url = getLinkURL()
	return url[url.rfind("."):].lower() if "." in url else ""

def isValidMultimediaExtension(ext):
	return ext.replace(".", "") in {
		"aac", "avi", "flac", "mkv", "m3u8", "m4a", "m4s", "m4v",
		"mpg", "mov", "mp2", "mp3", "mp4", "mpeg", "mpegts", "ogg",
		"ogv", "oga", "ts", "vob", "wav", "webm", "wmv", "f4v",
		"flv", "swf", "avchd", "3gp"
	}

def getWebSiteTitle():
	try:
		title = api.getForegroundObject().name
		unwanted_suffixes = [" - YouTube", "| YouTube", " - Google Chrome", " - Brave", " - Microsoft Edge"]
		for suffix in unwanted_suffixes:
			title = title.replace(suffix, "")
		return title
	except Exception:
		return "Unknown_Title"

def checkFileExists(savePath, title, extension, is_trimming=False):
	if not getINI("SkipExisting"):
		return False
	sanitized_title = validFilename(title)
	filename = os.path.join(savePath, f"{sanitized_title}.{extension}")
	if is_trimming:
		return False
	if os.path.exists(filename):
		log(f"File '{filename}' already exists.")
		return True
	return False

class _ResumeDownloadsDialog(wx.Dialog):

	def __init__(self, message, onAnswer):
		super().__init__(gui.mainFrame, title=_("Resume downloads"))
		self._onAnswer = onAnswer
		self._answered = False
		mainSizer = wx.BoxSizer(wx.VERTICAL)
		mainSizer.Add(wx.StaticText(self, label=message), 0, wx.ALL, 10)
		buttonSizer = wx.BoxSizer(wx.HORIZONTAL)
		yesButton = wx.Button(self, wx.ID_YES, _("&Yes"))
		noButton = wx.Button(self, wx.ID_NO, _("&No"))
		buttonSizer.Add(yesButton, 0, wx.ALL, 5)
		buttonSizer.Add(noButton, 0, wx.ALL, 5)
		mainSizer.Add(buttonSizer, 0, wx.ALIGN_CENTER | wx.ALL, 5)
		self.SetSizerAndFit(mainSizer)
		self.CentreOnScreen()
		yesButton.SetDefault()
		yesButton.Bind(wx.EVT_BUTTON, lambda evt: self._finish(True))
		noButton.Bind(wx.EVT_BUTTON, lambda evt: self._finish(False))
		self.Bind(wx.EVT_CLOSE, lambda evt: self._finish(False))
		self.Bind(wx.EVT_CHAR_HOOK, self._onCharHook)

	def _onCharHook(self, evt):
		if evt.GetKeyCode() == wx.WXK_ESCAPE:
			self._finish(False)
			return
		evt.Skip()

	def _finish(self, answer):
		if self._answered:
			return
		self._answered = True
		onAnswer = self._onAnswer
		self._onAnswer = None
		self.Hide()
		gui.mainFrame.postPopup()
		self.Destroy()
		onAnswer(answer)

def promptResumeDownloads(downloads_list, onAnswer):
	count = len(downloads_list)
	msg = _("Found {count} interrupted downloads\nResume all?").format(count=count)
	gui.mainFrame.prePopup()
	dialog = _ResumeDownloadsDialog(msg, onAnswer)
	dialog.Show()
	dialog.Raise()

def _cleanup_temp_files(save_path, title, file_format, check_count=2):
	def _worker():
		if not title or not save_path:
			return
		sanitized_title = validFilename(title)
		temp_patterns = [
			f"{sanitized_title}.part",
			f"{sanitized_title}.ytdl",
			f"{sanitized_title}.temp",
			f"{sanitized_title}.download",
			f"{sanitized_title}.f*.tmp",
			f"{sanitized_title}.f*.webm",
			f"{sanitized_title}.f*.m4a",
			f"{sanitized_title}.f*.mp4",
			f"{sanitized_title}.part.aria2",
			f"{sanitized_title}.aria2"
		]
		if file_format == "mp3":
			temp_patterns.append(f"{sanitized_title}.mp4")
		final_file = os.path.join(save_path, f"{sanitized_title}.{file_format}")
		for _ in range(check_count):
			for pattern in temp_patterns:
				for temp_file in glob.glob(os.path.join(save_path, pattern)):
					if temp_file == final_file:
						continue
					if ('f' in os.path.basename(temp_file).split('.')[0] or
						temp_file.endswith(('.part', '.ytdl', '.temp', '.download', '.aria2', '.part.aria2', '.mp4'))):
						try:
							os.remove(temp_file)
						except Exception:
							pass
	threading.Thread(target=_worker, daemon=True).start()

BROWSER_COOKIE_RETRY_SECONDS = 600
_browserCookieState = {"failedAt": 0.0}

def buildCookieArgs():
	if getINI("UseCookies"):
		cookiesFile = getINI("CookiesFile")
		if cookiesFile and os.path.exists(cookiesFile):
			return ["--cookies", cookiesFile]
	if time.time() - _browserCookieState["failedAt"] < BROWSER_COOKIE_RETRY_SECONDS:
		return []
	if getINI("UseCookies"):
		log("Cookies are enabled but no usable cookies file is set; falling back to browser cookies")
	# Only Firefox cookies can be read by yt-dlp; the other browsers encrypt
	# them in a way it cannot decrypt, so a stored older choice is ignored.
	return ["--cookies-from-browser", "firefox"]

def get_video_duration(url):
	try:
		cmd = [YouTubeEXE, "--get-duration", "--no-playlist", "--quiet"] + js_runtime_args() + buildCookieArgs() + [url]
		result = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace', creationflags=subprocess.CREATE_NO_WINDOW, timeout=60)
		if result.returncode == 0:
			duration_str = result.stdout.strip()
			if duration_str:
				parts = duration_str.split(':')
				if len(parts) == 3:
					h, m, s = map(int, parts)
					return h * 3600 + m * 60 + s
				elif len(parts) == 2:
					m, s = map(int, parts)
					return m * 60 + s
				elif len(parts) == 1:
					return int(parts[0])
		return None
	except Exception:
		return None

PLAYLIST_FOLDER_MAX_LENGTH = 80

def _playlistFolderName(rawTitle):
	folderName = validFilename(rawTitle or "")[:PLAYLIST_FOLDER_MAX_LENGTH].strip().rstrip(". ")
	return folderName or "Playlist"

def fetchPlaylistTitle(playlistUrl):
	cmd = [
		YouTubeEXE, "--yes-playlist", "--flat-playlist", "--playlist-items", "1", "--skip-download",
		"--no-warnings",
		# The j conversion prints the title as ASCII-escaped JSON, so a Thai title
		# survives whatever code page the piped console output uses.
		"--print", "%(playlist_title)j"
	] + js_runtime_args() + [playlistUrl]
	try:
		result = subprocess.run(
			cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
			creationflags=subprocess.CREATE_NO_WINDOW, timeout=60
		)
	except (OSError, subprocess.SubprocessError) as e:
		log(f"Playlist title lookup failed: {e}")
		return None
	if result.returncode != 0:
		log(f"Playlist title lookup returned exit code {result.returncode}")
		return None
	for line in result.stdout.splitlines():
		try:
			name = json.loads(line.strip())
		except ValueError:
			continue
		if isinstance(name, str) and name.strip() and name not in ("NA", "None"):
			return name.strip()
	return None

def _retargetPlaylistFolder(cmd, playlistUrl):
	template = ""
	for pos, part in enumerate(cmd[:-1]):
		if part == "-o" and not cmd[pos + 1].startswith(("description:", "subtitle:")):
			template = cmd[pos + 1]
	currentDir = os.path.dirname(template)
	if not currentDir:
		return cmd
	realTitle = fetchPlaylistTitle(playlistUrl)
	if not realTitle:
		log(f"Playlist folder kept as '{os.path.basename(currentDir)}' (real title unavailable)")
		return cmd
	realDir = os.path.join(os.path.dirname(currentDir), _playlistFolderName(realTitle))
	if realDir == currentDir:
		return cmd
	log(f"Playlist folder resolved: '{os.path.basename(currentDir)}' -> '{os.path.basename(realDir)}'")
	return [part.replace(currentDir, realDir) for part in cmd]

def repairIncompleteFiles(path):
	def _worker():
		repaired_count = 0
		patterns = [
			"*.part", "*.ytdl", "*.temp", "*.download", "*.f*.tmp",
			"*.f*.webm", "*.f*.m4a", "*.f*.mp4", "*.part.aria2", "*.aria2"
		]
		for pattern in patterns:
			full_pattern = os.path.join(path, pattern)
			for temp_file in glob.glob(full_pattern):
				try:
					base_name, _ = os.path.splitext(temp_file)
					if base_name.endswith('.part') or base_name.endswith('.aria2'):
						base_name, _ = os.path.splitext(base_name)
					original_file = os.path.splitext(base_name)[0]
					if os.path.exists(original_file + '.mp4') or os.path.exists(original_file + '.mp3') or os.path.exists(original_file + '.wav'):
						continue
					matches = re.findall(r"^(.*?)(?:-\w+)?(?:\.\w+)?$", original_file)
					if matches:
						potential_final_base = matches[0]
						if os.path.exists(os.path.join(path, f"{potential_final_base}.mp4")) or os.path.exists(os.path.join(path, f"{potential_final_base}.mp3")) or os.path.exists(os.path.join(path, f"{potential_final_base}.wav")):
							continue
					if os.path.getsize(temp_file) > 0:
						os.remove(temp_file)
						repaired_count += 1
				except Exception:
					pass
	threading.Thread(target=_worker, daemon=True).start()

def resumeInterruptedDownloads():
	if not getINI("ResumeOnRestart"):
		return
	if not os.path.exists(StateFilePath):
		saveState([])
	with _global_state_lock:
		queue = loadState()
	downloads_to_resume = [item for item in queue if item.get("status") in ["running", "queued"]]
	if not downloads_to_resume:
		return
	path = getINI("ResultFolder") or DownloadPath
	if os.path.isdir(path):
		repairIncompleteFiles(path)
	core.callLater(0, ui.message, _("Checking interrupted downloads..."))
	for item in downloads_to_resume:
		if YouTubeEXE in item["cmd"][0] and "--continue" not in item["cmd"]:
			item["cmd"].insert(1, "--continue")
		updateDownloadStatusInQueue(item.get("id"), "queued")
		if item.get("format") in ["mp3", "wav"]:
			_cleanup_temp_files(item.get("path", ""), item.get("title", ""), item.get("format", ""))
	def _onResumeAnswer(shouldResume):
		if not shouldResume:
			for item in downloads_to_resume:
				updateDownloadStatusInQueue(item.get("id"), "cancelled")
			clearState()
			return
		for item in downloads_to_resume:
			updateDownloadStatusInQueue(item.get("id"), "queued")
			_download_queue.put(item)

	promptResumeDownloads(downloads_to_resume, _onResumeAnswer)

def start_worker_threads():
	global _num_workers
	try:
		_num_workers = getINI("MaxConcurrentDownloads")
		if _num_workers < 1:
			_num_workers = 1
		elif _num_workers > 4:
			_num_workers = 4
	except Exception:
		_num_workers = 1
	for _ in range(_num_workers):
		t = threading.Thread(target=worker_loop, daemon=True)
		t.start()
	log(f"Started {_num_workers} worker threads")

def _trackProcess(process):
	with _processLock:
		_activeProcesses[:] = [p for p in _activeProcesses if p.poll() is None]
		_activeProcesses.append(process)

def _killTrackedProcesses():
	with _processLock:
		running = [p for p in _activeProcesses if p.poll() is None]
		_activeProcesses.clear()
	for process in running:
		# taskkill is launched without waiting so closing NVDA is never held up;
		# it removes the whole tree (yt-dlp plus ffmpeg) even after NVDA exits.
		try:
			subprocess.Popen(
				["taskkill", "/F", "/T", "/PID", str(process.pid)],
				stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
				creationflags=subprocess.CREATE_NO_WINDOW,
			)
		except OSError as e:
			log(f"taskkill could not be started for pid {process.pid}: {e}")
			try:
				process.kill()
			except OSError:
				pass

def shutdown_workers():
	global _num_workers, _shuttingDown
	_shuttingDown = True
	# Items that never started stay in the queue file as queued, so the resume
	# dialog can offer them again; they must not start after teardown.
	try:
		while True:
			_download_queue.get_nowait()
			_download_queue.task_done()
	except Empty:
		pass
	for _ in range(_num_workers):
		_download_queue.put(None)
	_killTrackedProcesses()

def worker_loop():
	while True:
		item = _download_queue.get()
		if item is None:
			break
		run_download(item)
		_download_queue.task_done()

def get_failed_downloads():
	return load_failed_downloads()

def add_failed_download(url, title, format_type, duration=None):
	record_video_history(url, title, format_type)
	# _failed_lock guards this read-modify-write cycle the same way
	# _pending_lock guards pending_downloads.json. Without it, this call
	# (reached from worker_loop on a background thread every time a
	# download finally gives up) can race with the Download Fail Manager
	# dialog running on the main thread -- e.g. the user clicking "Clear
	# all" or "Download all" at the moment another item fails. Both sides
	# were doing their own unsynchronized load-then-save on the same file,
	# so whichever write landed second silently overwrote the other's
	# change, which could make a deleted item reappear or make a newly
	# failed item never actually get recorded.
	with _failed_lock:
		try:
			failed_list = load_failed_downloads()
			for item in failed_list:
				if item.get('url') == url and item.get('title') == title:
					return
			failed_item = {
				'url': url,
				'title': title,
				'format': format_type,
				'duration': duration or _("Unknown"),
				'timestamp': datetime.datetime.now().isoformat()
			}
			failed_list.append(failed_item)
			save_failed_downloads(failed_list)
		except Exception:
			pass

def remove_failed_download(url, title):
	with _failed_lock:
		try:
			failed_list = load_failed_downloads()
			new_list = [item for item in failed_list if not (item.get('url') == url and item.get('title') == title)]
			if len(new_list) < len(failed_list):
				save_failed_downloads(new_list)
				return True
			return False
		except Exception:
			return False

def clear_failed_downloads():
	with _failed_lock:
		try:
			save_failed_downloads([])
			return True
		except Exception:
			return False

def get_pending_file_path():
	base = getAddonConfigBaseDir()
	new_dir = os.path.join(base, 'ChaiChaimee', 'AbsoluteYoutube')
	return os.path.join(new_dir, 'pending_downloads.json')

def load_pending_downloads():
	pending_file = get_pending_file_path()
	if os.path.exists(pending_file):
		try:
			with open(pending_file, 'r', encoding='utf-8') as f:
				return json.load(f)
		except Exception:
			return []
	return []

def save_pending_downloads(pending_list):
	pending_file = get_pending_file_path()
	_safe_write_json(pending_file, pending_list)

def add_pending_download(url, title, format_type, is_playlist=False):
	with _pending_lock:
		pending_list = load_pending_downloads()
		for item in pending_list:
			if item.get('url') == url and item.get('format') == format_type:
				return False
		new_item = {
			'url': url,
			'title': title,
			'format': format_type,
			'is_playlist': is_playlist,
			'status': 'waiting',
			'added_time': datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
		}
		pending_list.append(new_item)
		save_pending_downloads(pending_list)
		record_video_history(url, title, format_type, is_playlist)
		return True

def mark_pending_download_downloading(url, format_type):
	with _pending_lock:
		pending_list = load_pending_downloads()
		changed = False
		for item in pending_list:
			if item.get('url') == url and item.get('format') == format_type:
				item['status'] = 'downloading'
				changed = True
		if changed:
			save_pending_downloads(pending_list)
		return changed

def remove_pending_download_by_url(url, format_type):
	with _pending_lock:
		pending_list = load_pending_downloads()
		new_list = [item for item in pending_list if not (item.get('url') == url and item.get('format') == format_type)]
		if len(new_list) != len(pending_list):
			save_pending_downloads(new_list)
			return True
		return False

def remove_pending_download_by_index(idx):
	with _pending_lock:
		pending_list = load_pending_downloads()
		if 0 <= idx < len(pending_list):
			pending_list.pop(idx)
			save_pending_downloads(pending_list)
			return True
		return False

def promote_pending_download_to_front(idx):
	# Used by the "Download" action on a single item in the Download List
	# Manager (download_list.py). The pending queue is a plain FIFO list
	# drained one item at a time by start_next_pending() -- see the
	# comment on that function -- so "download this one now" means moving
	# it to position 0 rather than mutating its status in place.
	with _pending_lock:
		pending_list = load_pending_downloads()
		if not (0 <= idx < len(pending_list)):
			return False
		item = pending_list.pop(idx)
		pending_list.insert(0, item)
		save_pending_downloads(pending_list)
		return True

def promote_pending_downloads_to_front(indices):
	# Batch version of promote_pending_download_to_front() for "Download
	# selected". The selected items are pulled out as a block, in their
	# original relative order, and reinserted at the front of the queue
	# ahead of everything else; start_next_pending() then pops them one at
	# a time as download slots free up.
	with _pending_lock:
		pending_list = load_pending_downloads()
		valid_indices = sorted(i for i in set(indices) if 0 <= i < len(pending_list))
		if not valid_indices:
			return False
		valid_index_set = set(valid_indices)
		block = [pending_list[i] for i in valid_indices]
		remaining = [item for i, item in enumerate(pending_list) if i not in valid_index_set]
		save_pending_downloads(block + remaining)
		return True

def clear_pending_downloads():
	with _pending_lock:
		save_pending_downloads([])

def get_pending_downloads():
	return load_pending_downloads()

def is_download_active():
	return _global_active_downloads > 0

def start_next_pending():
	with _pending_lock:
		pending_list = load_pending_downloads()
		if not pending_list:
			return False
		next_item = pending_list.pop(0)
		save_pending_downloads(pending_list)
	core.callLater(0, ui.message, _("Starting next download from queue: {title}").format(title=next_item['title']))
	convertToMP(next_item['format'], getINI("ResultFolder") or DownloadPath, next_item['is_playlist'], next_item['url'], next_item['title'])
	return True

_bandwidth_cache = {"kbps": None, "timestamp": 0}
_BANDWIDTH_CACHE_TTL = 600

_DOWNLOADER_ERROR_MARKERS = (
	"aria2c", "general protocol error", "connection refused",
	"could not resolve host", "network is unreachable",
	"timeout was reached", "max download tries",
	"unable to connect", "connection reset", "connection aborted",
	"http error 429", "http error 500", "http error 502", "http error 503",
	"remote end closed connection", "eof occurred in violation of protocol",
	"read timed out", "temporary failure in name resolution",
)

# "This video is not available" is yt-dlp's own extractor-level message and
# is genuinely ambiguous: a real deleted/private/region-blocked video says
# this, but so does a perfectly normal, existing video when the installed
# yt-dlp.exe is too old to correctly parse YouTube's current player
# response -- this is one of the most common yt-dlp support complaints, and
# is the confirmed shape seen here: six unrelated, still-existing videos all
# failed with the identical message in the same run, which a handful of
# genuinely-removed videos would not do. The fix isn't to guess in the
# add-on's own logic which case it is; it's to surface the yt-dlp version
# comparison this add-on already has (get_yt_dlp_versions) so the user gets
# an actionable distinction instead of a bare "Download failed."
_EXTRACTOR_UNAVAILABLE_MARKERS = (
	"this video is not available", "video unavailable",
)

_ytdlp_version_cache = {"current": None, "latest": None, "timestamp": 0}
_YTDLP_VERSION_CACHE_TTL = 3600

def _looks_like_extractor_unavailable_error(stderr_text):
	lowered = (stderr_text or "").lower()
	return any(marker in lowered for marker in _EXTRACTOR_UNAVAILABLE_MARKERS)

# Confirmed via a live --verbose trace from this add-on's own logging (not
# a guess): with no JS runtime installed, yt-dlp's own debug output prints
# "JS runtimes: none" and lists every JS Challenge Provider as
# "(unavailable)", then falls back to a small no-JS-needed client set --
# which in that trace was down to exactly two clients, both already
# blocked by YouTube, leaving no working path at all. yt-dlp has required
# an external JS runtime (Deno recommended) for full YouTube support since
# 2025.11.12; this checks for that exact signature so the failure message
# can point at the real fix (install a JS runtime) instead of leaving the
# user to guess between "video is gone" and "yt-dlp is broken."
def _looks_like_missing_js_runtime(stderr_text):
	lowered = (stderr_text or "").lower()
	return "js runtimes: none" in lowered

def _get_cached_yt_dlp_versions():
	# get_yt_dlp_versions() hits the GitHub releases API on top of a
	# subprocess call; calling it once per failed item in a large failed
	# batch (this run failed 6 items back to back) would both add
	# noticeable latency to every failure and risk GitHub's unauthenticated
	# rate limit. A short-lived cache (same TTL pattern as _bandwidth_cache
	# above) means a whole batch of failures only triggers one real check.
	now = time.time()
	if _ytdlp_version_cache["current"] is None or (now - _ytdlp_version_cache["timestamp"]) > _YTDLP_VERSION_CACHE_TTL:
		current_version, latest_version = get_yt_dlp_versions()
		_ytdlp_version_cache["current"] = current_version
		_ytdlp_version_cache["latest"] = latest_version
		_ytdlp_version_cache["timestamp"] = now
	return _ytdlp_version_cache["current"], _ytdlp_version_cache["latest"]

def estimate_optimal_connections(user_setting):
	now = time.time()
	if _bandwidth_cache["kbps"] is None or (now - _bandwidth_cache["timestamp"]) > _BANDWIDTH_CACHE_TTL:
		try:
			probe_bytes = 250_000
			probe_url = f"https://speed.cloudflare.com/__down?bytes={probe_bytes}"
			probe_request = urllib.request.Request(
				probe_url,
				headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AbsoluteYoutube-BandwidthProbe"}
			)
			probe_start = time.time()
			bytes_read = 0
			with openUrl(probe_request, timeout=5) as resp:
				deadline = probe_start + 5
				while bytes_read < probe_bytes and time.time() < deadline:
					chunk = resp.read(16_384)
					if not chunk:
						break
					bytes_read += len(chunk)
			probe_elapsed = max(time.time() - probe_start, 0.001)
			if bytes_read <= 0:
				raise ValueError("Bandwidth probe received no data")
			_bandwidth_cache["kbps"] = (bytes_read / 1024) / probe_elapsed
			_bandwidth_cache["timestamp"] = now
		except Exception as e:
			log(f"Bandwidth probe failed, keeping configured connection count: {e}")
			return user_setting
	kbps = _bandwidth_cache["kbps"]
	if kbps is None:
		return user_setting
	if kbps < 300:
		suggested = 2
	elif kbps < 800:
		suggested = 4
	elif kbps < 2000:
		suggested = 8
	else:
		suggested = 16
	return min(user_setting, suggested)

def _adjust_multipart_connections(cmd, new_connections):
	try:
		if "--external-downloader-args" in cmd:
			idx = cmd.index("--external-downloader-args")
			downloader_prefix, _, args_str = cmd[idx + 1].partition(":")
			args_str = re.sub(r"-x\d+", f"-x{new_connections}", args_str)
			args_str = re.sub(r"-j\d+", f"-j{new_connections}", args_str)
			args_str = re.sub(r"-s\d+", f"-s{new_connections}", args_str)
			cmd[idx + 1] = f"{downloader_prefix}:{args_str}"
		elif "--concurrent-fragments" in cmd:
			idx = cmd.index("--concurrent-fragments")
			cmd[idx + 1] = str(new_connections)
	except Exception:
		pass
	return cmd

def _fallback_to_native_downloader(cmd, connections):
	new_cmd = list(cmd)
	try:
		idx = new_cmd.index("--external-downloader")
		del new_cmd[idx:idx + 2]
	except ValueError:
		pass
	try:
		idx = new_cmd.index("--external-downloader-args")
		del new_cmd[idx:idx + 2]
	except ValueError:
		pass
	new_cmd.extend(["--concurrent-fragments", str(max(1, connections))])
	return new_cmd

def _looks_like_downloader_error(stderr_text):
	lowered = (stderr_text or "").lower()
	return any(marker in lowered for marker in _DOWNLOADER_ERROR_MARKERS)

def _looks_like_bot_check(stderr_text):
	lowered = (stderr_text or "").lower()
	return "sign in to confirm" in lowered and "not a bot" in lowered

def _looks_like_cookie_extract_failure(stderr_text):
	lowered = (stderr_text or "").lower()
	if "cookie database" in lowered and "could not copy" in lowered:
		return True
	return "failed to decrypt" in lowered and "cookie" in lowered

def _strip_browser_cookies(cmd):
	stripped = []
	skipNext = False
	for part in cmd:
		if skipNext:
			skipNext = False
			continue
		if part == "--cookies-from-browser":
			skipNext = True
			continue
		stripped.append(part)
	return stripped

def _poll_download_progress(save_path, total_bytes, process, stop_event, needs_extraction, announce_enabled):
	# Beeping was removed from this function -- see _progress_beep_heartbeat
	# below. Byte-percentage buckets depend on save_path scanning and a
	# total_bytes estimate that can be wrong or unavailable for some
	# formats/sources, so a beep tied to bucket changes could go quiet for
	# long stretches (or the whole download) even while everything was
	# working normally. A plain time-based heartbeat has no such
	# dependency: it beeps on a fixed interval from the moment the process
	# starts until it exits, independent of whether percentage tracking
	# itself is working.
	ANNOUNCE_MIN_INTERVAL = 2.0
	CONVERTING_REPEAT_INTERVAL = 10.0
	start_time = time.time()
	last_announce_time = time.time()
	last_bucket = 0
	last_mb = -1
	in_postprocess = False
	last_converting_announce = 0.0
	while not stop_event.is_set() and process.poll() is None:
		try:
			now = time.time()
			if in_postprocess:
				if now - last_converting_announce >= CONVERTING_REPEAT_INTERVAL:
					last_converting_announce = now
					if announce_enabled:
						core.callLater(0, ui.message, _("Converting"))
				stop_event.wait(2)
				continue
			current_bytes = 0
			for entry in os.scandir(save_path):
				if entry.is_file() and entry.stat().st_mtime >= start_time - 5:
					current_bytes += entry.stat().st_size
			if current_bytes > 0:
				if total_bytes:
					percent = min(100, (current_bytes / total_bytes) * 100)
					bucket = int(percent // 10) * 10
					if bucket != last_bucket and (now - last_announce_time) >= ANNOUNCE_MIN_INTERVAL:
						last_bucket = bucket
						last_announce_time = now
						if announce_enabled:
							core.callLater(0, ui.message, _("{percent}%").format(percent=bucket))
					if needs_extraction and percent >= 95 \
							and (now - last_announce_time) >= ANNOUNCE_MIN_INTERVAL:
						in_postprocess = True
						last_announce_time = now
						last_converting_announce = now
						if announce_enabled:
							core.callLater(0, ui.message, _("Converting"))
				else:
					mb = int(current_bytes / (1024 * 1024))
					mb_bucket = (mb // 5) * 5
					if mb_bucket != last_mb and mb_bucket > 0 and (now - last_announce_time) >= ANNOUNCE_MIN_INTERVAL:
						last_mb = mb_bucket
						last_announce_time = now
						if announce_enabled:
							core.callLater(0, ui.message, _("{mb} MB downloaded").format(mb=mb_bucket))
		except Exception:
			pass
		stop_event.wait(2)

def _progress_beep_heartbeat(stop_event, process):
	# Plain time-based beep, independent of _poll_download_progress: beeps
	# on a fixed interval (config-controlled) from the moment the process
	# starts until it exits or stop_event is set, so it stays audible
	# for the whole download/convert regardless of whether byte/percentage
	# tracking is working for this particular file.
	try:
		interval = getINI("ProgressBeepIntervalSeconds")
		if interval < 1:
			interval = 1
	except Exception:
		interval = 10
	log(f"Progress beep heartbeat started, interval={interval}s")
	tickCount = 0
	# 5-step frequency cycle (was a 2-value alternation) -- close enough
	# together to still read as the same "tick" sound, just with a bit
	# more variety.
	TICK_FREQUENCIES = (600, 630, 660, 630, 600)
	# Polled in short slices rather than one long stop_event.wait(interval)
	# so a tick that's about to fire can be skipped if the process finished
	# during this same window -- otherwise the last tick and the complete
	# beep could land well under a second apart and read as a double-beep.
	POLL_GRANULARITY = 0.5
	elapsed = 0.0
	while not stop_event.is_set() and process.poll() is None:
		if stop_event.wait(POLL_GRANULARITY):
			break
		if process.poll() is not None:
			break
		elapsed += POLL_GRANULARITY
		if elapsed + 1e-6 < interval:
			continue
		elapsed = 0.0
		if stop_event.is_set() or process.poll() is not None:
			break
		tickCount += 1
		tickFrequency = TICK_FREQUENCIES[(tickCount - 1) % len(TICK_FREQUENCIES)]
		log(f"Progress beep heartbeat tick #{tickCount}")
		PlayProgressBeep(tickFrequency)
	log(f"Progress beep heartbeat ended after {tickCount} tick(s)")

def get_estimated_filesize(url, file_format):
	try:
		cmd = [YouTubeEXE, "--no-playlist", "--quiet"]
		if file_format in ("mp3", "wav"):
			cmd += ["-f", "bestaudio/best"]
		else:
			cmd += ["-f", "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b"]
		cmd += ["--print", "filesize,filesize_approx"] + js_runtime_args() + buildCookieArgs() + [url]
		result = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace',
								creationflags=subprocess.CREATE_NO_WINDOW, timeout=60)
		if result.returncode == 0:
			for line in result.stdout.strip().splitlines():
				line = line.strip()
				if line and line.upper() != "NA":
					try:
						return int(float(line))
					except ValueError:
						continue
		return None
	except Exception:
		return None

def run_download(item):
	download_id = item["id"]
	cmd = item["cmd"]
	save_path = item["path"]
	url = item["url"]
	title = item["title"]
	file_format = item["format"]
	is_trimming = item.get("trimming", False)
	is_multipart_download = item.get("is_multipart", False)
	requested_connections = item.get("requested_connections")

	with _global_active_lock:
		global _global_active_downloads
		_global_active_downloads += 1
		concurrent_downloads = _global_active_downloads

	if is_multipart_download and requested_connections:
		bandwidth_capped = estimate_optimal_connections(requested_connections)
		if concurrent_downloads > 1:
			effective_connections = max(2, bandwidth_capped // concurrent_downloads)
		else:
			effective_connections = bandwidth_capped
		if effective_connections != requested_connections:
			cmd = _adjust_multipart_connections(cmd, effective_connections)
			item["cmd"] = cmd

	if item.get("is_playlist"):
		cmd = _retargetPlaylistFolder(cmd, url)
		item["cmd"] = cmd

	updateDownloadStatusInQueue(download_id, "running")
	PlayStartBeep()
	process = None
	try:
		DEFAULT_TIMEOUT = 10800
		# get_video_duration() is a separate, synchronous subprocess/network
		# round-trip (up to several seconds) that was previously run before
		# launching the actual download -- that's what was delaying the
		# heartbeat's first tick well past the start beep, since nothing
		# past it (including Popen() and starting the heartbeat thread)
		# could begin until it returned. It only ever matters for videos
		# over ~55 minutes anyway (DEFAULT_TIMEOUT already covers 3 hours
		# via the max() below), so it's fetched in parallel on its own
		# thread instead; timeoutHolder is read fresh at the point
		# process.wait() actually needs it, whatever value is in it by then.
		timeoutHolder = [DEFAULT_TIMEOUT]
		def _fetchDurationForTimeout():
			try:
				duration_seconds = get_video_duration(url)
				if duration_seconds:
					timeoutHolder[0] = max(DEFAULT_TIMEOUT, int(duration_seconds * 3) + 900)
			except Exception:
				pass
		threading.Thread(target=_fetchDurationForTimeout, daemon=True).start()
		si = subprocess.STARTUPINFO()
		si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
		si.wShowWindow = subprocess.SW_HIDE
		# stderr is captured to a real temp file instead of subprocess.PIPE.
		# communicate() on Windows hangs indefinitely past its own timeout
		# if yt-dlp spawns a grandchild (ffmpeg, etc.) that inherits the
		# pipe's write handle and outlives yt-dlp itself -- the reader
		# thread never sees EOF, so .join() inside communicate() blocks
		# forever regardless of the timeout= value passed in. A file
		# doesn't have that problem: process.wait() bounds correctly on
		# the process handle itself, and we just read the file afterward.
		stderrLogPath = None
		stderrLogFile = None
		try:
			stderrFd, stderrLogPath = tempfile.mkstemp(prefix="ytdlp_stderr_", suffix=".log")
			stderrLogFile = os.fdopen(stderrFd, "wb")
		except Exception:
			stderrLogPath = None
			stderrLogFile = None
		sidecarSince = time.time() - 5
		process = subprocess.Popen(
			cmd,
			stdout=subprocess.DEVNULL,
			stderr=(stderrLogFile if stderrLogFile else subprocess.DEVNULL),
			stdin=subprocess.DEVNULL,
			cwd=save_path,
			startupinfo=si,
			creationflags=subprocess.CREATE_NO_WINDOW
		)
		_trackProcess(process)
		if stderrLogFile:
			stderrLogFile.close()
		progress_stop_event = None
		if not is_trimming:
			announce_enabled = getINI("AnnounceDownloadProgress")
			if announce_enabled:
				core.callLater(0, ui.message, _("0%"))
			progress_stop_event = threading.Event()
			# Heartbeat is started before the (potentially several-second)
			# filesize estimate below, and before _poll_download_progress,
			# so its interval timer starts counting from right when the
			# subprocess actually begins -- as close as possible to the
			# moment the start beep played -- rather than only after
			# get_estimated_filesize() happens to finish.
			heartbeat_thread = threading.Thread(
				target=_progress_beep_heartbeat,
				args=(progress_stop_event, process),
				daemon=True
			)
			heartbeat_thread.start()
			estimated_total_bytes = get_estimated_filesize(url, file_format)
			progress_thread = threading.Thread(
				target=_poll_download_progress,
				args=(save_path, estimated_total_bytes, process, progress_stop_event,
					  file_format in ("mp3", "wav"), announce_enabled),
				daemon=True
			)
			progress_thread.start()

		def monitor_process():
			try:
				process.wait(timeout=timeoutHolder[0])
				return_code = process.returncode
				if _shuttingDown and return_code != 0:
					# Stopped by add-on teardown, not a real failure; the item stays
					# queued or running in the state file for the resume dialog.
					return
				stderr_text = ""
				if stderrLogPath:
					try:
						with open(stderrLogPath, "rb") as f:
							stderr_text = f.read().decode('utf-8', errors='replace').strip()
					except Exception:
						stderr_text = ""
				if return_code == 0:
					if is_trimming:
						PlayTrimCompleteBeep()
					else:
						PlayCompleteBeep()
					if getINI("SayDownloadComplete"):
						core.callLater(0, ui.message, _("Download complete"))
					updateDownloadStatusInQueue(download_id, "completed")
					remove_failed_download(url, title)
					if "--write-subs" in item["cmd"]:
						for stderrLine in stderr_text.split("\n"):
							if "ubtitle" in stderrLine and not stderrLine.startswith("[debug]"):
								log(f"yt-dlp subtitle note: {stderrLine.strip()[:300]}")
						if "no subtitles for the requested languages" in stderr_text and item.get("url"):
							threading.Thread(target=_logAvailableSubtitles, args=(item["url"],), daemon=True).start()
					if not is_trimming:
						try:
							_finalizeSidecars(item["cmd"], sidecarSince)
						except Exception as e:
							log(f"Sidecar text conversion failed: {e}")
				else:
					# yt-dlp's own stderr was previously only pattern-matched
					# in memory (against _DOWNLOADER_ERROR_MARKERS) and then
					# discarded once this function returned -- the temp file
					# it was read from is deleted in the finally block below.
					# That left no way to see what yt-dlp actually reported
					# for a permanent failure, which is exactly the
					# information needed to answer "why did this fail" from
					# a log.txt review. Logging a bounded excerpt (per the
					# output-length-safety principle applied to logs rather
					# than speech) makes the real cause visible in the next
					# session's log instead of only being guessable.
					#
					# With --verbose now enabled (see build_ytdlp_command),
					# a failing run's stderr is a full step-by-step trace
					# rather than a single line, and the step that actually
					# explains the failure (which player client was tried,
					# whether cookies loaded, the real HTTP response) is
					# usually near the start, not the end -- a tail-only
					# excerpt would cut exactly the part we need. Keeping a
					# head slice and a tail slice covers both "failed early"
					# and "failed late" cases without logging the whole
					# trace on every single failure.
					if len(stderr_text) > 6000:
						stderr_excerpt = stderr_text[:3000] + "\n...[truncated]...\n" + stderr_text[-3000:]
					else:
						stderr_excerpt = stderr_text
					log(f"yt-dlp exited with code {return_code} for '{title}': {stderr_excerpt}")
					retry_count = item.get("_multipart_retry_count", 0)
					is_bot_check = _looks_like_bot_check(stderr_text)
					is_retryable_error = _looks_like_downloader_error(stderr_text) and not is_bot_check
					aria2c_itself_failed = "aria2c" in stderr_text.lower()
					cookie_extract_failed = _looks_like_cookie_extract_failure(stderr_text) and "--cookies-from-browser" in item["cmd"]
					if cookie_extract_failed:
						# The browser locks its cookie database while it is
						# running; retry once without browser cookies so the
						# download does not fail outright.
						log(f"Browser cookie extraction failed for '{title}', retrying without browser cookies")
						_browserCookieState["failedAt"] = time.time()
						item["cmd"] = _strip_browser_cookies(item["cmd"])
						updateDownloadStatusInQueue(download_id, "queued")
						_download_queue.put(item)
					elif is_multipart_download and retry_count < 2 and is_retryable_error:
						if aria2c_itself_failed and retry_count >= 1:
							fallback_connections = max(1, item.get("requested_connections") or 4)
							item["cmd"] = _fallback_to_native_downloader(item["cmd"], fallback_connections)
							item["is_multipart"] = False
						else:
							original_connections = item.get("requested_connections") or 4
							reduced_connections = max(1, original_connections // 2)
							item["requested_connections"] = reduced_connections
							item["is_multipart"] = True
						item["_multipart_retry_count"] = retry_count + 1
						time.sleep(2)
						updateDownloadStatusInQueue(download_id, "queued")
						_download_queue.put(item)
					elif (not is_multipart_download) and retry_count < 2 and is_retryable_error:
						item["_multipart_retry_count"] = retry_count + 1
						time.sleep(3)
						updateDownloadStatusInQueue(download_id, "queued")
						_download_queue.put(item)
					else:
						PlayFailBeep()
						premiere_match = re.search(r'Premieres? in ([^\n\r]+)', stderr_text)
						live_match = re.search(r'This live event will begin in ([^\n\r]+)', stderr_text)
						is_forbidden = "http error 403" in stderr_text.lower()
						is_extractor_unavailable = _looks_like_extractor_unavailable_error(stderr_text)
						is_missing_js_runtime = _looks_like_missing_js_runtime(stderr_text)
						if premiere_match:
							core.callLater(0, ui.message, _("This video hasn't premiered yet. It starts in {time}.").format(time=premiere_match.group(1).strip()))
						elif live_match:
							core.callLater(0, ui.message, _("This livestream hasn't started yet. It starts in {time}.").format(time=live_match.group(1).strip()))
						elif is_bot_check:
							if "--cookies" in item["cmd"] or "--cookies-from-browser" in item["cmd"]:
								log(f"YouTube bot check for '{title}' even with cookies in the command; the cookies may be expired")
								core.callLater(0, ui.message, _("Download failed: YouTube still asks to confirm you are not a bot. Your cookies may have expired. Export them again in the Anti-blocking settings."))
							else:
								log(f"YouTube bot check for '{title}' and no cookies were available in the command")
								core.callLater(0, ui.message, _("Download failed: YouTube asks to confirm you are not a bot. Set a cookies file in the Anti-blocking settings. If you use Chrome, close it first or export the cookies from Firefox."))
						elif is_forbidden:
							core.callLater(0, ui.message, _("Download failed: YouTube blocked this request. Try exporting cookies from your browser in the Anti-blocking settings."))
						elif is_extractor_unavailable and is_missing_js_runtime:
							if os.path.exists(DenoEXE):
								# The --js-runtimes flag was included in the
								# command (DenoEXE exists) but yt-dlp still
								# reported no runtime -- that means the
								# downloaded deno.exe itself isn't working
								# right (corrupted, wrong architecture, or
								# blocked from running), not that it's simply
								# missing. Worth a distinct message so this
								# doesn't get mistaken for the plain
								# not-yet-downloaded case.
								log(f"yt-dlp reported '{title}' as unavailable with no working JS runtime even though deno.exe exists at {DenoEXE} and --js-runtimes was passed; the downloaded binary itself may be broken.")
								core.callLater(0, ui.message, _("Download failed: the downloaded JavaScript runtime isn't working. Try deleting the bin folder in your AbsoluteYoutube config directory so it re-downloads."))
							else:
								log(f"yt-dlp reported '{title}' as unavailable with no JS runtime installed (yt-dlp's own debug output shows 'JS runtimes: none'); yt-dlp has required an external JS runtime for reliable YouTube extraction since version 2025.11.12. deno.exe is being fetched automatically in the background.")
								core.callLater(0, ui.message, _("Download failed: yt-dlp needs a JavaScript runtime, which this add-on is downloading automatically in the background. Please wait a moment and try again."))
						elif is_extractor_unavailable:
							ytdlp_current, ytdlp_latest = _get_cached_yt_dlp_versions()
							if ytdlp_current and ytdlp_latest and ytdlp_current != ytdlp_latest:
								log(f"yt-dlp reported '{title}' as unavailable while running an outdated build (current {ytdlp_current}, latest {ytdlp_latest}); an outdated yt-dlp misreporting valid videos as unavailable is a common cause of this exact message, separate from the video actually being gone.")
								core.callLater(0, ui.message, _("Download failed: this may be because yt-dlp is outdated (current {current}, latest {latest}). Try updating yt-dlp in settings.").format(current=ytdlp_current, latest=ytdlp_latest))
							else:
								core.callLater(0, ui.message, _("Download failed: YouTube reports this video is unavailable"))
						else:
							core.callLater(0, ui.message, _("Download failed"))
						updateDownloadStatusInQueue(download_id, "failed")
						duration = None if is_bot_check else get_video_duration(url)
						add_failed_download(url, title, file_format, duration)
			except subprocess.TimeoutExpired:
				if process:
					_kill_process_tree(process.pid)
					try:
						process.wait(timeout=5)
					except Exception:
						pass
				PlayFailBeep()
				core.callLater(0, ui.message, _("Download failed due to timeout"))
				updateDownloadStatusInQueue(download_id, "failed")
				duration = get_video_duration(url)
				add_failed_download(url, title, file_format, duration)
			except Exception:
				if process:
					_kill_process_tree(process.pid)
					try:
						process.wait(timeout=5)
					except Exception:
						pass
				PlayFailBeep()
				core.callLater(0, ui.message, _("Download failed due to an error"))
				updateDownloadStatusInQueue(download_id, "failed")
			finally:
				if stderrLogPath:
					try:
						os.remove(stderrLogPath)
					except Exception:
						pass
				if progress_stop_event:
					progress_stop_event.set()
				if not is_trimming:
					_cleanup_temp_files(save_path, title, file_format)
				removeCompletedOrFailedDownloadsFromQueue()
				remove_pending_download_by_url(url, file_format)
				with _global_active_lock:
					global _global_active_downloads
					_global_active_downloads -= 1
				core.callLater(0, start_next_pending)
		# Run synchronously on this worker thread rather than handing off to a
		# new detached thread. worker_loop() already dedicates one thread per
		# _num_workers slot and blocks on _download_queue.get() between items,
		# so calling monitor_process() directly here is what makes
		# MaxConcurrentDownloads actually throttle concurrency. Spawning a
		# separate thread let worker_loop immediately grab the next queued
		# item (including fast-retried failures) while the previous
		# download's process was still running, so downloads and retries
		# piled up in parallel regardless of the configured limit -- this is
		# what was driving the CPU/RAM spikes with a large failed-download
		# backlog even though only 1 worker was configured.
		monitor_process()
	except Exception:
		if process:
			process.terminate()
		PlayFailBeep()
		core.callLater(0, ui.message, _("Download failed to start"))
		updateDownloadStatusInQueue(download_id, "failed")
		remove_pending_download_by_url(url, file_format)
		with _global_active_lock:
			_global_active_downloads -= 1

_SRT_TIMING_RE = re.compile(r"^\d{1,2}:\d{2}:\d{2}[,.]\d{3}\s*-->\s*\d{1,2}:\d{2}:\d{2}[,.]\d{3}")
_SUBTITLE_LANGS_RE = re.compile(r"^[A-Za-z0-9_.,*-]{1,60}$")

def _cleanSubtitleLanguages(text):
	cleaned = (text or "").replace(" ", "")
	if _SUBTITLE_LANGS_RE.match(cleaned):
		return cleaned
	return _SETTING_DEFAULTS["SubtitleLanguages"]

def _srtToPlainText(text):
	rows = [row.strip() for row in text.replace("\r\n", "\n").split("\n")]
	lines = []
	for pos, line in enumerate(rows):
		if not line or _SRT_TIMING_RE.match(line):
			continue
		nextRow = next((r for r in rows[pos + 1:] if r), "")
		if line.isdigit() and _SRT_TIMING_RE.match(nextRow):
			continue
		line = re.sub(r"<[^>]+>", "", line)
		line = re.sub(r"\{\\[^}]*\}", "", line)
		line = line.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
		line = line.replace("&quot;", '"').replace("&#39;", "'").replace("&nbsp;", " ").strip()
		if line and not (lines and lines[-1] == line):
			lines.append(line)
	return "\n".join(lines)

def _convertSidecarFolder(folder, sourceExt, transform, newerThan=None):
	if not os.path.isdir(folder):
		return 0
	converted = 0
	for name in os.listdir(folder):
		if not name.lower().endswith(sourceExt):
			continue
		sourcePath = os.path.join(folder, name)
		try:
			if newerThan is not None and os.path.getmtime(sourcePath) < newerThan:
				continue
			with open(sourcePath, "r", encoding="utf-8", errors="replace") as sourceFile:
				text = transform(sourceFile.read())
			targetPath = os.path.splitext(sourcePath)[0] + ".txt"
			with open(targetPath, "w", encoding="utf-8") as targetFile:
				targetFile.write(text)
			os.remove(sourcePath)
			converted += 1
		except (OSError, ValueError) as e:
			log(f"Could not convert {name} to a text file: {e}")
	return converted

def _logAvailableSubtitles(url):
	cmd = [YouTubeEXE, "--list-subs", "--skip-download", "--no-playlist"] + js_runtime_args() + [url]
	try:
		result = subprocess.run(
			cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
			creationflags=subprocess.CREATE_NO_WINDOW, timeout=90,
		)
	except (OSError, subprocess.SubprocessError) as e:
		log(f"Subtitle language check failed: {e}")
		return
	kept = []
	for line in result.stdout.split("\n"):
		stripped = line.strip()
		if stripped.startswith("[debug]") or not stripped:
			continue
		if stripped.startswith(("[info]", "Language")) or stripped.split(" ")[0].lower().startswith(("th", "en")):
			kept.append(stripped[:200])
	log("Available subtitles for this video (th and en only): " + " | ".join(kept[:40]) if kept else "No subtitle languages reported for this video")

def _finalizeSidecars(cmd, startedAt=None):
	template = ""
	for pos, part in enumerate(cmd[:-1]):
		if part == "-o" and not cmd[pos + 1].startswith(("description:", "subtitle:")):
			template = cmd[pos + 1]
	baseDir = os.path.dirname(template)
	if not baseDir:
		return
	# The typed -o templates put these files in their own subfolders. Files that
	# ended up directly beside the media are also picked up, but only when they
	# were written during this download, so unrelated files are never touched.
	if "--write-description" in cmd:
		count = _convertSidecarFolder(os.path.join(baseDir, "Descriptions"), ".description", lambda text: text.strip() + "\n")
		count += _convertSidecarFolder(baseDir, ".description", lambda text: text.strip() + "\n", startedAt)
		log(f"Description files converted to text: {count}")
	if "--write-subs" in cmd:
		count = _convertSidecarFolder(os.path.join(baseDir, "Subtitles"), ".srt", _srtToPlainText)
		count += _convertSidecarFolder(baseDir, ".srt", _srtToPlainText, startedAt)
		log(f"Subtitle files converted to text: {count}")

def build_ytdlp_command(targetUrl, savePath, mpFormat, isPlaylist=False, title=None, startSeconds=None):
	# Single source of truth for yt-dlp command construction. convertToMP()
	# below and the Download Fail Manager's retry path (downloadFail.py)
	# both call this now instead of each building their own command --
	# downloadFail.py previously built a separate, stripped-down command
	# with none of the anti-blocking/quality options here (cookies,
	# proxy, geo-bypass, throttle, sleep-interval, sponsorblock,
	# multipart, etc.). Whatever combination of those a video actually
	# needed to succeed the first time is exactly what a retry from the
	# Download Fail Manager was silently missing, so a retry could fail
	# again for the identical reason with no way for the user to tell why.
	#
	# The playlist folder name deliberately does NOT use yt-dlp's own
	# "%(playlist)s" template placeholder anymore. That placeholder is
	# resolved by yt-dlp from the real YouTube playlist title, which is
	# not under this add-on's control and can be arbitrarily long (a
	# confirmed real case: an album playlist whose title alone ran to
	# well over 100 characters) -- combined with a per-track filename as
	# well, that regularly pushed the full path past Windows' 260-
	# character MAX_PATH limit, which surfaces as a confusing
	# "No such file or directory" / LockingUnsupportedError from yt-dlp
	# rather than any obvious "path too long" message. Using this add-on's
	# own already-available `title` (the short, display-friendly title
	# already used for the queue/UI/speech) instead, sanitized and capped
	# to a safe length, keeps the folder name predictable and short
	# regardless of how long the real YouTube playlist title is.
	# The title length is capped through the template's own precision field
	# instead of --trim-filenames: that option measured the whole output
	# path, so a long save path or playlist folder left only a few
	# characters for the title and cut it mid-word.
	if isPlaylist:
		safe_playlist_folder = _playlistFolderName(title)
		directoryLength = len(savePath) + 1 + max(len(safe_playlist_folder), PLAYLIST_FOLDER_MAX_LENGTH)
		numberPrefix = "%(playlist_index)02d " if getINI("PlaylistNumbering") else ""
	else:
		directoryLength = len(savePath)
		numberPrefix = ""
	maxTitleLength = max(40, min(200, 240 - directoryLength - 10))
	clipSuffix = "" if startSeconds is None else " from " + formatClockTime(startSeconds, "-")
	fileNameTemplate = f"{numberPrefix}%(title).{maxTitleLength - len(clipSuffix)}s{clipSuffix}.%(ext)s"
	if isPlaylist:
		output_template = os.path.join(savePath, safe_playlist_folder, fileNameTemplate)
	else:
		output_template = os.path.join(savePath, fileNameTemplate)
	use_multipart = getINI("UseMultiPart") and os.path.exists(Aria2cEXE) and startSeconds is None
	connections = getINI("MultiPartConnections")
	base_cmd = [
		YouTubeEXE, "--yes-playlist" if isPlaylist else "--no-playlist",
		# --windows-filenames replaces characters yt-dlp's default
		# sanitizing would otherwise let through but that Windows itself
		# rejects (trailing dots/spaces, reserved device names like CON/
		# PRN, control characters) -- safe unconditionally since this
		# add-on only ever targets Windows (see Section 0/2.1).
		"--windows-filenames",
		# --no-warnings was dropped deliberately: with it present, yt-dlp's
		# WARNING-level messages (e.g. "YouTube is forcing SABR streaming
		# for this client" / "Some <client> https formats have been
		# skipped") never reach stderr at all, so the stderr this add-on
		# captures and logs on failure only ever showed the final generic
		# "This video is not available" with none of the detail that would
		# explain it. --quiet on its own already keeps normal progress
		# output out of the way; it doesn't suppress warnings/errors, so
		# this only adds diagnostic detail to the next log.txt, it doesn't
		# change what the user hears.
		"--ignore-errors", "--quiet", "--no-check-certificate",
		# --verbose added deliberately for the same reason --no-warnings was
		# dropped above: every failure captured in log.txt so far shows
		# only the single final "This video is not available" line with
		# nothing before it, meaning the failure is happening before yt-dlp
		# even reaches format selection (where the earlier SABR/warning
		# theory would have applied) -- there's nothing left to diagnose
		# without seeing yt-dlp's own step-by-step trace (which player
		# client it tried, whether cookies loaded, what the actual HTTP
		# response was). --verbose writes this to stderr alongside
		# everything else already captured here; it does not change
		# anything the user hears, since this add-on never reads process
		# output aloud -- only the bounded excerpt logged on failure grows.
		"--verbose",
		# The extractor-args player_client override that used to sit here
		# is gone for good -- two rounds of --verbose evidence showed
		# excluding specific clients only ever made things worse (down to
		# "No player clients have been requested" when both guessed-bad
		# clients were excluded at once). The actual, confirmed cause,
		# straight from yt-dlp's own WARNING text in that same trace: "No
		# supported JavaScript runtime could be found... YouTube extraction
		# without a JS runtime has been deprecated." No player_client
		# juggling fixes a missing JS runtime; only a JS runtime does.
		"--fragment-retries", str(getINI("FragmentRetries")),
		"--retries", str(getINI("RetryCount"))
	]
	# --js-runtimes deno:<path> is yt-dlp's own documented flag for this --
	# its exact name and RUNTIME[:PATH] syntax come directly from the
	# WARNING message yt-dlp itself prints when no runtime is configured,
	# not a guess. js_runtime_args() (shared with the metadata-only probes
	# below) omits this entirely if deno.exe hasn't finished downloading
	# yet, in which case yt-dlp just falls back to its no-runtime behavior
	# exactly as before -- never worse than the pre-Deno baseline.
	base_cmd.extend(js_runtime_args())
	base_cmd.extend(buildCookieArgs())
	if getINI("UseCustomUserAgent") and getINI("CustomUserAgent"):
		base_cmd.extend(["--user-agent", getINI("CustomUserAgent")])
	if getINI("UseProxy") and getINI("ProxyURL"):
		base_cmd.extend(["--proxy", getINI("ProxyURL")])
	# --geo-bypass/--geo-bypass-country/--geo-bypass-ip were removed here.
	# yt-dlp's own documentation confirms these only spoof an
	# X-Forwarded-For header, and YouTube does not trust that header for
	# geo decisions -- connecting IP is all that matters. Since this
	# add-on only ever targets YouTube, the flags were a pure no-op on
	# every single download, kept sending them (and a "Geo bypass"
	# checkbox defaulting to on in Settings) was actively misleading: a
	# user could reasonably believe it was helping with region-restricted
	# videos when it never did anything at all.
	if getINI("ForceIpv4"): base_cmd.append("--force-ipv4")
	if getINI("ForceIpv6"): base_cmd.append("--force-ipv6")
	if getINI("ThrottleRate") > 0:
		base_cmd.extend(["--limit-rate", f"{getINI('ThrottleRate')}K"])
	if getINI("SleepBetweenRequests") > 0:
		base_cmd.extend(["--sleep-interval", str(getINI("SleepBetweenRequests"))])
	if getINI("UseSponsorBlock"):
		base_cmd.extend(["--sponsorblock-api", "https://sponsor.ajay.app", "--sponsorblock-mark", getINI("SponsorBlockCategories")])
	if getINI("AbortOnError"): base_cmd.append("--abort-on-error")
	if getINI("SkipUnavailableFragments"): base_cmd.append("--skip-unavailable-fragments")
	if getINI("MarkWatched"): base_cmd.append("--mark-watched")
	if not isPlaylist:
		# Backstop: a link that still resolves to several entries must never
		# download more than the first one while playlist mode is off.
		base_cmd.extend(["--playlist-items", "1"])
	sidecarDir = os.path.dirname(output_template)
	if getINI("SaveDescriptionText"):
		base_cmd.extend(["--write-description", "-o", "description:" + os.path.join(sidecarDir, "Descriptions", fileNameTemplate)])
	if getINI("SaveSubtitleText"):
		base_cmd.extend([
			"--sleep-subtitles", "2", "--write-subs", "--write-auto-subs", "--sub-langs", _cleanSubtitleLanguages(getINI("SubtitleLanguages")),
			"--convert-subs", "srt", "-o", "subtitle:" + os.path.join(sidecarDir, "Subtitles", fileNameTemplate),
		])
	if startSeconds is not None:
		base_cmd.extend(["--download-sections", "*" + formatClockTime(startSeconds) + "-inf"])
	safe_connections = min(connections, 16)
	if mpFormat == "mp3":
		cmd = base_cmd + [
			"-x", "--audio-format", "mp3",
			"--audio-quality", str(getINI("MP3Quality")),
			"--ffmpeg-location", ConverterEXE,
			"-o", output_template, targetUrl
		]
		if use_multipart:
			aria2_args = f"-x{safe_connections} -j{safe_connections} -s{safe_connections} -k1M --disk-cache=32M --file-allocation=none --allow-overwrite=true --max-tries=3 --retry-wait=5 --quiet --console-log-level=error"
			cmd.extend(["--external-downloader", Aria2cEXE, "--external-downloader-args", f"aria2c:{aria2_args}"])
	elif mpFormat == "wav":
		cmd = base_cmd + [
			"-x", "--audio-format", "wav",
			"--audio-quality", "0",
			"--ffmpeg-location", ConverterEXE,
			"-o", output_template, targetUrl
		]
		if use_multipart:
			aria2_args = f"-x{safe_connections} -j{safe_connections} -s{safe_connections} -k1M --disk-cache=32M --file-allocation=none --allow-overwrite=true --max-tries=3 --retry-wait=5 --quiet --console-log-level=error"
			cmd.extend(["--external-downloader", Aria2cEXE, "--external-downloader-args", f"aria2c:{aria2_args}"])
	else:
		cmd = base_cmd + [
			"-f", "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b",
			# Joined straight into mp4 when video and audio come separately;
			# --remux-video then only acts on a single-file result that is not mp4.
			"--merge-output-format", "mp4",
			"--remux-video", "mp4",
			"--ffmpeg-location", ConverterEXE,
			"-o", output_template, targetUrl
		]
		if use_multipart:
			aria2_args = f"-x{safe_connections} -j{safe_connections} -s{safe_connections} -k1M --disk-cache=32M --file-allocation=none --allow-overwrite=true --max-tries=3 --retry-wait=5 --quiet --console-log-level=error"
			cmd.extend(["--external-downloader", Aria2cEXE, "--external-downloader-args", f"aria2c:{aria2_args}"])
		else:
			cmd.extend(["--concurrent-fragments", str(safe_connections)])
	return cmd, use_multipart, safe_connections

def _looksLikeCollectionUrl(url):
	parsed = urllib.parse.urlparse(url or "")
	if "youtube.com" not in parsed.netloc.lower():
		return False
	path = parsed.path.lower().rstrip("/")
	if path.startswith("/watch"):
		return "v" not in urllib.parse.parse_qs(parsed.query)
	if path.startswith(("/shorts/", "/live/", "/embed/", "/v/")):
		return False
	return path.startswith(("/@", "/channel/", "/c/", "/user/", "/playlist", "/results", "/feed", "/hashtag/"))

def convertToMP(mpFormat, savePath, isPlaylist=False, url=None, title=None):
	if not createFolder(savePath):
		return
	if os.path.isdir(savePath):
		repairIncompleteFiles(savePath)
	current_url = url or getCurrentDocumentURL()
	link_url = getLinkURL()
	if not current_url:
		current_url = link_url
	if not current_url:
		core.callLater(0, ui.message, _("URL not found"))
		return
	is_youtube_url_flag = any(y in current_url.lower() for y in [".youtube.", "youtu.be", "youtube.com"])
	if is_youtube_url_flag and not isPlaylist and _looksLikeCollectionUrl(current_url):
		PlayFailBeep()
		return
	if is_youtube_url_flag:
		current_url = clean_youtube_url(current_url, isPlaylist)
		video_title = title if title else getWebSiteTitle()
		sanitized_title = validFilename(video_title)
		if not isPlaylist:
			if checkFileExists(savePath, sanitized_title, mpFormat):
				if mpFormat in ["mp3", "wav"] and os.path.exists(os.path.join(savePath, f"{sanitized_title}.mp4")):
					pass
				else:
					core.callLater(0, ui.message, _("File exists"))
					return
		if not isPlaylist:
			try:
				parsed = urllib.parse.urlparse(current_url)
				query_params = urllib.parse.parse_qs(parsed.query)
				if 'list' in query_params: del query_params['list']
				if 'index' in query_params: del query_params['index']
				new_query = urllib.parse.urlencode(query_params, doseq=True)
				current_url = urllib.parse.urlunparse((
					parsed.scheme, parsed.netloc, parsed.path,
					parsed.params, new_query, parsed.fragment
				))
			except Exception:
				core.callLater(0, ui.message, _("Error processing URL"))
				return
		if not os.path.exists(YouTubeEXE):
			core.callLater(0, ui.message, _("yt-dlp.exe missing"))
			return
		# Start beep now lives solely in run_download() -- see the comment
		# there. It fires once, uniformly, for every item pulled off the
		# queue regardless of whether it got there from here, from a
		# resumed-after-restart download, or from an internal retry, none
		# of which go through this function again. Beeping here too was
		# firing twice in quick succession for the common case (this
		# function queues the item, then worker_loop picks it up and
		# beeps again within milliseconds).
		cmd, use_multipart, safe_connections = build_ytdlp_command(current_url, savePath, mpFormat, isPlaylist, sanitized_title)
		download_obj = {
			"url": current_url, "title": sanitized_title, "format": mpFormat,
			"path": savePath, "cmd": cmd, "is_playlist": isPlaylist,
			"is_multipart": use_multipart, "requested_connections": safe_connections
		}
		addDownloadToQueue(download_obj)
		_download_queue.put(download_obj)
	else:
		ext = getMultimediaURLExtension().lstrip(".")
		if ext and isValidMultimediaExtension(ext):
			if not os.path.exists(ConverterEXE):
				core.callLater(0, ui.message, _("Error: ffmpeg.exe not found."))
				return
			multimediaLinkURL = getLinkURL()
			linkName = getLinkName()
			if checkFileExists(savePath, linkName, mpFormat):
				core.callLater(0, ui.message, _("File already exists. Skipping download."))
				return
			if not multimediaLinkURL:
				core.callLater(0, ui.message, _("No valid multimedia link found."))
				return
			multimediaLinkName = os.path.join(savePath, validFilename(linkName) + "." + mpFormat)
			if mpFormat == "mp3":
				cmd = [
					ConverterEXE, "-i", multimediaLinkURL,
					"-c:a", "libmp3lame", "-b:a", f"{getINI('MP3Quality')}k",
					"-map", "0:a", "-y", "-loglevel", "quiet", multimediaLinkName
				]
			elif mpFormat == "wav":
				cmd = [
					ConverterEXE, "-i", multimediaLinkURL,
					"-c:a", "pcm_s16le",
					"-map", "0:a", "-y", "-loglevel", "quiet", multimediaLinkName
				]
			else:
				cmd = [
					ConverterEXE, "-i", multimediaLinkURL,
					"-c:v", "libx265", "-preset", "fast", "-crf", "23",
					"-c:a", "copy", "-map", "0:v?", "-map", "0:a?",
					"-y", "-loglevel", "quiet", multimediaLinkName
				]
			core.callLater(0, ui.message, _("Adding link as {format} to download queue").format(format=mpFormat.upper()))
			# Same reasoning as the other convertToMP() call site above --
			# run_download() beeps once when worker_loop actually picks
			# this item up, so beeping here too would double up.
			download_obj = {
				"url": multimediaLinkURL, "title": linkName, "format": mpFormat,
				"path": savePath, "cmd": cmd, "is_playlist": False
			}
			addDownloadToQueue(download_obj)
			_download_queue.put(download_obj)
		else:
			core.callLater(0, ui.message, _("Not a YouTube video or valid multimedia link"))

def convertToMPFromTime(mpFormat, savePath, url, title, startSeconds):
	if not createFolder(savePath):
		return
	if not url or not os.path.exists(YouTubeEXE):
		core.callLater(0, ui.message, _("yt-dlp.exe missing"))
		return
	if not os.path.exists(ConverterEXE):
		core.callLater(0, ui.message, _("Error: ffmpeg.exe not found."))
		return
	videoUrl = clean_youtube_url(url, False)
	parsedUrl = urllib.parse.urlparse(videoUrl)
	queryParams = urllib.parse.parse_qs(parsedUrl.query)
	queryParams.pop("list", None)
	queryParams.pop("t", None)
	videoUrl = urllib.parse.urlunparse(parsedUrl._replace(query=urllib.parse.urlencode(queryParams, doseq=True)))
	sanitizedTitle = validFilename(title if title else getWebSiteTitle())
	cmd, useMultipart, requestedConnections = build_ytdlp_command(
		videoUrl, savePath, mpFormat, False, sanitizedTitle, startSeconds
	)
	downloadObj = {
		"url": videoUrl, "title": sanitizedTitle + " from " + formatClockTime(startSeconds, "-"),
		"format": mpFormat, "path": savePath, "cmd": cmd, "is_playlist": False, "trimming": True
	}
	addDownloadToQueue(downloadObj)
	_download_queue.put(downloadObj)

def setSpeed(sp):
	speech.setSpeechOption("rate", sp)
	speech.speak(" ")
