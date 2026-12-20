![NVDA Logo](https://www.nvaccess.org/files/nvda/documentation/userGuide/images/nvda.ico)

# Absolute YouTube

Search, download, and manage YouTube from your keyboard. Grab any video, audio track, clip, or thumbnail with a single key press, without waiting for a page to load.

**author:** chai chaimee

**url:** https://github.com/chaichaimee/AbsoluteYoutube

## Introduction

Absolute YouTube turns NVDA into a complete YouTube companion. Instead of opening a video page just to download it, you point at a video link and press one key. The add-on downloads the video as **MP3**, **MP4**, or **WAV**, tells you what is happening through speech and sounds, and keeps everything organized for you.

Beyond downloading, it lets you trim a clip, start a download from the exact moment you are watching, save a video's thumbnail, search YouTube without leaving NVDA, keep a list of favorite channels, queue many downloads, review your download history, retry failed downloads, save descriptions and subtitles as text files, hear YouTube's on-screen subtitles read aloud, and skip ads with a single key.

It also includes tools that help you keep downloading when YouTube asks you to prove you are not a robot, such as a one-button cookie export. A complete step-by-step guide for that is included in the Features section below.

## Hot Keys

**NVDA+Y**

- Single Tap : Download MP3
- Double Tap : Download MP4
- Triple Tap : Download WAV

**Shift+Windows+Y** (Current Time Actions)

- Single Tap : Download MP3 from the current time
- Double Tap : Download MP4 from the current time
- Triple Tap : Download WAV from the current time
- Quadruple Tap : Copy video URL at the current time

**Ctrl+Shift+Y**

- Single Tap : Open Context Menu
- Double Tap : Open Destination Folder
- Triple Tap : Search Video

**NVDA+Ctrl+Y**

- Single Tap : Download List
- Double Tap : Download Fail
- Triple Tap : Video History Report

**NVDA+Shift+Y**

- Single Tap : Save Description (turn on or off)
- Double Tap : Save Subtitles (turn on or off)
- Triple Tap : Read YouTube Subtitles Automatically (turn on or off)

**Alt+Windows+Y**

- Single Tap : Cycle MP3 quality
- Double Tap : Toggle immediate download mode
- Triple Tap : Toggle playlist mode

**Z** (on YouTube pages)

- Skip the ad that is playing

## Features

### Instant Download With Focus and Fetch

Press **NVDA+Y** and the add-on downloads the video you are pointing at. If your cursor is on a video link, such as a result in a search list, a channel page, or the recommended videos, that link is downloaded directly. You do not need to open the page first. If no link is under your cursor, the add-on uses the YouTube video page you are currently on.

Single Tap saves MP3, Double Tap saves MP4, and Triple Tap saves WAV. The MP3 bitrate comes from your MP3 quality setting, which is 320 kbps by default.

**Example: downloading a video from search results**

1. In your browser, open a YouTube page that lists videos, such as search results.
2. Move to the link of the video you want. Do not open it.
3. Press NVDA+Y once for MP3, twice for MP4, or three times for WAV.
4. You hear the start announcement, for example "Starting download: MP3" followed by the video title, and a start sound.
5. While the file is converting, you hear progress beeps. When it finishes you hear a completion sound and "Download complete".

The same NVDA+Y key also works on the selected video inside the Search, Favorite Channel, playlist, and Video History windows described below.

Note: If you press NVDA+Y on the YouTube home page itself, or on the subscriptions or trending feed pages without a video selected, the add-on asks you to choose a specific video. If a file with the same name already exists and Skip existing files is turned on, you hear "File exists" and nothing is downloaded again.

### Immediate Download and the Download Queue

Immediate download mode decides what NVDA+Y does with a new request. Toggle it with a Double Tap on **Alt+Windows+Y**. You hear "Immediate download mode enabled" or "Immediate download mode disabled".

**When it is on (the default):** the download starts right away. If another download is already running, the new one waits in the queue ("Added to download queue") and starts automatically when the current one finishes.

**When it is off:** nothing starts by itself. The video is added to the download list ("Added to download list") and waits until you start it from the Download List Manager.

Waiting items are started one after another as running downloads finish. How many downloads may run at the same time is set with Max concurrent downloads in the settings, from 1 to 4.

### Playlist Mode

Playlist mode lets one key press download an entire playlist.

**How to download a whole playlist**

1. Triple Tap **Alt+Windows+Y**. You hear "Playlist mode enabled".
2. Open a YouTube playlist page, or move to a playlist link.
3. Press NVDA+Y once for MP3, twice for MP4, or three times for WAV.
4. Every video of the playlist is downloaded into its own folder, named after the playlist, inside your destination folder.

When "Add item numbers to file names in playlist mode" is turned on (the default), each file begins with its position in the playlist, such as 01, 02, and 03, so the files stay in order.

Playlist mode can also be switched on permanently with "Enable playlist mode by default" in the settings.

Note: With playlist mode off, a video that belongs to a playlist is downloaded as a single video. A link to a playlist page itself is not downloaded, and you hear an error sound.

### MP3 Quality

A Single Tap on **Alt+Windows+Y** moves through the MP3 qualities in this order: 128, 192, 256, 320, and then back to 128. Each press announces the new value, for example "192 kbps". You can also choose the quality in the settings: 320, 256, 192, or 128 kbps.

### Download From the Current Time

Use **Shift+Windows+Y** to download only the part of a video that comes after the point you have reached, or to share a link that starts at that point. It works on a YouTube video page in your browser, and not on Shorts.

**How to download from the current time**

1. Open a YouTube video page and play the video until you reach the moment where you want to start.
2. Press Shift+Windows+Y once for MP3, twice for MP4, or three times for WAV.
3. The add-on reads the current position from the video player and announces it, for example "Starting download from 00:01:30: MP3".
4. The video is downloaded from that position to the end. The file name ends with the start time, for example "from 00-01-30".

**Copy a link that starts at the current time:** press Shift+Windows+Y four times. A short youtu.be link with the time included is copied to the clipboard, and you hear "Video URL at the current time copied to clipboard".

If the player position cannot be found, you hear "Could not read the current video time".

### The Context Menu

A Single Tap on **Ctrl+Shift+Y** opens a menu with everything the add-on can do for the page or link you are on. Use the arrow keys and Enter to choose. The entries are:

1. **Copy video Shorten URL** : copies a short youtu.be link of the video or link you are on (shown only when a YouTube address is found).
2. **Copy video URL at current time** : shown only on a YouTube video page, and not on Shorts.
3. **Download list manager**
4. **Download fail manager** : labeled "(no failed)" when there are no failed downloads.
5. **Video History Report**
6. **Favorite channel**
7. **Snapshot** : shown only on a YouTube video page.
8. **Trim setting** : shown only on a YouTube video page.
9. **Search Youtube**
10. **Absolute YouTube setting** : opens the add-on's settings.

### Destination Folder

A Double Tap on **Ctrl+Shift+Y** opens the folder where your downloads are saved. By default this is a folder named AbsoluteYoutube inside your Roaming AppData folder. You can change it at any time with the Browse button in the settings. If the folder does not exist, you hear "Invalid download folder".

### Search YouTube

Triple Tap **Ctrl+Shift+Y**, or choose Search Youtube from the context menu, to search YouTube without opening a browser.

**How to search and download**

1. In the "Search YouTube" field, type what you are looking for and press Enter, or activate the Search button.
2. Results appear in a list as they are found, showing the video title and its duration. The status line tells you how many videos were found. Up to 1000 results can be collected.
3. Choose how many items to show per page (10, 20, 40, 50, 100, 150, 200, 250, 300, or All). Use the PreviousPage and NextPage buttons, or type a page number and activate Go.
4. Select a video and press NVDA+Y to download it, or open its menu to choose what to do (see below).

Press Enter on a result to play it on YouTube. The menu of a result offers: Copy video Shorten URL, Play on YouTube, Download MP3, Download MP4, Download WAV, and Remove from list.

The **Download All** button asks for a format and puts every video in the list into the download queue. The **Download folder** button opens your destination folder. Press Escape to stop the search and close the window.

### Download List Manager

Press **NVDA+Ctrl+Y** once to see everything that is waiting to download. The list shows the video title, format, status (Waiting or Downloading...), and the time it was added.

The buttons are: **Delete Selected**, **Download Selected**, **Download All**, **Clear All**, and **OK**. Pressing the Delete key removes the selected item. Each item also has a menu with Delete, Download, Delete selected, Download selected, Download all, and Clear all.

**How to start a waiting item first**

1. Open the list with NVDA+Ctrl+Y.
2. Select one or more items.
3. Activate Download Selected. The items move to the front of the queue, and the first one starts if nothing else is downloading.

Download All simply lets the whole waiting list start, one item after another. Clear All empties the whole waiting list at once, without asking for confirmation, so use it with care.

### Download Fail Manager

When a download fails, the add-on remembers it. A Double Tap on **NVDA+Ctrl+Y** opens the Download Fail Manager, which lists each failed video with its title, duration, and address. If nothing has failed, you hear "No failed downloads".

Choose **Download Selected** or **Download All** to try again, **Delete Selected** to forget an item, or **Clear All** to empty the list. A retry uses exactly the same settings as a normal download, including your cookies, proxy, and speed options, so a video that failed only because it needed those options has a real chance to succeed the second time. A video that downloads successfully is removed from the failed list automatically.

### Helpful Messages When a Download Fails

Instead of a bare "Download failed", the add-on tells you what to do next:

- **YouTube asks to confirm you are not a bot** : set up cookies as described in the cookie guide below. If cookies were already in use, they may have expired and should be exported again.
- **YouTube blocked this request** : try exporting cookies from your browser in the Anti-blocking settings.
- **yt-dlp may be outdated** : the message shows your current version and the latest one. Use Update yt-dlp now in the settings.
- **A JavaScript runtime is needed** : the add-on is fetching it automatically in the background. Wait a moment and try again.
- **This video hasn't premiered yet**, or **This livestream hasn't started yet** : you hear when it starts.
- **Download failed due to timeout** or **due to an error** : the item is placed in the Download Fail Manager so you can retry it.

### Video History Report

A Triple Tap on **NVDA+Ctrl+Y** opens a report of the videos you have downloaded or queued. If nothing has been recorded yet, you hear "No video history yet". Clips made with Trim and downloads started from the current time are not recorded.

Each row shows the video title, format, date, whether it is pinned, and its address. Pinned items are always shown first and are kept even when the history is full. The history holds up to 500 items.

The buttons are **Download** (download the item again in its recorded format), **Open URL** (open it in your browser), **Pin or unpin**, **Remove**, **Clear all** (asks for confirmation), and **Close**. You can select several items at once. Pressing the Delete key removes the selected items, and NVDA+Y downloads the selected video.

### Favorite Channels

Choose Favorite channel from the context menu to open "Your favorite channel", a personal library of channels whose video lists are saved on your computer. It opens quickly from the saved list and then checks YouTube in the background for new videos, so the list stays up to date. You hear how many new items were added.

**How to save a channel**

1. Open the YouTube channel page in your browser. This step is optional, but it fills in the name and address for you.
2. Press Ctrl+Shift+Y once and choose Favorite channel.
3. Activate **Add new channel**.
4. Check the "Channel name" and "Channel URL" fields, or type them yourself, and activate OK. If a channel with that name already exists, you are asked whether to overwrite it.
5. Wait while the videos are collected. You hear "Fetching channel items..." and then "Channel added successfully."

**Using the window**

- **Channel** : choose a saved channel. Pinned channels are listed first, followed by the others in alphabetical order. Open the menu on this field to Pin or Unpin, Move Up, Move Down (for pinned channels), Edit channel, or Delete (after confirmation).
- **Edit channel** : change the saved name or address.
- **Content type** : Videos, Shorts, Live, Podcasts, or Playlists.
- **Search** : type to filter the list instantly.
- **Show items**, **PreviousPage**, **NextPage**, and **Go** : move through long lists page by page.
- **Download All** : asks for MP3, MP4, or WAV and queues every video in the list.
- **Source** : opens the folder where your saved channel lists are kept.

Press Enter on a video to open it in your browser. Press Enter on a playlist to open a window listing its videos, where "Download All Videos in Playlist" downloads them after you confirm. The menu of an item offers Copy URL, Open in browser, Correct title now, Download MP3, Download MP4, Download WAV, and Remove from list. For a playlist item it offers Download entire playlist instead of the three formats. NVDA+Y downloads the selected video.

### Trim a Clip

Trim saves only a section of a video, from a start time to an end time, in MP3, MP4, or WAV.

**How to trim a clip**

1. Open a YouTube video page in your browser.
2. Press Ctrl+Shift+Y once and choose **Trim setting**. The "Absolute YouTube Trim" window opens with the video address filled in.
3. In "Start time", type where the clip begins, in the form hours:minutes:seconds, for example 00:01:30. In "End time", type where it ends. If the end time is empty, the add-on fills in the full length of the video once it is known.
4. The status line shows the video duration and the length of your selection in seconds. It warns you if the selection is invalid.
5. Activate **Preview start** if you want to open the video in your browser at your start time to check it.
6. Choose the file format: MP3, MP4, or WAV. The Audio Quality list (320, 256, 192, or 128 kbps) is available only for MP3.
7. Activate **Start download**. The window closes and the clip is added to the download queue.

Clips are named "Trimmed Clip 1", "Trimmed Clip 2", and so on in your destination folder, continuing from the highest number already there. The window remembers your last format, quality, and times. The start time must be less than the end time, or you hear "Start time must be less than end time".

### Snapshot

On a YouTube video page, choose **Snapshot** from the context menu to save the video's full-size thumbnail as a picture. Files are named "Snapshot 1.jpg", "Snapshot 2.jpg", and so on in your destination folder. You hear "Capturing full-size snapshot..." and, when it is ready, "Full-size snapshot complete".

### Save Description and Subtitles as Text Files

The add-on can save two extra text files for every video you download.

- **Description** : the video's description, saved as a .txt file in a subfolder named Descriptions.
- **Subtitles** : the subtitles, including automatic ones, saved as clean plain text without timing codes in a subfolder named Subtitles.

Turn them on or off with NVDA+Shift+Y: Single Tap for the description, Double Tap for the subtitles. You hear "Save description enabled" or "Save description disabled", and the same for subtitles. In the settings, type the subtitle languages separated by commas, for example th,en. The default is th,en.

### Read YouTube Subtitles Automatically

When this option is on, NVDA speaks the subtitles that YouTube shows on the video as they appear, in Chrome, Edge, Firefox, and Brave. They are also sent to your braille display.

The add-on speaks only the new words, so a sentence is not repeated each time YouTube updates it. Long subtitle lines are read slightly faster so that you do not fall behind the video.

Toggle it with a Triple Tap on **NVDA+Shift+Y**. You hear "Automatic subtitle reading enabled" or "Automatic subtitle reading disabled". It can also be switched in the settings.

### Automatic Ad Skipping

YouTube ads no longer have to interrupt you. When ad skipping is on (the default), the add-on watches each YouTube video page you open in your browser and presses the Skip button for you as soon as it appears. It keeps watching, so a second ad in a row is skipped as well.

You can also take control yourself: press **Z** on a YouTube page to skip the ad that is playing right now. You hear "Ad skipped" on success, "No skip button found." if there was nothing to skip, or "Could not click the skip button." if the button could not be pressed.

Note: The Z key is taken over only while a browser shows a YouTube page. When you are typing in an edit field, or when ad skipping is turned off, Z is typed normally, so it never interferes with other programs or text boxes.

**Settings for ad skipping**

- **Skip YouTube ads automatically** : turns the whole feature on or off.
- **Do not silence NVDA announcements while a YouTube video page loads or an ad is skipped** : on by default. When you turn it off, the add-on holds back unrelated NVDA announcements for a short time while a video page loads and while an ad is being skipped, so the video and the ad play quietly.
- **Skip button text for other YouTube languages** : the add-on recognizes the English word "skip". If your YouTube is in another language, type the word shown on the Skip button, separated by commas if there are several.

### Cookies: Getting Past the YouTube Bot Check

Sometimes YouTube refuses a download and asks you to confirm that you are not a bot. Cookies solve this because they let YouTube see you as the signed-in person you really are. The add-on keeps "Use cookies (recommended to avoid block)" turned on by default and can create the cookie file for you with one button.

Note: **Use Mozilla Firefox.** Firefox is the stable choice and reliably creates the cookies.txt file. Chrome, Edge, Brave, and Opera protect their cookies with encryption that the add-on cannot read, even when the browser is closed, so an export from them often fails.

**Part 1: Sign in to YouTube in Firefox**

1. Open Mozilla Firefox.
2. Go to youtube.com.
3. Sign in to the Google account you use for YouTube, and make sure you stay signed in. Open any video to check that YouTube recognizes your account.

**Part 2: Close every browser**

4. Close Firefox completely, including all of its windows.
5. Close every other browser that is open, such as Chrome, Edge, Brave, and Opera. A browser locks its cookie database while it is running, so the export usually fails if any browser is still open.

**Part 3: Export the cookies from the settings**

6. Open the Absolute YouTube settings. Press Ctrl+Shift+Y once and choose "Absolute YouTube setting", or open NVDA's settings with NVDA+Ctrl+G and select the "Absolute YouTube" category.
7. Move to the group named "Anti-blocking settings".
8. Make sure the "Use cookies (recommended to avoid block)" check box is checked.
9. In "Browser for automatic cookies", choose "Mozilla Firefox". This also makes Firefox the pre-selected browser in the next step.
10. Activate the button **Export YouTube Cookies (Anti-Block)**.
11. A window named "Export YouTube Cookies" asks you to select the browser you are currently logged into YouTube with. Choose "Mozilla Firefox" and press OK.
12. If the add-on finds that the chosen browser is still running, a "Browser still running" warning appears. Press Cancel, close that browser completely, and start again from step 10. Pressing OK would continue anyway, but the export will likely fail.
13. Wait for the export. You hear "Exporting cookies from firefox..." and a start sound. Keep the settings window open. Each attempt can take up to a minute.
14. If Firefox cannot be read, the add-on automatically tries the other browsers, one by one, in this order: Edge, Brave, Opera, and Chrome. You hear "Trying" followed by the browser name.
15. On success you hear "Cookies exported successfully", followed by the location of the new cookies.txt file. The add-on has already turned on Use cookies and filled in the "Cookies file" field for you, and it saves this at once, even if you leave the settings window another way.
16. Press OK to close the settings. From now on, every download uses your cookies.

The cookies.txt file is stored in the ChaiChaimee\AbsoluteYoutube folder inside your NVDA user configuration folder.

Note: If every browser fails, you hear that cookies could not be exported automatically. The message tells you to log in to YouTube in Firefox and export again, or to use the manual method below.

**Manual method: use the Get cookies.txt extension**

Activate the **How to get cookies?** button next to the Cookies file field at any time to read these instructions in a message window. The Cookies file field and this button are available while "Use cookies" is checked.

1. Install the "Get cookies.txt" extension in Chrome or Firefox.
2. Log in to YouTube in that browser.
3. Click the extension icon and export the cookies.
4. Save the file as cookies.txt.
5. In the Absolute YouTube settings, check "Use cookies", activate the Browse button of the "Cookies file" field, and select your cookies.txt file.
6. Press OK to save.

**When the cookies stop working**

Cookies do not last forever. If a download fails and the message says that your cookies may have expired, repeat the steps in Parts 1 to 3 to export fresh ones.

If cookies are turned on but no cookies file has been chosen, the add-on tries to read cookies directly from the browser selected in "Browser for automatic cookies". If that fails, because the browser is open or protects its cookies, the download is retried without them, and the add-on does not try the browser again for a while. A cookies.txt file made from Firefox is the dependable way to avoid this.

### More Anti-Blocking Options

The "Anti-blocking settings" group also contains these options:

- **Use custom user agent** and **User agent** : choose how the add-on identifies itself to YouTube.
- **Use proxy** and **Proxy URL** : send downloads through a proxy server.
- **Force IPv4** and **Force IPv6** : choose the type of internet connection used.
- **Mark as watched** : on by default. Downloaded videos are marked as watched in your YouTube history.
- **Reset to safe settings (recommended if blocked)** : sets a gentle profile in the settings window: one download at a time, download section off, one connection, a speed limit of 100 KB/s, a 10-second pause between requests, 3 retries, and 10 fragment retries. You hear "Reset to safe settings. Remember to use cookies for best results." Press OK to keep the new values.

### Settings

Open NVDA's settings (NVDA+Ctrl+G) and choose **Absolute YouTube**, or choose "Absolute YouTube setting" from the context menu. The panel is organized in groups:

- **Destination folder** : where downloads are saved, with a Browse button.
- **Download Behavior** : start download immediately, playlist mode by default, item numbers in playlist file names, skip existing files, resume interrupted downloads on restart, logging, save description, save subtitles, subtitle languages, read YouTube subtitles automatically, MP3 quality, and the maximum number of concurrent downloads (1 to 4).
- **YouTube ad skipping** : the three options described in the ad skipping section.
- **Speed and Connections** : "Use download section" with a Number of connections choice (1 to 16) for faster multi-connection downloads, a Throttle rate in KB/s (0 means unlimited), the Sleep between requests (0 to 60 seconds), Retry count, Fragment retries, and Skip unavailable fragments.
- **Sound and Status Announcements** : Beep while converting, Beep volume, Beep every (seconds), Say download complete, and Announce download progress, which speaks percentages or megabytes downloaded.
- **Anti-blocking settings** : cookies and the other options described above.
- **yt-dlp Update** : "Auto-update yt-dlp on startup" and an "Update yt-dlp now" button with a status line.
- **JavaScript Runtime (Deno)** : an "Update Deno now" button with a status line.

### Automatic Tools and Updates

Absolute YouTube relies on a few helper programs: yt-dlp, which fetches the videos, ffmpeg, which converts them, Deno, a JavaScript runtime that YouTube downloads now require, and aria2c, which speeds up downloads with several connections. The add-on prepares them for you in the background, so there is nothing to install by hand.

When automatic yt-dlp updates are off, the add-on checks for a newer version about once a day and tells you when one is available. When they are on, it updates yt-dlp for you at startup.

The add-on also checks for a new release of itself once a day. When one is available, a dialog asks whether to update. Choose "Update now" to download and install it, or "Later" to postpone it.

### Resume Interrupted Downloads

If NVDA was closed while downloads were running, the add-on notices at the next start. You hear "Checking interrupted downloads..." and a dialog appears saying how many interrupted downloads were found, with the question "Resume all?". Choose Yes to continue them where they stopped, or No to cancel them. This behavior can be turned off with "Resume interrupted downloads on restart" in the settings.

## Support Me

If this tool has made your life easier, consider fueling the next update with a small donation.

[![Support me](https://img.shields.io/badge/Donate-Support%20Me-blue?style=for-the-badge&logo=stripe)](https://buy.stripe.com/dRm9AU1xQ3Ds22N6VK1VK01)

Your support means the world. Let's build something great together

© 2027 Chai Chaimee NVDA Add-on Released under GNU GPL
