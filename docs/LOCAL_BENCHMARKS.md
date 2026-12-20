# Local benchmark results

On an Apple M5 with 16 GB of memory, the CPU baseline for a 179-second Hindi cooking video took **98.9 seconds** with faster-whisper Small, Moondream and Qwen 2.5 7B Instruct. The optional batched MPS settings reached the 60-second goal in some runs. The default setup uses Small on CPU, rule-based instructions and stub vision. Both Ollama models are optional.

## Batched speech and local frame limits

Using Small on MPS with batches of eight chunks and beam size two, the app sampled 26 frames and sent a subset to Moondream. All runs used local storage, Qwen in English and the same full video via FastAPI TestClient. The table shows pipeline times. They include audio extraction, sampling, inference and output writing. Prompt revisions and changing model residency affected synthesis time across runs.

| Vision frames | Ollama setup | Speech | Vision | Synthesis and review | Total |
|---:|---|---:|---:|---:|---:|
| 12 | Fresh server | 22.77 s | 16.55 s | 7.35 s | **48.50 s** |
| 26 | Same server, second upload | 28.30 s | 120.37 s | 6.21 s | 156.95 s |
| 12 | One model loaded, first upload | 29.99 s | 20.55 s | 6.42 s | **59.45 s** |
| 12 | One model loaded, second upload | 33.79 s | 24.51 s | 7.47 s | 69.31 s |
| 8 | One model loaded, later upload | 38.98 s | 19.02 s | 9.42 s | 70.70 s |

All five batched runs matched each other on transcript text, ingredient names and amounts, spoken steps, timestamps, step cues and uncertainties. The 26-frame run logged limited GPU memory and disabled GPU offload for the vision projector. Frame count alone cannot explain the timing difference. The one-model runs used a dedicated Ollama server started with `OLLAMA_MAX_LOADED_MODELS=1`.

**Quality trade-off.** The batched decoder produced 15 steps with six flagged for review, compared with ten steps and four flagged in the CPU baseline. It retained 1 kg of carrots and identified beetroot and cashews. It missed the tentative milk amount. The app flagged unassigned amounts including 150 and 200 grams. A smaller frame budget can miss a brief action or change a visual confirmation timestamp.

To reproduce, use the [optional settings](../README.md#optional-apple-silicon-settings), run the backend with local providers and select English at upload. For a command-line run from `backend` use `RECIPE_LANGUAGE=English uv run --extra local andaaz-pipeline --video data/sample.mp4`. Compare `stt_end`, `vision_end` and `pipeline_end` for a single job ID. The last record includes `synthesis_ms`. For a full-frame comparison set `LOCAL_VISION_FRAME_BUDGET=0`.

### Decoder selection

On the full clip, standard MPS took 37.61 seconds and lost the link between carrots and their amount. With batches of eight, a beam size of one took 16.58 seconds and had the same problem. Beam sizes two and three recovered the amount in 23.96 and 30.03 seconds respectively. Windowed MLX Small took 30.39 seconds but repeated words across several windows. These are single speech-only trials with cached models.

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

In an earlier replay of the ten original steps, five were eligible for editing. The editor accepted 3 English, 5 Hindi and 3 Hinglish rewrites out of 10 steps per language. The rest kept the local wording. These counts measure validation outcomes, not translation accuracy. The [labeled examples](../backend/eval/gold/rewrites.json) exercise all three language checks offline.

### Results with step IDs

Each model response now identifies the step it edits. Missing or unexpected IDs cause the batch to fall back to local wording. The following counts use the saved CPU and batched transcripts from the same clip. Each cell shows **accepted model outputs / partial action cues**. A cue accompanies the full original wording when an eligible action-only rewrite fails validation. Cues were scored by applying the fallback to the saved model responses. They do not count as complete translations.

| Transcript | Eligible steps | English | Hindi | Hinglish |
|---|---:|---:|---:|---:|
| CPU Small, 10 steps | 5 | 3 / 0 | 2 / 3 | 0 / 3 |
| Batched MPS Small, 15 steps | 6 | 4 / 0 | 2 / 4 | 0 / 4 |

Qwen returned Devanagari for the Hinglish replay. The script check rejected those responses. Some accepted Hindi outputs closely repeated the source. Noisy speech remains a limitation.

The [17 labeled examples](../backend/eval/gold/rewrites.json) also cover direct translations of short commands. In 12 examples, all 36 English, Hindi and Hinglish outputs matched the references exactly without a model call. These are synthetic regression tests. The app still needs evaluation on additional recordings.
