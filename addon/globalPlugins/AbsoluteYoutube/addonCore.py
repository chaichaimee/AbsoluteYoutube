# addonCore.py

import globalPluginHandler
from scriptHandler import script
import ui
import gui
import wx
from gui.settingsDialogs import NVDASettingsDialog
import config
import addonHandler
import os
import time
import datetime
import re
import glob
import uuid
import shutil
import sys
import json
import urllib.request
import subprocess
import threading
import tempfile
import core
import api
import urllib.parse
import controlTypes
import logging

from .utils import (
	getLinkURL, getLinkName, is_youtube_url, is_youtube_video_url,
	is_channel_or_playlist_url, get_focused_youtube_link, remove_playlist_params,
	extract_video_id_from_url, is_youtube_homepage, is_real_playlist_url,
	get_youtube_list_id, has_duration_text, formatClockTime
)
from .channel_core import ChannelPlaylistDialog
from .channel_utils import ensure_channel_dir, warm_video_cache
from . import search
from . import update
from .Download_core import getINI, setINI
from .subtitleWatcher import SubtitleWatcher
from .adSkip import AdSkipper
from .videoTime import SeekTimeReader
from .menu import showAbsoluteYoutubeMenu

addonHandler.initTranslation()

AddOnSummary = _("Absolute YouTube")
AddOnName = "AbsoluteYoutube"

AddOnPath = os.path.dirname(__file__)

sectionName = AddOnName

log = logging.getLogger("AbsoluteYoutube")

YT_DLP_STARTUP_CHECK_INTERVAL_SECONDS = 24 * 60 * 60

