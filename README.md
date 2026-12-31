<p align="center"><img src="icon.png" width="128" alt="Harbor icon"></p>

# Harbor

A video and audio downloader for macOS, built on [yt-dlp](https://github.com/yt-dlp/yt-dlp) and inspired by the features of [Seal](https://github.com/JunkFood02/Seal).

## Features

- Pick a quality, or save audio only (mp3, m4a, opus, flac)
- Playlists, subtitles, thumbnails, chapters and clips
- Sponsor segment removal
- Custom yt-dlp options with saved templates
- Progress, cancel and history, with an optional private mode

Files are saved to `Downloads/Harbor`.

## Social media

Instagram posts, reels, stories and highlights; TikTok videos, photo posts and stories; Facebook videos, reels and photos. Some need you to be signed in (Settings). Facebook stories are not supported.

## Install

You need Python 3.10 or newer.

1. Download `Harbor-mac.zip` from Releases, unzip it and move Harbor to Applications.
2. Open it. The app is not notarized, so if macOS blocks it, choose **System Settings → Privacy & Security → Open Anyway**.
3. The first launch needs internet and takes a few minutes.

## Source

`src/app.py` is the engine, `src/ui.html` the interface and `src/launcher.sh` the app's startup script.

## Use responsibly

Download only what you have the right to save, and follow each site's terms.
