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

## Follow-up on local processing

The 179-second clip used the same Small, Moondream and Qwen models in both runs. The timings below come from pipeline logs. The parallel run preceded the latest language prompt changes.

| Mode | Frame sampling | Speech | Vision | Recipe synthesis and review | Total |
|---|---:|---:|---:|---:|---:|
| Sequential | 1.65 s | 54.40 s | 33.98 s | about 8.74 s | 98.92 s |
| Parallel | 1.76 s | 99.54 s | 113.81 s | 10.66 s | 126.43 s |

Speech and vision overlap in the second row. Both runs produced the same transcript, ingredients and step evidence, with 26 frames and 10 steps. These single runs had different background activity and model loading conditions. Sequential processing remains the default. To compare on other hardware, set `LOCAL_PARALLEL_INFERENCE=true` with CPU Whisper and local Ollama vision. The pipeline end log now includes `synthesis_ms` for the whole editing and review stage.

### Language replay

The original editor sometimes accepted English when Hindi or Hinglish was requested. The new checks use the script and action verbs after removing exact measurements for the language check. The editor keeps complex or uncertain source steps unchanged and uses only recognized actions for short instructions without identified ingredients. This can lose detail. Review the source speech before relying on a rewrite.

In a separate replay of the ten original steps, five were eligible for editing. The editor accepted 3 English, 5 Hindi and 3 Hinglish rewrites out of 10 steps per language. The rest kept the local wording. These counts measure validation outcomes, not translation accuracy. The [five labeled examples](../backend/eval/gold/rewrites.json) exercise all three language checks offline.
