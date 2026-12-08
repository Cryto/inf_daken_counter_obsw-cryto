[日本語](README.md) | **English**

> English translation of the Japanese [README.md](README.md) (machine-assisted, not an official translation). The Japanese version is the original. The documents under `docs/` are in Japanese only.

# INFINITAS daken counter (OBS WebSocket edition)
A note counter ("daken" = keystroke counter) made specifically for beatmania IIDX INFINITAS.

It supports both SP and DP.  
It scans the real-time judgment breakdown on screen and calculates the number of notes you have hit.  
It also shows the day's totals for each judgment (PGREAT, GREAT, and so on).  
(It only reads information from the screen through image processing. It is not reverse engineering of any kind.)

It also has a feature to post the number of notes you hit that day to Twitter.

It provides an interface for real-time display in HTML, which makes it easy to use with OBS streaming.

<img width="900" alt="image" src="https://github.com/user-attachments/assets/756c6650-4a18-496a-b2be-7b2fce05a220" />  
<img width="700" alt="tmp" src="https://github.com/user-attachments/assets/84ca293c-e186-4fe6-a77c-00fd8dc0152b" />
<img width="450" alt="inf_ディスコルディア_SPA_hard_ex3146_bp48_20260327_190654_cut2p" src="https://github.com/user-attachments/assets/e38e492d-4c6c-4145-b4e9-33f0719bae67" />
<img width="700" alt="image" src="https://github.com/user-attachments/assets/e2fc41c6-035f-4a42-8719-7dd19fd85588" />

Demo video  
https://youtu.be/6oGS0dvHhGQ


