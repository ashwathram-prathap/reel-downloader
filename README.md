# reel-downloader

Downloads public Instagram Reels as MP4 files, slowly, and checks that each file really plays to the end.

**This was built with AI.** A person set the goal and made the decisions. Claude wrote the code, tests, proofs and this page.

## Before you use it

- **Public Reels only.** It has no login and uses no cookies, so it cannot reach private accounts.
- **It is slow on purpose.** One Reel a minute at most, 20 in 24 hours, and a full 24 hours of silence after Instagram refuses.
- **Instagram's terms restrict automated downloading.** Using this may break them.
- **You are responsible for having permission** to download a video and for what you do with it. It belongs to whoever made it.

Please do not remove the limits. They are the point of the tool.

## Use it

Needs Python 3 and [ffmpeg](https://ffmpeg.org). Made and tested on a Mac.

    ./setup.sh                 # once: installs yt-dlp in ~/.local/share/reels
    ./reels LINK LINK          # queue these and download everything queued
    ./reels --add LINK         # queue only
    ./reels                    # carry on with the queue
    ./reels --status           # show the queue

Files go to a dated folder in `~/Downloads`, or to `--folder DIR`. The downloading itself is done by
[yt-dlp](https://github.com/yt-dlp/yt-dlp), a separate project. This tool adds the queue, the pacing, the stop after a
refusal and the file check.

## What was checked

**Proven in Lean** ([proofs/ReelsPacing.lean](proofs/ReelsPacing.lean)), for a model of the pacing and the queue:
however runs, crashes, restarts, refusals and lost records are ordered, requests stay 60 seconds apart, the 21st comes
at least 24 hours after the 1st, and none comes in the 24 hours after a refusal. No queued Reel is lost or repeated.

**Tested:** the real code matches that model over thousands of simulated events. Damaged, cut-off and silent files are
caught, and existing files are never overwritten. The tests use a stand-in downloader and never contact Instagram.

**Not proven:** the proof assumes the computer's clock never goes backwards. One "request" means one Reel, and yt-dlp
makes several web requests for each. Instagram can change at any time and break downloading.

    python3 test_reels.py            # about 40 seconds; needs ffmpeg and Lean 4 in ~/.elan/bin
    lean proofs/ReelsPacing.lean

## Licence

MIT. yt-dlp and ffmpeg are installed separately and have their own licences.
