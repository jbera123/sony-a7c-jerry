# Custom shutter sounds

Put up to **three** sound files here: `.wav` (any PCM WAV, converted automatically) or `.bin`
(already converted with `tools/a7c_sound_to_adf.py`). `redeploy_a7c.bat` option **6** (All), or
`tools/a7c_mod_test_deploy.py --all`, uploads them to the camera's RAM together with the mods.

On the camera they are **Custom 1, 2, 3** in Mods > Shutter Sound, in file-name order
(for example `1_click.wav`, `2_film.wav`, `3_beep.bin`).

- WAVs are cut at 300 ms and normalised. For longer sounds or other settings, convert them yourself
  (`python tools/a7c_sound_to_adf.py my.wav -o my.bin --max-ms 1200`) and put the `.bin` here.
- More than three files is an error: the deploy stops before touching the camera.
- Your files are ignored by git (see `.gitignore`), so they stay private. Only share sounds you
  have the right to share.

Details: [docs/SHUTTER_SOUND.md](../docs/SHUTTER_SOUND.md).
