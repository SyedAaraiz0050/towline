# Explainer video

The narrated explainer is built in three steps.

1. **Narration.** Each line in `narration.json` is synthesised with DaVinci Resolve 21's AI Speech Generator (`Project.GenerateSpeech`, voice "Male 1"). The clip lengths produce `schedule.json`: each scene lasts as long as its lines, plus fixed lead, gap and tail times.
2. **Animation.** `python -m towline.explainer prepare` caches the data the scenes draw. That data is the firmware's telemetry for held-out seed 200, the C and Python beam powers, beam spectra and the evaluation summary. `python -m towline.explainer render` then renders each scene at 1920×1080, 25 fps, in parallel, and joins them into `towline_explainer_silent.mp4`.
3. **Assembly in Resolve.** The silent video goes on V1, and each narration clip goes on A1 at its `start_s` from `schedule.json`. Subtitles come from `Timeline.CreateSubtitlesFromAudio` and are checked against the script. The final file is rendered as H.264 with burned-in subtitles.

The narration WAVs, scene clips and data cache are generated files and are not committed. The finished video is attached to the GitHub release.
