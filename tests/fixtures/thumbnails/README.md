These synthetic videos are 160 x 90 pixels at 4 fps, encoded as H.264 / HEVC
MP4, VP9 WebM and ProRes MOV. No provider output or third-party media is used.

The first seven frames are red, magenta, green, cyan, blue, white and yellow;
later frames are black. Two-second clips select green at 0.5 seconds, and
six-second clips select blue at 1 second. Selecting the first frame, the wrong
frame, one second unconditionally or one quarter unconditionally changes the
expected color in the tests.

`first-frame-only.mp4` retains the index of a two-second H.264 clip, but its media
data ends after the first sample. A seek to 0.5 seconds cannot decode a frame;
returning to the start reads red. This exercises the fallback with a real decoder.

Regenerate the files with `python tests/fixtures/thumbnails/generate.py` using an
ffmpeg build with libx264, libx265, libvpx-vp9 and prores_ks. The generator bounds
encoder threads. The saved fixtures are committed so tests and application code
do not require the ffmpeg command.
