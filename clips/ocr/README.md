# Text reader for game subtitles off Windows

`en_PP-OCRv3_rec_infer.onnx` is PaddleOCR's English PP-OCRv3 text-line recognition model, converted to ONNX by the RapidOCR project. Both are under the Apache License 2.0 (`LICENSE` here). `clips/gametext.py` uses it off Windows to read the game's subtitles, so game voices stay out of the captions (decision 0010). On Windows, Windows' own text reader does that, and the installer does not carry this folder.

- From: the Hugging Face model repository `SWHL/RapidOCR`, commit `1cfba2e90fc938db55889873735088de210cc173`, file `PP-OCRv3/en_PP-OCRv3_rec_infer.onnx`.
- SHA-256: `ef7abd8bd3629ae57ea2c28b425c1bd258a871b93fd2fe7c433946ade9b5d9ea` (8,967,018 bytes).
- The character list it reads is stored inside the model.

Why this model: `decisions/2026-12-18-engine-runs-on-linux.md`.
