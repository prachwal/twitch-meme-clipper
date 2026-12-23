# Twitch Meme Clipper - Synthetic Offline Benchmark Protocol

This document outlines the synthetic offline benchmark protocol, evaluation metrics, ablation grids, and testing guidelines for the Twitch Meme Clipper pipeline.

## 1. Overview & Objectives

The synthetic offline benchmark validates the entire AI clipping pipeline (chat normalization, peak detector, window extraction, ASR transcription via OpenRouter, LLM evaluation, NMS deduplication, and publication preview/resume) without requiring live Twitch API credentials or live video downloads.

## 2. Benchmark Metrics

- **Peak Recall**: Fraction of injected ground-truth chat reaction spikes successfully identified by the peak detector.
- **Precision@K**: Ratio of true positive meme clips among the top-$K$ evaluated candidate windows ($K \in \{5, 10, 20\}$).
- **Temporal IoU ($\ge 0.5$)**: Intersection over Union of extracted clip boundaries compared to ground-truth reaction windows.
- **False Positives Per Hour (FP/Hour)**: Rate of non-meme windows incorrectly approved or scored high by the LLM.
- **Audio Coverage**: Percentage of VOD audio duration successfully covered by extracted candidate audio snippets.
- **ASR RTF (Real-Time Factor)**: Ratio of transcription execution time to audio duration.
- **LLM & STT Cost Per Hour**: Estimated API expenditure per hour of processed VOD audio.

## 3. Window Ablation Grid

To optimize meme clip boundaries and context capture, the system supports configurable pre/post padding grids:

| Pre-Window Padding | Post-Window Padding | Total Window Span | Target Use Case |
|--------------------|---------------------|-------------------|-----------------|
| 30s                | 15s                 | 45s               | Quick punchline |
| 60s                | 25s                 | 85s               | Standard meme (Default) |
| 90s                | 40s                 | 130s              | Context-heavy rant |

*Ablation search tests combinations of pre `[30, 60, 90]` $\times$ post `[15, 25, 40]` seconds.*

## 4. Testing Modes

1. **Offline Mock E2E Testing**:
   - Uses synthetic JSON chat generation (steady baseline + injected spikes).
   - Mocks audio extraction (`ensure_audio_window`, `extract_snippet_for_window`) using tiny dummy `.m4a` files in `tmp_path`.
   - Uses `httpx.MockTransport` (via `httpx2` compatibility shim) to intercept and count OpenRouter STT and LLM requests deterministically.
   - Verifies zero duplicate API calls upon job resume.

2. **Live Authorized Smoke Testing**:
   - Requires valid Twitch Helix / OpenRouter API keys.
   - Executes live VOD ingestion, chat download, and API verification.
