# videoTime.py

import re
import time

import controlTypes
import core
from comtypes import COMError
from logHandler import log

SEEK_BAR_CLASS = "ytp-progress-bar"
SEARCH_BUDGET_PER_TICK = 60
SEARCH_INTERVAL_MS = 30
MAX_SEARCH_NODES = 8000
MAX_SEARCH_SECONDS = 8.0
MAX_VALUE_TEXT_LENGTH = 300
_SAFE_ERRORS = (COMError, AttributeError, RuntimeError, NotImplementedError, ValueError, OSError)
_NUMBER_RE = re.compile(r"\d+")
# Number of integers spoken for the elapsed and the total time. Hours are left out when zero,
# so 4 numbers mean minutes and seconds twice, and 5 mean the total alone has hours.
_GROUP_SIZES = {2: (1, 1), 3: (1, 2), 4: (2, 2), 5: (2, 3), 6: (3, 3)}


def _groupSeconds(numbers):
	seconds = 0
	for number in numbers:
		seconds = seconds * 60 + number
	return seconds


def parseElapsedSeconds(valueText):
	if not valueText or len(valueText) > MAX_VALUE_TEXT_LENGTH:
		return None
	numbers = [int(match) for match in _NUMBER_RE.findall(valueText)]
	sizes = _GROUP_SIZES.get(len(numbers))
	if sizes is None:
		return None
	elapsed = _groupSeconds(numbers[:sizes[0]])
	total = _groupSeconds(numbers[sizes[0]:])
	if elapsed > total:
		return None
	return elapsed


def _readNumericSeconds(slider):
	from comInterfaces import IAccessible2Lib as IA2
	valueInterface = slider.IAccessibleObject.QueryInterface(IA2.IAccessibleValue)
	current = float(valueInterface.currentValue)
	if current < 0:
		return None
	return int(current)


def readSliderSeconds(slider):
	seconds = parseElapsedSeconds(getattr(slider, "value", "") or "")
	if seconds is not None:
		return seconds
	try:
		return _readNumericSeconds(slider)
	except (ImportError, TypeError) + _SAFE_ERRORS:
		log.debugWarning("videoTime: numeric slider value unavailable", exc_info=True)
		return None


class SeekTimeReader:
	def __init__(self, treeInterceptor, onDone):
		self._treeInterceptor = treeInterceptor
		self._onDone = onDone
		self._stack = []
		self._visited = 0
		self._deadline = 0.0
		self._timer = None
		self._finished = False

	def start(self):
		try:
			self._stack = [self._treeInterceptor.rootNVDAObject]
		except _SAFE_ERRORS:
			self._finish(None)
			return
		self._deadline = time.monotonic() + MAX_SEARCH_SECONDS
		self._step()

	def cancel(self):
		self._finished = True
		if self._timer is not None and self._timer.IsRunning():
			self._timer.Stop()
		self._timer = None

	def _finish(self, seconds):
		if self._finished:
			return
		self._finished = True
		self._timer = None
		self._stack = []
		self._onDone(seconds)

	def _step(self):
		if self._finished:
			return
		self._timer = None
		slider = self._scan()
		if slider is not None:
			self._finish(readSliderSeconds(slider))
			return
		if not self._stack or self._visited >= MAX_SEARCH_NODES or time.monotonic() > self._deadline:
			log.debugWarning("videoTime: seek bar not found after %d nodes", self._visited)
			self._finish(None)
			return
		self._timer = core.callLater(SEARCH_INTERVAL_MS, self._step)

	def _scan(self):
		visits = 0
		while self._stack and visits < SEARCH_BUDGET_PER_TICK:
			node = self._stack.pop()
			visits += 1
			self._visited += 1
			try:
				attributes = node.IA2Attributes or {}
				if node.role == controlTypes.Role.SLIDER and SEEK_BAR_CLASS in str(attributes.get("class", "")):
					return node
				child = node.firstChild
				sibling = node.next
			except _SAFE_ERRORS:
				continue
			if sibling is not None:
				self._stack.append(sibling)
			if child is not None:
				self._stack.append(child)
		return None
