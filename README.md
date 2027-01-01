# reel-downloader

Saves public Instagram Reels as MP4s, slowly on purpose, and checks that each file plays to the end.

I decided what it should do. Claude wrote the code, tests, proofs and this README.

## Before you use it

- **Public Reels only.** It has no login and uses no cookies, so it cannot reach private accounts.
- **It is slow on purpose.** One Reel a minute at most, 20 in 24 hours, and a full 24 hours of silence after Instagram refuses.
- **Instagram's terms restrict automated downloading.** Using this may break them.
- **You are responsible for having permission** to download a video and for what you do with it. It belongs to whoever made it.

Please leave the limits in.

## Use it

Needs [ffmpeg](https://ffmpeg.org) and a Python 3 new enough for the current yt-dlp (3.11 or newer in December 2026;
`./setup.sh` prints the yt-dlp version it got and warns if it is an old one). Made and tested on a Mac.

    ./setup.sh                 # once: installs yt-dlp in ~/.local/share/reels
    ./reels LINK LINK          # queue these and download everything queued
    ./reels --add LINK         # queue only
    ./reels                    # carry on with the queue
    ./reels --status           # show the queue
    ./reels --remove LINK      # take a link out of the queue (a code from --status works too)

Files go to the newest `reels-DATE` folder in `~/Downloads` (one named for today is made if there is none), or to
`--folder DIR`. A link that is refused three times, or that gives no video file, is set aside so it cannot hold up the
rest: `--status` lists it under "failed", and adding it again retries it. While one run is going, only `--status`
works. Ctrl-C while a Reel is being asked for counts as a refusal, because the answer is unknown; Ctrl-C while it is
waiting costs nothing. The downloading itself is done by
[yt-dlp](https://github.com/yt-dlp/yt-dlp), a separate project. This tool adds the queue, the pacing, the stop after a
refusal and the file check.

## Does it work?

The tests pass against a stand-in downloader and never contact Instagram. The pacing limits are proven in Lean, for a model of the code rather than the code itself. Instagram can change at any time and break downloading.

[CHECKS.md](CHECKS.md) has what was proven, what was tested and what was not.

## Licence

MIT. yt-dlp and ffmpeg are installed separately and have their own licences.
