# AdaNext Creator

Plan, record and review a YouTube video with [Ada](https://github.com/cristiangirlea/adanext-ada).
Ada writes the script, titles, visual concepts and replies using your chosen model.
Creator calculates timing, checks drafts, renders local media and compares results.

## Try a recording plan

Python 3.11 or newer is enough for the seven offline tools. Run from this checkout.

```sh
python -B creator.py brief < examples/brief.json
python -B creator.py package < examples/package.json
python -B creator.py list
```

In PowerShell use `Get-Content -Raw examples/brief.json | python -B creator.py brief`.
The [sample brief](examples/brief.json) gives a beginner 90 seconds to demonstrate
microphone placement. Each of three shots gets 30 seconds and a budget of 70 words.
The CLI returns JSON for each step. Input is a single UTF-8 object up to 1 MiB.

## Connect Ada

Add the entries you need to `mcp_servers` in Ada's settings, replacing the executable,
script and directory with absolute paths. Start a new Ada session.

```json
{
  "mcp_servers": [
    {
      "name": "creator", "effect": "read", "command": "python",
      "args": ["-B", "creator.py", "serve"]
    },
    {
      "name": "studio", "effect": "write", "command": "python",
      "args": ["-B", "creator.py", "serve", "--media", "footage"]
    }
  ]
}
```

The two processes expose separate tool lists over MCP stdio (2025-06-18).
Ada asks before each studio call. Only select a trusted, private working directory
containing footage and captions you intend to use. Keep credentials elsewhere.

> Ada, use creator to plan a 90-second video for beginner podcasters. Show a tap on
> the desk, move the mic stand to the floor, then compare the takes at the same gain.
> Give me three ways to open it. Write the script around the strongest one, check its
> length, and give me two titles and a thumbnail composition. Ask for the actual
> edit times before preparing chapters.

### Prepare a video

| Tool | What to bring | What to do with the result |
| --- | --- | --- |
| [ideas](examples/ideas.json) | Comparable uploads and views | Ask Ada for an experiment based on videos above their own channel median. Groups need three videos and a positive median. |
| [brief](examples/brief.json) | Viewer, goal, shots and runtime | Draft the narration against the timed scenes. Supply your own samples to measure sentence length, questions and repeated openings. |
| [edit](examples/edit.json) | Spoken text and optional words per minute | Review repeated sentences and sentences over 25 words. The default pace is 140 words per minute. |
| [package](examples/package.json) | Title choices, description prose, final runtime and optional chapter starts | Pick a valid title and copy the combined description. The 45-character preview is a heuristic. |
| [retention](examples/retention.json) | Percentages over time and optional section starts | Review the largest adjacent decline, including every section it crosses. Test a change next time. |
| [week](examples/week.json) | Two comparable periods, priority topics and dated slots with audience scores | Review weekly changes and a suggested calendar. Higher scores get earlier picks. Nothing is scheduled automatically. |
| [replies](examples/replies.json) | A list of viewer comments | Ask Ada for a draft per numbered item. Verify each against its source. |

Times are seconds. Use chapter starts from the final cut. Keep timestamps out of
the prose. Creator checks [title and description lengths](https://support.google.com/youtube/answer/57404)
and [chapter spacing](https://support.google.com/youtube/answer/9884579).
YouTube makes the final eligibility decisions. The tools keep no profile or history.
Reuse samples by supplying them again. Ada's own session and provider settings
determine where prompts and tool results go.

### Render the edit

Install FFmpeg with libass, libx264 and AAC support and a font covering your text.
Use PATH or an absolute executable path in `CREATOR_FFMPEG` for the process.
Put a trusted local MP4 called `take.mp4` at least three seconds long in `footage`.

```sh
python -B creator.py thumbnails --media footage < examples/thumbnails.json
python -B creator.py shorts --media footage < examples/shorts.json
```

Pick timestamps and overlay text for up to six 1280×720 JPEG covers. For portrait
clips choose up to eight 1–180 second windows. Preview the 1080×1920 crop and adjust
`focus` from 0 (left) to 1 (right). Use original video times for inline captions,
or replace `captions` with `"srt": "take.srt"` for numbered, non-overlapping UTF-8 cues.
Omit both for clean clips. Review text wrapping and playback before uploading.
Each batch returns filenames relative to its own media root and uses a fresh directory.
Allow temporary storage for the batch. Creator copies finished files into a new
folder only after all renders pass. An interrupted copy may leave a partial directory. Uploads stay manual.

### Optional channel data

All preceding steps work without an account. For live reads, enable the YouTube Data
and Analytics APIs for your project and obtain a short-lived [OAuth access token](https://developers.google.com/youtube/v3/guides/authentication)
for the intended channel. Use the read scopes `youtube.readonly` and
`yt-analytics.readonly`. Store the token alone in a private file outside the checkout
and Ada's readable directories. Never paste it into chat. Restart with a fresh token
when it expires. Requests consume API quota.

Add a separate MCP entry with effect `read` and arguments
`["-B", "creator.py", "serve", "--token-file", "private-file"]`, using absolute paths.
Only enable it for a trusted private session. A connected model can request channel
data. Treat comments as untrusted text.

* Call `report` twice with inclusive start and end dates (YYYY-MM-DD) for the inputs to `week`.
* Call `curve` with dates, video ID and duration in seconds. Pass its observations to
  `retention`. The [report](https://developers.google.com/youtube/analytics/channel_reports)
  samples elapsed fractions. Recent data may be incomplete.
* Call `comments` with a video ID and optionally the previous result's `next_page`
  as `page`. Keep top-level IDs alongside the draft list. Reply counts include other viewers.

Publication is available only through the separate interactive terminal command
`python -B creator.py reply --token-file private-file --parent COMMENT_ID`.
Use a separate token with the [comment permission](https://developers.google.com/youtube/v3/docs/comments/insert)
`youtube.force-ssl`. Verify the account and comment in Studio first. Enter one line,
check the displayed text and parent ID, then type `POST` to publish or anything else to
cancel. Check Studio before retrying an interrupted submission.

## Development

Run `python -B -m unittest -v` from this directory. The media test needs FFmpeg.
Tests generate their footage and simulate YouTube responses. No account is needed.

For an integration check with a local Ada checkout and its Go toolchain, run
`python integration/check.py PATH_TO_ADA_CHECKOUT` here. This generates synthetic
video in a temporary directory, runs the Go client from the Ada module, checks
discovery and unapproved write refusal, then uses a test approver for media only.
