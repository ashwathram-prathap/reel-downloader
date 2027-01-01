# What was checked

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
