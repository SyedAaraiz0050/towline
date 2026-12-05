# Explainer video

A 3 min 23 s narrated explainer (1920×1080, 25 fps). It is built in four steps.

1. **Narration.** Each line in `narration.json` is synthesised with DaVinci Resolve 21's AI Speech Generator (`Project.GenerateSpeech`, voice "Male 1"). The clip lengths produce `schedule.json`: each scene lasts as long as its lines, plus fixed lead, gap and tail times. Two lines were reworded after transcription showed they were ambiguous: "one forty degrees" could be heard as "140", and "per hydrophone" was slurred.
2. **Animation.** `python -m towline.explainer prepare` caches the data the scenes draw: the firmware's telemetry for held-out seed 200, the C and Python beam powers, beam spectra and the evaluation summary. `python -m towline.explainer render` renders the 11 scenes in parallel and joins them into `towline_explainer_silent.mp4`.
3. **Timeline in Resolve.** The silent video goes on V1, and each narration clip goes on A1 at its `start_s`. `Timeline.CreateSubtitlesFromAudio` transcribes the narration. Its timings are kept, its text is corrected against the script, and the result is `towline_explainer.srt`. Resolve renders the narrated timeline.
4. **Captions and loudness.** `python -m towline.explainer mux <resolve render>` scales the animation to 88 % above a caption band, so captions never cover a chart. It burns in the captions, normalises the narration to −16 LUFS, and writes `towline_explainer_1080p.mp4` (master) and `towline_explainer_email.mp4` (under 20 MB).

Narration WAVs, scene clips, the data cache and the MP4 files are generated and not committed. The finished video is attached to the GitHub release.