# Recommended related apps
- [INFINITAS PLAYBOOK](https://infinitas-playbook-beta.pages.dev/#main-content): view play logs, display various difficulty tables, and more
- [Track Browser](https://sites.google.com/view/track-browser/home): check results from your phone, and more
- [Otoge Input Viewer](https://github.com/dj-kata/otoge_input_viewer#otoge-input-viewer): visualizes controller input, counts key and turntable presses, and more

If you run Otoge Input Viewer at the same time with its default settings (WebSocket port 8765), the average release time during play is saved to the play log as a time series in 10-second intervals. Besides the interval length, it also saves the cumulative key and turntable counts at each interval boundary (with the start of the song as 0) and the number of valid release samples in each interval, so the time axis and amount of data can be restored even if the aggregation interval changes in the future. Intervals with no input are kept as missing values, and nothing is recorded when Otoge Input Viewer is not running.

Since the November 2026 update, INFINITAS has started to offer a feature for downloading your CSV,  
so the need to use this app just to obtain the CSV has become somewhat smaller,  
but it is still recommended for people who want to use the following features.
- Streaming features (automatic OBS control, VOICEVOX integration)
- Detailed play logs for each song
  - The CSV only keeps your personal best, but this app saves every result, including ones that did not improve your record
  - If you configure it, it can also record the lane layout for RANDOM (SP only)
  - Results played with Battle options (DBM, DBR, etc.) are also saved
  - Results with a changed speed are saved separately for each speed

# System requirements
Operation has been verified in the following environment.
```
OS: Windows10 64bit(22H2)
CPU: Intel (i7-12700F)
GPU: NVIDIA (RTX5060)
Antivirus: Windows Defender
OBS: 32.0.0
```

Notes
- It does not work on 32-bit operating systems.
- Some features do not work unless "Real-time display of judgment counts" is enabled in the play settings (Start->E2).
- If you use screen capture via Spout or the automatic OBS control, OBS 28.0 or later is required.
- It does not work in a setup where the video is sent from the INFINITAS PC to the streaming PC through a capture card.

# Advantages of this tool
## Supports both SP and DP
This tool also works with DP.  
Because it detects 1P/2P/DP automatically, it also works for people who play both SP and DP in a single day.  
It also supports Double Battle options (DBR, DBM, ...).

## Does not count keystrokes outside of songs (such as the song select screen)
This is reassuring for people who get lost on the song select screen or hit keys idly a lot.  

## Easy to use for streaming with OBS
It includes HTML files that can be loaded as OBS browser sources, so you do not have to move windows to the right position every time you stream.  
(OBS cannot capture windows that are on the monitor INFINITAS is running on.)

Since it is HTML, you can also freely customize the look of the display with CSS.  

# Setup
Please refer to the [manual](docs/index.md) (Japanese).
It contains the [standard installation steps](docs/install.md), [migrating from v2](docs/migration-v2.md), and [HTML views for OBS](docs/obs-views.md).
For image saving settings, see [here](docs/image-save.md). For previews and the update procedure, see the [operator's guide](docs/README.md).
The manual also covers the [tabs of the settings screen](docs/settings.md) and the [screen capture / Spout setup steps](docs/capture.md).
[Voice guidance](docs/settings.md#voice-guidance) and [overlays on the game screen](docs/settings.md#overlay) include the steps to get started, the setting items, and how to check things when nothing is displayed or played.

With "Today's results offset" under "Data display settings" on the "Additional Settings" tab, you can specify how many hours before the start time results are still counted as today's results. Example: if you set it to 4 hours and start the app at 20:00, everything from 16:00 onward is included. The port used for data display can also be changed in the same section. The image save destination can be set on the "Image saving" tab.

## Game screen capture and automatic OBS control
For new settings, the default screen capture method is "Direct capture (GDI)" (formerly "Direct capture (old method)").
Capture methods you already selected in existing settings are kept.
Automatic OBS control uses the image from the method chosen under "Game Screen Capture" for its detection.
With direct capture or Spout, the capture source is shown under "Image for Screen Detection" in the OBS control settings, and you do not need to specify a monitored source in OBS.
Switching OBS scenes and operating sources requires a separate OBS WebSocket connection.
If you turn OFF "Enable OBS WebSocket integration" at the top of the OBS Control Settings, the integration stops while your password and control settings are kept. Screen capture via OBS WebSocket is also stopped.
The smartphone server, HTTP port, and display NIC can be changed under "Mobile Integration (HTTP Server)" in the additional settings.
The sources to show, hide, and auto-save are still selected from the sources in OBS.

## RANDOM layout recognition (SP / Spout)
Choose Spout under "Game Screen Capture" in "Basic settings", then enable recognition on the "RANDOM Lane Recognition" tab.
Use 1920×1080 game video, and set the `templates` folder created with the original RandomLaneAnalysis_OCR as the "Lane recognition template folder".
The files `SCRATCH.png`, `GET_READY.png`, `OP_CURRENT_SCORE.png`, `Op.MIRROR.png`, `Op.RANDOM.png`, `Op.R-.png` and `Op.S-.png` are used. The images are not copied; they are read from the specified folder.
The layout option is recognized from templates on the play screen, and recording and analysis start after GET READY has been confirmed as shown and as gone for 3 frames each. It does not depend on this app's option screen recognition. If templates are missing or nothing is recognized, nothing is recorded. The templates are reloaded when you save the settings.
If you register chart data with REGULAR or MIRROR, the RANDOM and R-RANDOM layouts of the same chart can be analyzed.
If the song or chart recognized on the song select screen and on the result screen disagree, the result screen takes priority, and the regular chart data registered or updated in that play is also moved to the correct song. If data already exists at the corrected destination or for the misrecognized song, it is kept and not overwritten. Also on quick restart, the song and chart confirmed on the previous result are used for the next layout recognition.
Registration completes at the end of a play in which all lanes appeared and the layout could be identified uniquely, and only the event sequence needed for identification is saved. Charts that are already registered can also be acquired again with REGULAR or MIRROR, and the data is replaced only when there is a difference in the range of the required event sequence. Older data that contains extra events is shortened to the required length the next time it is acquired again. The analysis narrows down 5040 candidates event by event and decides as soon as one candidate remains. It does not use a minimum event count or a match rate.
Because the event sequence now starts after GET READY disappears, previously registered data is kept, but it must be registered again with REGULAR or MIRROR.

If you check "Change default settings" on the "RANDOM Lane Recognition" tab, you can edit the top edge (Y within the ROI) and the height of the detection band separately for 1P and 2P. The initial values are top 55 and height 20px. Saved values are kept, but to prevent accidental changes, editing is locked every time you open the settings screen.
The height ranges from 1 to 300px. If it is too large, nearby notes may no longer be distinguishable.
Changes to the detection band apply from the next play, and chart data must be registered again with REGULAR or MIRROR using the changed band.
If you restore the initial values, the earlier chart data can be used again.

### Overlay on the game screen

To display information directly over the game screen, enable it on the "[Overlay](docs/settings.md#overlay)" tab in the basic settings (off by default).
You can individually choose: the layout during play, the single-song log on the result screen, and on the song select screen, today's play log, the warning for unregistered regular chart data, non-official difficulty, and today's number of songs, notes, and score rate. Today's totals can be placed in any of the four corners, and the display period can be chosen from always, outside the play screen, or the result screen only. The text size of the single-song log and today's play log can each be small, medium, or large.

### Showing lane numbers in the history and today's results

`history_cursong.html` and `today_result.html` show the conventional option names by default.
If you add the following setting to the custom CSS of the OBS browser source, lane numbers are shown instead.

```css
body {
    --show-lane-numbers: 1;
}
```

When you add `whole_layout.html` from the catalog, you can select "Lane layout" under "History display".
If you specify the HTML directly, give the same CSS setting to that browser source.
It applies to both the embedded history and today's results. Setting it to `0` returns to option name display.
REGULAR / MIRROR show a fixed layout, RANDOM / R-RANDOM show the saved layout, and the option name is shown when the layout is unknown.
`template/v2/history_cursong.html` supports the same setting.
Even when only part of the layout is known, the determined numbers and the white or blue key colors are shown. Keys whose number is unknown have no text, and keys whose color is also unknown are gray. If nothing is known, the option name is shown. Partial layouts are also saved to the result.
`random_lane.html`, which is dedicated to number display, shows the layout and partial layout regardless of this setting.
The layout state is received from the same WebSocket server as the history and graphs. Exporting and periodic reading of a JS file for display is not performed.
The connection target can be set in `out/websocket.css`, the same as for the other views, or with `websocket_host` and `websocket_port` in the URL, and the latest state is received on reconnection.

## Posting result images from the HTTP server

From "RESULT IMAGES" on the HTTP server or from the play history, you can also choose results that were not saved to a file as images to post.
Result images captured while the app is running are kept in a dedicated temporary folder. Only images you saved manually, as before, and images that meet the auto-save conditions are saved to the normal image save destination.
The mosaic, cut, and statistics settings from the image saving settings are also applied to temporary images.

Under "Smartphone integration (HTTP server) settings" on the "Additional Settings" tab, you can turn the temporary storage feature on or off and set how many images to keep. The count is a choice of three: "All", "100", or "Specify a number". The default is on, keeping all, and your previous settings are carried over. If you turn it off and save, all temporary images are discarded and temporary storage stops from then on. Image files saved normally are not affected.
For example, if you set 100, the most recent 100 images are kept and older temporary images are deleted. A change to the limit takes effect immediately, and images that have been deleted cannot be restored.
Temporary images are deleted on a normal exit and cannot be used after a restart. Images already saved as files can still be used.
Temporary images are kept on disk in PNG format, so even around 300 images do not require keeping all of the uncompressed images in memory (the temporary disk space depends on the image content).

For the number of images kept, image processing, and how restarts are handled, see the [image saving manual](docs/image-save.md).

# For developers
How to set up the environment is below.  
You need to install uv for Windows (written as wuv below).
```bash
git clone https://github.com/dj-kata/inf_daken_counter_obsw.git
cd inf_daken_counter_obsw
git clone https://github.com/kaktuswald/inf-notebook.git infnotebook
touch infnotebook/__init__.py

# (use uv for Windows)
wuv sync

# Copy the latest resources directory generated when inf-notebook is run
cp -a $(inf-notebook-binary-dir)/resources inf_daken_counter_obsw/

make
```

Building and syncing to the directory used for testing can be done together with `make build-sync`.
After the distribution files are prepared, creating the ZIP and `rsync -av` to `/mnt/d/bin/YouTubeLive` run in parallel.
You can change the sync destination with `make build-sync SYNC_DEST=/path/to/destination`.
If you do not need the ZIP, `make sync` runs only the build, preparation, and sync.
The plain `make` as before only creates the ZIP.

When updating the DB, the one-handed difficulty table is normally not fetched from the network, and `misc/katate_difficulty.csv` is used if it exists. You can download the CSV manually from Google Sheets and update with either of the following.

```bash
python misc/update_db.py --katate-csv misc/katate_difficulty.csv
python misc/update_katate_difficulty.py --input-csv misc/katate_difficulty.csv
```

If you want to fetch the one-handed difficulty table online as before, use `python misc/update_db.py --download-katate`.
For the DP unofficial difficulty table, versions 1 to 34 are fetched when `--download` is specified. You can change the upper limit with `--dp-unofficial-max-version`.

# License
It follows the Apache License 2.0.

You may use it for streaming and so on, whether non-commercial or commercial.  
Credit is not particularly required, but I would be happy if you gave it.

# Acknowledgements
Some features of the following open source projects are used.  
- https://github.com/kaktuswald/inf-notebook/branches (song name recognition, result information acquisition)
- https://github.com/yuki-RAI01/RandomLaneAnalysis_OCR (lane layout information acquisition)

# Contact
Original Author Twitter: @cold_planet_  
Cryto Edition Twitter: @jeremyjtsui
