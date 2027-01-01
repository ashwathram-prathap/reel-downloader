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

## What was checked

**Proven in Lean** ([proofs/ReelsPacing.lean](proofs/ReelsPacing.lean)), for a model of the pacing and the queue:
however runs, crashes, restarts, refusals and lost records are ordered, requests stay 60 seconds apart, the 21st comes
at least 24 hours after the 1st, and none comes in the 24 hours after a refusal. No queued Reel is lost or repeated,
and no link is refused more than three times (counted from the last lost record) before it is set aside.

**Tested:** the real code matches that model over thousands of simulated events. Cut-off and silent files are caught,
and damaged ones when the damage stops a frame from decoding (a flipped bit that still decodes is not noticed: the
files carry no checksum). Existing files are never overwritten. The tests use a stand-in downloader and never contact
Instagram.

**Not proven:** the proof counts real seconds. If the computer's clock is set forwards, the tool believes that time
has passed and a limit can be cut short; set back, it only waits longer. If the record file (`state.json`) is lost or
damaged, the tool stays quiet for 24 hours, but the queue was in that file and goes with it: add the links again
(Reels already saved are skipped). The model keeps the queue there, so the proof does not cover that loss. One
"request" means one Reel, and yt-dlp makes several web requests for each. Instagram can change at any time and break
downloading.

    python3 test_reels.py            # about a minute and a half; needs ffmpeg; the Lean part is skipped without Lean 4
    lean proofs/ReelsPacing.lean

## Licence

MIT. yt-dlp and ffmpeg are installed separately and have their own licences.
