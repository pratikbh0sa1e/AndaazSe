# Local benchmark results

On an Apple M5 with 16 GB of memory, a 179-second Hindi cooking video took **98.9 seconds** to process with faster-whisper Small, Moondream and Qwen 2.5 7B Instruct. The run exceeded the 60-second goal. The default setup uses Small on CPU, rule-based instructions and stub vision. Both Ollama models are optional.

## Speech recognition

Each row covers the first minute of `backend/data/sample.mp4`. The last column shows what the same local recipe parser extracted from speech alone. The measurements include model loading and decoding, exclude downloads and FFmpeg extraction, and show peak process memory. See the [commands in the README](../README.md#benchmarks).

| Engine and model | Seconds | Peak MiB | Observations |
|---|---:|---:|---|
| faster-whisper Small | 19.20 | 982 | Carrots without an amount, tentative milk |
| faster-whisper Medium | 50.51 | 2,267 | 1 kg carrots, missed milk and beetroot |
| faster-whisper Large-v3 Turbo | 44.39 | 1,809 | 1 kg carrots, milk and beetroot. Check the milk unit against the recording |
| MLX Whisper Small | 9.35 | 603 | 1 kg carrots, repeated speech after about 34 seconds |
| MLX Whisper Small in 12-second windows | 8.57 | 845 | 1 kg carrots, beetroot and tentative milk, some repetition near the end |

The CPU runs used int8, a beam size of three, voice activity detection, a Hindi prompt and 12-second chunks. MLX used its own decoder with either the full minute or separate 12-second windows. These are single runs with some concurrent background activity. The decoder settings differ and GPU memory may fall outside the process memory measurement. A reference transcript is still needed to measure word error rate.

Small remains the default. For this clip, `WHISPER_MODEL=large-v3-turbo` recovered more ingredient names at a higher cost in time and memory. MLX remains a benchmark option because repeated text could introduce duplicate steps.

## Vision and recipe review

Moondream analyzed all 12 [annotated frames](../backend/eval/gold/sample-visual.json) in 12.97 seconds. Nine responses mentioned at least one expected term. The client peaked at 58 MiB, excluding the Ollama server. Captions sometimes misidentified ingredients or the position of a lid. The term check cannot measure portion accuracy or utensil recall.

The separate full upload used FastAPI TestClient and analyzed all 26 sampled frames. It produced ten steps, four named ingredients and a tentative milk suggestion. It recovered the 1 kg carrot quantity from the longer recording. Four steps were flagged for review. A byte-range request for the source returned HTTP 206 and the original HTML returned HTTP 200.

The timed run kept nine original instructions. After the prompt and validation changes, a separate replay of the same ten steps accepted two rewrites and preserved eight originals. The model sometimes introduced ingredients absent from the speech. Expect mixed-language output when validation rejects a rewrite.

A separate Gemini check used synthetic text. The cooking video stayed local. AWS coverage was limited to tests with simulated responses because live credentials were unavailable.
