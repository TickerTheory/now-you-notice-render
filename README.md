# Now You Notice: render

Each Now You Notice video is built in code and rendered in Blender (Cycles) on free GitHub runners.

- `lib/bedroom.py` builds the bedroom set; `lib/human.py` loads the person.
- `videos/<id>.py` is one video: every shot, camera move and on-screen mark, set from time in seconds.
- `audio/<id>.mp3` and `audio/<id>-words.json`: the narration and every word's time (made with ElevenLabs by the AI-social-media render-audio job).
- `videos/<id>_sound.json`: when each sound effect plays; the sounds are in `audio/sfx/`.
- `tools/finish.py` adds captions (the spoken word turns yellow), levels the voice, and encodes 1080x1920.
- `.github/workflows/render.yml` splits the frames over up to 20 runners, then finishes the video.
  The mp4 is kept as a run artifact and pushed to the `out` branch.

Run a test frame locally: `python videos/sci_002.py -- out --times 2.0,31.0 --draft`

Credits and licenses: see `LICENSES.md`.