class GlobalPlugin(globalPluginHandler.GlobalPlugin):
	scriptCategory = AddOnSummary

	def __init__(self):
		super().__init__()

		self.core_functions = {
			'log': lambda msg: log.info(msg),
		}

		try:
			from .Download_core import (
				initialize_folders,
				resumeInterruptedDownloads,
				convertToMP,
				convertToMPFromTime,
				getCurrentDocumentURL,
				getCurrentAppName,
				DownloadPath,
				setINI,
				PlayWave,
				start_worker_threads,
				shutdown_workers,
				log as core_log,
				check_yt_dlp_update,
				get_yt_dlp_versions,
				download_and_replace_yt_dlp_binary,
				add_failed_download,
				get_failed_downloads,
				remove_failed_download,
				clear_failed_downloads,
				load_failed_downloads,
				save_failed_downloads,
				add_pending_download,
				mark_pending_download_downloading,
				remove_pending_download_by_url,
				get_pending_downloads,
				remove_pending_download_by_index,
				clear_pending_downloads,
				promote_pending_download_to_front,
				promote_pending_downloads_to_front,
				get_pending_file_path,
				is_download_active,
				start_next_pending,
				getINI,
				addDownloadToQueue,
				_download_queue,
				ConverterEXE,
				Aria2cEXE,
				YouTubeEXE,
				js_runtime_args
			)
			self.core_functions.update({
				'initialize_folders': initialize_folders,
				'resumeInterruptedDownloads': resumeInterruptedDownloads,
				'convertToMP': convertToMP,
				'convertToMPFromTime': convertToMPFromTime,
				'getCurrentDocumentURL': getCurrentDocumentURL,
				'getCurrentAppName': getCurrentAppName,
				'DownloadPath': DownloadPath,
				'setINI': setINI,
				'PlayWave': PlayWave,
				'start_worker_threads': start_worker_threads,
				'shutdown_workers': shutdown_workers,
				'check_yt_dlp_update': check_yt_dlp_update,
				'get_yt_dlp_versions': get_yt_dlp_versions,
				'download_and_replace_yt_dlp_binary': download_and_replace_yt_dlp_binary,
				'add_failed_download': add_failed_download,
				'get_failed_downloads': get_failed_downloads,
				'remove_failed_download': remove_failed_download,
				'clear_failed_downloads': clear_failed_downloads,
				'load_failed_downloads': load_failed_downloads,
				'save_failed_downloads': save_failed_downloads,
				'add_pending_download': add_pending_download,
				'mark_pending_download_downloading': mark_pending_download_downloading,
				'remove_pending_download_by_url': remove_pending_download_by_url,
				'get_pending_downloads': get_pending_downloads,
				'remove_pending_download_by_index': remove_pending_download_by_index,
				'clear_pending_downloads': clear_pending_downloads,
				'promote_pending_download_to_front': promote_pending_download_to_front,
				'promote_pending_downloads_to_front': promote_pending_downloads_to_front,
				'get_pending_file_path': get_pending_file_path,
				'is_download_active': is_download_active,
				'start_next_pending': start_next_pending,
				'getINI': getINI,
				'addDownloadToQueue': addDownloadToQueue,
				'_download_queue': _download_queue,
				'ConverterEXE': ConverterEXE,
				'Aria2cEXE': Aria2cEXE,
				'YouTubeEXE': YouTubeEXE,
				'js_runtime_args': js_runtime_args,
			})
		except ImportError as e:
			ui.message(_("Error importing core functions: {str}").format(str=str(e)))
			self.core_functions['log'](f"ImportError in Download_core: {e}")

		if 'get_pending_file_path' not in self.core_functions:
			self.core_functions['log']("CRITICAL: get_pending_file_path missing from core_functions")
			ui.message(_("Add-on initialization failed: missing pending file path function. Please restart NVDA."))
		if 'getINI' not in self.core_functions:
			self.core_functions['log']("CRITICAL: getINI missing from core_functions")

		try:
			self.core_functions['log']("Initializing AbsoluteYoutube plugin")
			# Folder creation, JSON migration, and queue-state loading are
			# real file I/O -- running them synchronously here would happen
			# while NVDA is still constructing global plugins, which is
			# exactly the kind of main-thread stall the watchdog watches
			# for. core.callLater pushes the work to the next core pump
			# cycle instead, after NVDA has finished booting.
			core.callLater(100, self._deferredStartupInit)
			if getINI("AutoUpdateYtDlp"):
				threading.Thread(target=self._auto_update_yt_dlp, daemon=True).start()
			else:
				threading.Thread(target=self._check_for_yt_dlp_update, daemon=True).start()
		except Exception as e:
			ui.message(_("Error initializing AbsoluteYoutube: {str}").format(str=str(e)))
			self.core_functions['log'](f"Error during initialization: {e}")

		self._add_settings_panel()

		try:
			from .Trim import TrimDialog
			self.TrimDialog = TrimDialog
		except ImportError as e:
			self.core_functions['log'](f"Error importing TrimDialog: {e}")
			self.TrimDialog = None

		try:
			from .downloadFail import DownloadFailDialog
			self.DownloadFailDialog = DownloadFailDialog
		except ImportError as e:
			self.core_functions['log'](f"Error importing DownloadFailDialog: {e}")
			self.DownloadFailDialog = None

		self._tap_count = 0
		self._last_tap_time = 0
		self._tap_timer = None
		self._downloadTarget = None
		self._multiTapState = {}
		self.channel_dialog = None
		self.search_dialog = None
		self.playlist_dialog = None
		self.history_dialog = None
		self.download_list_dialog = None
		self._seekReader = None

		self._subtitleWatcher = SubtitleWatcher()
		self._subtitleWatcher.start()

		self._adSkipGestureBound = False
		self._adSkipper = AdSkipper(self._onAdSkipContextChanged)
		self._adSkipper.start()

		update.start()

	def _add_settings_panel(self):
		try:
			from .Youtube_settings import AudioYoutubeDownloadPanel
			if AudioYoutubeDownloadPanel not in NVDASettingsDialog.categoryClasses:
				NVDASettingsDialog.categoryClasses.append(AudioYoutubeDownloadPanel)
				self.core_functions['log']("Settings panel added successfully")
		except Exception as e:
			self.core_functions['log'](f"Failed to add settings panel: {e}")

	def terminate(self):
		update.stop()
		if self._seekReader is not None:
			self._seekReader.cancel()
			self._seekReader = None
		self._subtitleWatcher.stop()
		self._adSkipper.stop()
		for tapState in self._multiTapState.values():
			tapTimer = tapState.get("timer")
			if tapTimer and tapTimer.IsRunning():
				tapTimer.Stop()
		self._multiTapState.clear()
		try:
			from .Youtube_settings import AudioYoutubeDownloadPanel
			if AudioYoutubeDownloadPanel in NVDASettingsDialog.categoryClasses:
				NVDASettingsDialog.categoryClasses.remove(AudioYoutubeDownloadPanel)
		except Exception:
			pass
		try:
			if 'shutdown_workers' in self.core_functions:
				self.core_functions['shutdown_workers']()
		except Exception as e:
			self.core_functions['log'](f"Error during shutdown: {e}")

	def _get_current_download_path(self):
		return getINI("ResultFolder") or self.core_functions.get('DownloadPath', '')

	def _deferredStartupInit(self):
		try:
			if 'initialize_folders' in self.core_functions:
				self.core_functions['initialize_folders']()
			ensure_channel_dir()
			threading.Thread(target=warm_video_cache, daemon=True).start()
			if 'resumeInterruptedDownloads' in self.core_functions:
				self.core_functions['resumeInterruptedDownloads']()
			if 'start_worker_threads' in self.core_functions:
				self.core_functions['start_worker_threads']()
		except Exception as e:
			ui.message(_("Error initializing AbsoluteYoutube: {str}").format(str=str(e)))
			self.core_functions['log'](f"Error during deferred startup init: {e}")

	def _claimStartupUpdateCheck(self):
		nowSeconds = int(time.time())
		secondsSinceLastCheck = nowSeconds - getINI("LastYtDlpCheckTime")
		if 0 <= secondsSinceLastCheck < YT_DLP_STARTUP_CHECK_INTERVAL_SECONDS:
			return False
		setINI("LastYtDlpCheckTime", nowSeconds)
		return True

	def _check_for_yt_dlp_update(self):
		try:
			if 'get_yt_dlp_versions' not in self.core_functions:
				return
			if not self._claimStartupUpdateCheck():
				return
			current_version, latest_version = self.core_functions['get_yt_dlp_versions']()
			if current_version and latest_version and current_version != latest_version:
				wx.CallAfter(ui.message, _("A new version of yt-dlp is available: {latest}. Current: {current}. Please update in settings.").format(
					latest=latest_version, current=current_version
				))
		except Exception as e:
			self.core_functions['log'](f"Error checking yt-dlp update: {e}")

	def _auto_update_yt_dlp(self):
		try:
			if 'get_yt_dlp_versions' not in self.core_functions:
				return
			if not self._claimStartupUpdateCheck():
				return
			current_version, latest_version = self.core_functions['get_yt_dlp_versions']()
			if current_version and latest_version and current_version != latest_version:
				self._download_and_replace_yt_dlp()
		except Exception as e:
			self.core_functions['log'](f"Error during auto-update of yt-dlp: {e}")
			wx.CallAfter(ui.message, _("Error during auto-update of yt-dlp: {str}").format(str=str(e)))

	def _download_and_replace_yt_dlp(self):
		try:
			wx.CallAfter(ui.message, _("Updating yt-dlp..."))
			self.core_functions['download_and_replace_yt_dlp_binary']()
			wx.CallAfter(ui.message, _("yt-dlp updated successfully"))
			self.core_functions['log']("yt-dlp updated successfully")
		except Exception as e:
			wx.CallAfter(ui.message, _("Update failed: {str}").format(str=str(e)))
			self.core_functions['log'](f"Error updating yt-dlp: {e}")

	def _get_page_title(self):
		try:
			title = api.getForegroundObject().name
			unwanted_suffixes = [" - YouTube", "| YouTube", " - Google Chrome", " - Brave", " - Microsoft Edge"]
			for suffix in unwanted_suffixes:
				title = title.replace(suffix, "")
			return title.strip()
		except Exception:
			return None

	def _is_on_youtube_video_page(self):
		doc_url = self.core_functions.get('getCurrentDocumentURL', lambda: None)()
		if doc_url and is_youtube_video_url(doc_url):
			return True
		url, _ = get_focused_youtube_link()
		if url and is_youtube_video_url(url):
			return True
		try:
			obj = api.getFocusObject()
			if obj.role == controlTypes.Role.DOCUMENT:
				acc_value = getattr(obj, 'value', None)
				if acc_value and is_youtube_video_url(acc_value):
					return True
		except Exception:
			pass
		return False

	def _get_url_for_download(self):
		if self.history_dialog and self.history_dialog.IsShown():
			focused = wx.Window.FindFocus()
			if focused and self.history_dialog.IsDescendant(focused):
				info = self.history_dialog.get_selected_download_info()
				if info:
					return info[0], info[1], info[2]

		if self.channel_dialog and self.channel_dialog.IsShown():
			focused = wx.Window.FindFocus()
			if focused and self.channel_dialog.IsDescendant(focused):
				info = self.channel_dialog.get_selected_video_info()
				if info:
					return info[0], info[1], False

		if self.search_dialog and self.search_dialog.IsShown():
			focused = wx.Window.FindFocus()
			if focused and self.search_dialog.IsDescendant(focused):
				info = self.search_dialog.get_selected_video_info()
				if info:
					return info[0], info[1], False

		if self.playlist_dialog and self.playlist_dialog.IsShown():
			focused = wx.Window.FindFocus()
			if focused and self.playlist_dialog.IsDescendant(focused):
				info = self.playlist_dialog.get_selected_video_info()
				if info:
					return info[0], info[1], False

		focused_url, focused_title = get_focused_youtube_link()
		doc_url = self.core_functions.get('getCurrentDocumentURL', lambda: None)()

		playlist_mode_enabled = getINI("PlaylistMode")

		focused_list_id = get_youtube_list_id(focused_url) if focused_url else None
		focused_is_mix = bool(focused_list_id) and focused_list_id.upper().startswith("RD")

		if focused_is_mix:
			# The same "RD" mix list id is used for two different tiles:
			#  - a normal video that also queues a Mix afterwards (its label ends with a duration)
			#  - an actual Mix/Radio collection tile (no duration, since it isn't a single video)
			is_focused_playlist = not has_duration_text(focused_title)
		else:
			is_focused_playlist = focused_url and ('/playlist?' in focused_url or is_real_playlist_url(focused_url))

		is_current_page_playlist = doc_url and ('/playlist?' in doc_url or is_real_playlist_url(doc_url))

		if playlist_mode_enabled and (is_focused_playlist or is_current_page_playlist):
			target_url = doc_url if is_current_page_playlist else focused_url
			page_title = self._get_page_title()
			title = page_title or focused_title or _("Playlist")
			return target_url, title, True

		if focused_url:
			return focused_url, focused_title, False

		if doc_url and is_youtube_url(doc_url):
			page_title = self._get_page_title()
			if page_title:
				return doc_url, page_title, False
			else:
				return doc_url, None, False

		return None, None, False

	def _execute_tap_action(self):
		try:
			pinned = self._downloadTarget
			url, title, is_playlist = pinned if pinned and pinned[0] else self._get_url_for_download()
			if not url:
				self._logUnresolvedTarget()
				wx.CallAfter(ui.message, _("No YouTube URL found"))
				return

			if not is_playlist and is_youtube_homepage(url):
				wx.CallAfter(ui.message, _("Cannot download from YouTube homepage. Please navigate to a video or playlist."))
				return
			if not is_playlist and url in ["https://www.youtube.com/feed/subscriptions", "https://www.youtube.com/feed/trending"]:
				wx.CallAfter(ui.message, _("Cannot download from this YouTube page. Please select a specific video."))
				return

			if self._tap_count == 1:
				chosen_format = "mp3"
			elif self._tap_count == 2:
				chosen_format = "mp4"
			else:
				chosen_format = "wav"

			immediate_mode = getINI("ImmediateDownload")

			final_title = title
			if not final_title:
				final_title = self._get_page_title()
			if not final_title:
				final_title = _("Unknown")

			if immediate_mode:
				active = self.core_functions.get('is_download_active', lambda: False)()
				if not active:
					self.core_functions.get('PlayWave', lambda x: None)('start')
					wx.CallAfter(ui.message, _("Starting download: {format} - {title}").format(format=chosen_format.upper(), title=final_title))
					# Register for visibility in the Download List Manager too,
					# even though this path downloads immediately rather than
					# waiting in the queue -- otherwise it never shows up there
					# at all, including for playlist-mode downloads.
					self.core_functions.get('add_pending_download', lambda *a: False)(url, final_title, chosen_format, is_playlist)
					self.core_functions.get('mark_pending_download_downloading', lambda *a: False)(url, chosen_format)
					self.core_functions['convertToMP'](chosen_format, self._get_current_download_path(), is_playlist, url, final_title)
				else:
					success = self.core_functions.get('add_pending_download', lambda *a: False)(url, final_title, chosen_format, is_playlist)
					if success:
						wx.CallAfter(ui.message, _("Added to download queue: {format} - {title}").format(format=chosen_format.upper(), title=final_title))
					else:
						wx.CallAfter(ui.message, _("Already in download queue"))
			else:
				success = self.core_functions.get('add_pending_download', lambda *a: False)(url, final_title, chosen_format, is_playlist)
				if success:
					wx.CallAfter(ui.message, _("Added to download list: {format} - {title}").format(format=chosen_format.upper(), title=final_title))
				else:
					wx.CallAfter(ui.message, _("Already in download list"))

		except Exception as e:
			self.core_functions['log'](f"Error in tap action: {e}")
		finally:
			self._tap_count = 0
			self._downloadTarget = None

	def _logUnresolvedTarget(self):
		try:
			focusObj = api.getFocusObject()
			navObj = api.getNavigatorObject()
			docUrl = self.core_functions.get('getCurrentDocumentURL', lambda: None)()
			self.core_functions['log'](
				"No download target: focusRole=%s navRole=%s navValue=%r docUrl=%r" % (
					getattr(focusObj, "role", None), getattr(navObj, "role", None),
					getattr(navObj, "value", None), docUrl))
		except Exception as e:
			self.core_functions['log'](f"Could not describe unresolved target: {e}")

	@script(description=_("Download or queue video (single tap MP3, double tap MP4, triple tap WAV)"), gesture="kb:NVDA+y")
	def script_downloadMP3OrMP4OrWAV(self, gesture):
		current_time = time.time()
		if current_time - self._last_tap_time > 0.6:
			self._tap_count = 0
			self._downloadTarget = None
			if self._tap_timer and self._tap_timer.IsRunning():
				self._tap_timer.Stop()
		if self._tap_count == 0:
			self._downloadTarget = self._get_url_for_download()
		self._tap_count += 1
		self._last_tap_time = current_time
		if self._tap_timer and self._tap_timer.IsRunning():
			self._tap_timer.Stop()
		self._tap_timer = wx.CallLater(500, self._execute_tap_action)

	@script(description=_("Open context menu (single tap), open download folder (double tap), open search dialog (triple tap)"), gesture="kb:control+shift+y")
	def script_contextMenuOrOpenFolder(self, gesture):
		current_time = time.time()
		if current_time - self._last_tap_time > 0.6:
			self._tap_count = 0
			if self._tap_timer and self._tap_timer.IsRunning():
				self._tap_timer.Stop()
		self._tap_count += 1
		self._last_tap_time = current_time
		if self._tap_timer and self._tap_timer.IsRunning():
			self._tap_timer.Stop()
		self._tap_timer = wx.CallLater(500, self._execute_context_action)

	def _execute_context_action(self):
		try:
			if self._tap_count == 1:
				self._openContextMenu()
			elif self._tap_count == 2:
				path = self._get_current_download_path()
				if os.path.isdir(path):
					try:
						os.startfile(path)
					except Exception:
						ui.message(_("Error opening folder"))
				else:
					ui.message(_("Invalid download folder"))
			elif self._tap_count >= 3:
				self._open_search_dialog(None)
		except Exception as e:
			self.core_functions['log'](f"Error in context action: {e}")
		finally:
			self._tap_count = 0

	def _registerTap(self, name, handler):
		state = self._multiTapState.setdefault(name, {"count": 0, "last": 0.0, "timer": None})
		now = time.time()
		if now - state["last"] > 0.6:
			state["count"] = 0
		state["count"] += 1
		state["last"] = now
		if state["timer"] and state["timer"].IsRunning():
			state["timer"].Stop()
		state["timer"] = wx.CallLater(500, self._fireTap, name, handler)

	def _fireTap(self, name, handler):
		state = self._multiTapState[name]
		tapCount = state["count"]
		state["count"] = 0
		try:
			handler(tapCount)
		except Exception as e:
			self.core_functions['log'](f"Error in multi-tap action {name}: {e}")

	@script(description=_("Cycle MP3 quality (single tap), toggle download immediately (double tap), toggle playlist mode (triple tap)"), gesture="kb:alt+windows+y")
	def script_qualityImmediatePlaylist(self, gesture):
		self._registerTap("qualityImmediatePlaylist", self._runQualityImmediatePlaylist)

	def _runQualityImmediatePlaylist(self, tapCount):
		if tapCount == 1:
			self.script_cycleMP3Quality(None)
		elif tapCount == 2:
			self.script_toggleImmediateDownload(None)
		else:
			self.script_togglePlaylistMode(None)

	@script(description=_("Current time actions: download MP3 (single tap), MP4 (double tap), WAV (triple tap), copy video URL at current time (four taps)"), gesture="kb:shift+windows+y")
	def script_currentTimeActions(self, gesture):
		self._registerTap("currentTimeActions", self._runCurrentTimeActions)

	def _runCurrentTimeActions(self, tapCount):
		pageUrl = self.core_functions.get('getCurrentDocumentURL', lambda: None)()
		treeInterceptor = getattr(api.getFocusObject(), "treeInterceptor", None)
		if not pageUrl or treeInterceptor is None:
			return
		if not is_youtube_video_url(pageUrl) or "/shorts/" in pageUrl:
			return
		if tapCount >= 4:
			self._copy_url_at_current_time(pageUrl, treeInterceptor)
			return
		formatType = {1: "mp3", 2: "mp4"}.get(tapCount, "wav")
		self._download_from_current_time(formatType, pageUrl, treeInterceptor)

	@script(description=_("Open download list (single tap), download fail manager (double tap), video history report (triple tap)"), gesture="kb:NVDA+control+y")
	def script_openManagers(self, gesture):
		self._registerTap("openManagers", self._runOpenManagers)

	def _runOpenManagers(self, tapCount):
		if tapCount == 1:
			self._open_download_list_dialog(None)
		elif tapCount == 2:
			self._open_download_fail_dialog(None)
		else:
			self._open_history_dialog(None)

	def _onAdSkipContextChanged(self, isActive):
		# Z is only taken while a browser shows a YouTube page, so typing
		# elsewhere never goes through this add-on.
		if isActive == self._adSkipGestureBound:
			return
		if isActive:
			self.bindGesture("kb:z", "skipYoutubeAd")
			self._adSkipGestureBound = True
			return
		self._adSkipGestureBound = False
		try:
			self.removeGestureBinding("kb:z")
		except LookupError as e:
			self.core_functions['log'](f"Skip shortcut was already unbound: {e}")

	def event_gainFocus(self, obj, nextHandler):
		try:
			self._adSkipper.noteFocusedDocument(obj)
		finally:
			nextHandler()

	@script(description=_("Skip the YouTube ad that is playing (Z by default on YouTube pages)"))
	def script_skipYoutubeAd(self, gesture):
		if not self._adSkipper.handleShortcut():
			gesture.send()

	@script(description=_("Toggle download immediately"))
	def script_toggleImmediateDownload(self, gesture):
		current_mode = getINI("ImmediateDownload")
		new_mode = not current_mode
		setINI("ImmediateDownload", new_mode)
		if new_mode:
			ui.message(_("Immediate download mode enabled"))
		else:
			ui.message(_("Immediate download mode disabled"))

	def _open_channel_by_url(self, url):
		if not url:
			ui.message(_("Invalid channel URL"))
			return
		def show_dialog():
			try:
				gui.mainFrame.prePopup()
				dlg = ChannelPlaylistDialog(gui.mainFrame, url, self)
				self.channel_dialog = dlg
				dlg.ShowModal()
				self.channel_dialog = None
				gui.mainFrame.postPopup()
			except Exception as e:
				self.core_functions['log'](f"Error opening channel dialog: {e}")
				ui.message(_("Error opening channel dialog"))
		wx.CallAfter(show_dialog)

	def _create_short_youtube_url(self, full_url):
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
		except Exception as e:
			self.core_functions['log'](f"Error creating short URL: {e}")
			return None

	def _open_download_list_dialog(self, menuInstance):
		if menuInstance:
			menuInstance.Close()
		try:
			from .download_list import DownloadListDialog
			def show_dialog():
				try:
					gui.mainFrame.prePopup()
					dlg = DownloadListDialog(gui.mainFrame, self.core_functions)
					self.download_list_dialog = dlg
					dlg.ShowModal()
					self.download_list_dialog = None
					gui.mainFrame.postPopup()
				except Exception as e:
					ui.message(_("Error opening download list dialog: {str}").format(str=str(e)))
					self.core_functions['log'](f"Error in download list dialog: {e}")
			wx.CallAfter(show_dialog)
		except ImportError as e:
			self.core_functions['log'](f"Error importing download_list: {e}")
			ui.message(_("Error: Download list module not available"))

	def _buildMenuItemsForFrame(self):
		url_for_copy, title_for_copy, is_link = self._get_url_for_download()
		is_on_video_page = self._is_on_youtube_video_page()

		menu_items = []

		if url_for_copy and is_youtube_url(url_for_copy):
			menu_items.append((_("Copy video Shorten URL"), lambda: self._copy_specific_short_url(url_for_copy)))

		pageUrl = self.core_functions.get('getCurrentDocumentURL', lambda: None)()
		pageTreeInt = getattr(api.getFocusObject(), "treeInterceptor", None)
		if pageUrl and pageTreeInt is not None and is_youtube_video_url(pageUrl) and "/shorts/" not in pageUrl:
			menu_items.append((
				_("Copy video URL at current time"),
				lambda: self._copy_url_at_current_time(pageUrl, pageTreeInt)
			))

		menu_items.append((_("Download list manager"), lambda: self._open_download_list_dialog(None)))

		failed_downloads = self.core_functions.get('load_failed_downloads', lambda: [])()
		if failed_downloads:
			menu_items.append((_("Download fail manager"), lambda: self._open_download_fail_dialog(None)))
		else:
			menu_items.append((_("Download fail manager (no failed)"), lambda: self._open_download_fail_dialog(None)))

		menu_items.append((_("Video History Report"), lambda: self._open_history_dialog(None)))

		menu_items.append((_("Favorite channel"), lambda: self._open_channel_playlist_dialog(None)))

		if is_on_video_page:
			menu_items.append((_("Snapshot"), lambda: self._capture_snapshot()))
			menu_items.append((_("Trim setting"), lambda: self._open_trim_dialog()))

		menu_items.append((_("Search Youtube"), lambda: self._open_search_dialog(None)))

		menu_items.append((_("Absolute YouTube setting"), lambda: self._open_youtube_settings(None)))

		return menu_items

	def _openContextMenu(self):
		def showMenu():
			try:
				frame = wx.Frame(gui.mainFrame, -1, "", pos=(0,0), size=(0,0))
				frame.Show()
				frame.Raise()
				menu = wx.Menu()
				for label, callback in self._buildMenuItemsForFrame():
					menu_item = menu.Append(wx.ID_ANY, label)
					menu.Bind(wx.EVT_MENU, lambda evt, cb=callback: core.callLater(0, cb), menu_item)
				frame.PopupMenu(menu)
				menu.Destroy()
				frame.Destroy()
			except Exception as e:
				self.core_functions['log'](f"Error in context menu: {e}")
				ui.message(_("Error displaying context menu"))
		wx.CallAfter(showMenu)

	def _copy_specific_short_url(self, url):
		if not url:
			ui.message(_("No YouTube URL found"))
			return
		if not is_youtube_url(url):
			ui.message(_("Not a YouTube URL"))
			return
		short_url = self._create_short_youtube_url(url)
		if short_url:
			api.copyToClip(short_url)
			ui.message(_("Short URL copied to clipboard"))
		else:
			ui.message(_("Could not create shortened URL"))

	def _readVideoTime(self, treeInterceptor, onSeconds):
		if self._seekReader is not None:
			self._seekReader.cancel()

		def onTimeRead(seconds):
			self._seekReader = None
			if seconds is None:
				ui.message(_("Could not read the current video time"))
				return
			onSeconds(seconds)

		self._seekReader = SeekTimeReader(treeInterceptor, onTimeRead)
		self._seekReader.start()

	def _copy_url_at_current_time(self, pageUrl, treeInterceptor):
		baseUrl = self._create_short_youtube_url(pageUrl)
		if not baseUrl:
			ui.message(_("Could not create shortened URL"))
			return

		def copyTimedUrl(seconds):
			separator = "&" if "?" in baseUrl else "?"
			api.copyToClip(f"{baseUrl}{separator}t={seconds}")
			ui.message(_("Video URL at the current time copied to clipboard"))

		self._readVideoTime(treeInterceptor, copyTimedUrl)

	def _download_from_current_time(self, formatType, pageUrl, treeInterceptor):
		def startDownload(seconds):
			ui.message(_("Starting download from {time}: {format}").format(
				time=formatClockTime(seconds), format=formatType.upper()
			))
			self.core_functions['convertToMPFromTime'](
				formatType, self._get_current_download_path(), pageUrl, self._get_page_title(), seconds
			)

		self._readVideoTime(treeInterceptor, startDownload)

	def _open_download_fail_dialog(self, menuInstance):
		if menuInstance:
			menuInstance.Close()
		failed_downloads = self.core_functions.get('load_failed_downloads', lambda: [])()
		if not failed_downloads:
			ui.message(_("No failed downloads"))
			return
		try:
			if not self.DownloadFailDialog:
				ui.message(_("Error: DownloadFail module not available"))
				return
			def show_dialog():
				try:
					gui.mainFrame.prePopup()
					dlg = self.DownloadFailDialog(gui.mainFrame)
					dlg.ShowModal()
					dlg.Destroy()
					gui.mainFrame.postPopup()
				except Exception as e:
					ui.message(_("Error opening download fail dialog: {str}").format(str=str(e)))
					self.core_functions['log'](f"Error in download fail dialog: {e}")
			wx.CallAfter(show_dialog)
		except Exception as e:
			ui.message(_("Error opening download fail dialog: {str}").format(str=str(e)))
			self.core_functions['log'](f"Error opening download fail dialog: {e}")

	def _open_history_dialog(self, menuInstance):
		if menuInstance:
			menuInstance.Close()
		try:
			from .Download_core import load_video_history
			from .video_history import VideoHistoryDialog
		except ImportError as e:
			self.core_functions['log'](f"Error importing video history: {e}")
			ui.message(_("Error: Video history module not available"))
			return
		if not load_video_history():
			ui.message(_("No video history yet"))
			return
		def show_dialog():
			gui.mainFrame.prePopup()
			try:
				dlg = VideoHistoryDialog(gui.mainFrame)
				self.history_dialog = dlg
				dlg.ShowModal()
				dlg.Destroy()
			except Exception as e:
				ui.message(_("Error opening video history: {str}").format(str=str(e)))
				self.core_functions['log'](f"Error in video history dialog: {e}")
			finally:
				self.history_dialog = None
				gui.mainFrame.postPopup()
		wx.CallAfter(show_dialog)

	def _open_channel_playlist_dialog(self, menuInstance):
		if menuInstance:
			menuInstance.Close()
		doc_url = self.core_functions.get('getCurrentDocumentURL', lambda: None)()
		link_url = getLinkURL()
		if doc_url and is_channel_or_playlist_url(doc_url):
			url = doc_url.split('?')[0]
			self._show_channel_dialog(url)
		elif link_url and is_youtube_video_url(link_url):
			self._show_channel_dialog(None)
		else:
			self._show_channel_dialog(None)

	def _capture_snapshot(self):
		url = self.core_functions.get('getCurrentDocumentURL', lambda: None)()
		if not url or not is_youtube_video_url(url):
			ui.message(_("You must be on a YouTube page to use this feature"))
			return
		try:
			from .Snapshot import capture_snapshot
			path = self._get_current_download_path()
			capture_snapshot(url, path)
		except ImportError as e:
			self.core_functions['log'](f"Error importing Snapshot: {e}")
			ui.message(_("Error: Snapshot module not available"))

	def _open_trim_dialog(self):
		url = self.core_functions.get('getCurrentDocumentURL', lambda: None)()
		if not url or not is_youtube_video_url(url):
			ui.message(_("You must be on a YouTube page to use this feature"))
			return
		self.core_functions['log']("Attempting to open Trim dialog")
		if not self.TrimDialog:
			ui.message(_("Error: Trim module not available"))
			self.core_functions['log']("TrimDialog not initialized")
			return
		def show_dialog():
			try:
				gui.mainFrame.prePopup()
				dlg = self.TrimDialog(gui.mainFrame, url)
				dlg.ShowModal()
				dlg.Destroy()
				gui.mainFrame.postPopup()
			except Exception as e:
				ui.message(_("Error opening trim dialog: {str}").format(str=str(e)))
				self.core_functions['log'](f"Error in trim dialog: {e}")
		wx.CallAfter(show_dialog)

	def _open_search_dialog(self, menuInstance):
		if menuInstance:
			menuInstance.Close()
		try:
			from .search import SearchDialog
			def show_dialog():
				try:
					gui.mainFrame.prePopup()
					dlg = SearchDialog(gui.mainFrame, self)
					self.search_dialog = dlg
					dlg.ShowModal()
					self.search_dialog = None
					dlg.Destroy()
					gui.mainFrame.postPopup()
				except Exception as e:
					ui.message(_("Error opening search dialog: {str}").format(str=str(e)))
					self.core_functions['log'](f"Error in search dialog: {e}")
			wx.CallAfter(show_dialog)
		except ImportError as e:
			self.core_functions['log'](f"Error importing search module: {e}")
			ui.message(_("Error: Search module not available"))

	def _open_youtube_settings(self, menuInstance):
		if menuInstance:
			menuInstance.Close()
		try:
			from .Youtube_settings import AudioYoutubeDownloadPanel
			self.core_functions['log']("Opening settings dialog for Absolute YouTube")
			wx.CallAfter(gui.mainFrame.popupSettingsDialog, NVDASettingsDialog, AudioYoutubeDownloadPanel)
		except ImportError as e:
			ui.message(_("Error importing settings panel: {str}").format(str=str(e)))
			self.core_functions['log'](f"Error importing AudioYoutubeDownloadPanel: {e}")
		except Exception as e:
			ui.message(_("Error opening settings dialog: {str}").format(str=str(e)))
			self.core_functions['log'](f"Error opening settings: {e}")

	def _get_channel_url_from_video(self, video_url):
		try:
			youtube_exe = self.core_functions.get('YouTubeEXE')
			if not youtube_exe or not os.path.exists(youtube_exe):
				self.core_functions['log']("Cannot extract channel URL: yt-dlp.exe path unavailable")
				return None
			cmd = [youtube_exe, "--print", "channel_url", "--no-playlist"] + self.core_functions.get('js_runtime_args', lambda: [])() + [video_url]
			process = subprocess.run(
				cmd,
				capture_output=True,
				text=True,
				timeout=30,
				creationflags=subprocess.CREATE_NO_WINDOW
			)
			if process.returncode == 0:
				channel_url = process.stdout.strip()
				if channel_url:
					return channel_url
		except Exception as e:
			self.core_functions['log'](f"Error extracting channel URL from video: {e}")
		return None

	def _open_channel_from_video(self, video_url):
		def worker():
			channel_url = self._get_channel_url_from_video(video_url)
			wx.CallAfter(self._show_channel_dialog, channel_url)
		threading.Thread(target=worker, daemon=True).start()
		ui.message(_("Fetching channel information..."))

	def _show_channel_dialog(self, url=None):
		def show_dialog():
			try:
				gui.mainFrame.prePopup()
				dlg = ChannelPlaylistDialog(gui.mainFrame, url, self)
				self.channel_dialog = dlg
				dlg.ShowModal()
				self.channel_dialog = None
				gui.mainFrame.postPopup()
			except Exception as e:
				self.core_functions['log'](f"Error in channel/playlist dialog: {e}")
				ui.message(_("Error opening channel/playlist list: {str}").format(str=str(e)))
				if self.channel_dialog:
					self.channel_dialog = None
		wx.CallAfter(show_dialog)

	@script(description=_("Save description (single tap), save subtitles (double tap), read YouTube subtitles automatically (triple tap): toggle each option"), gesture="kb:NVDA+shift+y")
	def script_textOptions(self, gesture):
		self._registerTap("textOptions", self._runTextOptions)

	def _runTextOptions(self, tapCount):
		if tapCount == 1:
			key, onText, offText = "SaveDescriptionText", _("Save description enabled"), _("Save description disabled")
		elif tapCount == 2:
			key, onText, offText = "SaveSubtitleText", _("Save subtitles enabled"), _("Save subtitles disabled")
		else:
			key, onText, offText = "AutoReadSubtitles", _("Automatic subtitle reading enabled"), _("Automatic subtitle reading disabled")
		newValue = not getINI(key)
		setINI(key, newValue)
		ui.message(onText if newValue else offText)

	@script(description=_("Toggle playlist mode"))
	def script_togglePlaylistMode(self, gesture):
		current_mode = getINI("PlaylistMode")
		if 'setINI' in self.core_functions:
			self.core_functions['setINI']("PlaylistMode", not current_mode)
		ui.message(_("Playlist mode enabled") if not current_mode else _("Playlist mode disabled"))

	@script(description=_("Cycle MP3 quality settings"))
	def script_cycleMP3Quality(self, gesture):
		mp3_quality_cycle = [128, 192, 256, 320]
		current_quality = getINI("MP3Quality")
		try:
			current_index = mp3_quality_cycle.index(current_quality)
			new_index = (current_index + 1) % len(mp3_quality_cycle)
		except ValueError:
			new_index = 3
		new_quality = mp3_quality_cycle[new_index]
		if 'setINI' in self.core_functions:
			self.core_functions['setINI']("MP3Quality", new_quality)
		ui.message(_("{quality} kbps").format(quality=new_quality))
