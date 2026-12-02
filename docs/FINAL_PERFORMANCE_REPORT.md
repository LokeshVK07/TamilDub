# Final performance report

Hardware was an Intel Core i5-1135G7 running Windows and Python 3.12.3. The Piper voices ran locally on CPU. The English recognizer used Faster Whisper `small.en` CPU INT8 and the Tamil experiments used multilingual `tiny` and `base` CPU INT8.

| Check | Observed |
| --- | --- |
| Eight short Rasa outputs | 1.02–2.37 seconds of audio per phrase. Piper synthesis took roughly 2.26–4.63 seconds per phrase in this run. |
| Maximum default duration render | FFmpeg mixed and fully decoded a 300-second 160×120 H.264 fixture with one real Tamil lead cue and silence elsewhere. Render took 44.94 seconds and produced 115,668,577 bytes across the output assets. |
| Retained background | Earlier four-second real Demucs separation and render completed in about 16 seconds. |

The maximum-duration fixture measures rendering and output storage. Representative full-dialogue ASR, provider latency, long soundtrack separation, and peak RAM have yet to be measured. Increasing source dimensions, cue count, optional model processing or retained audio tracks changes the cost. [Model compatibility](MODEL_COMPATIBILITY.md) · [Quality comparison](FINAL_QUALITY_REPORT.md)
