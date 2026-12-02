# Model compatibility

The release was exercised on Windows with an Intel Core i5-1135G7, Python 3.12.3 and CPU inference. The main environment uses Faster Whisper 1.2.1, CTranslate2 4.7.1, and NumPy 2.5.5. The Windows FFmpeg build tested was 9.1 Essentials. This configuration has no Transformers dependency. Peak process memory and GPU performance have yet to be measured.

| Function | Tested model and runtime | Upstream licensing |
| --- | --- | --- |
| English recognition | Faster Whisper `small.en`, CPU INT8 | [Faster Whisper](https://github.com/SYSTRAN/faster-whisper) |
| Tamil speech | Piper 1.8.0 in an isolated environment, `tinisoft/piper-ta_IN-rasa_male-medium` at `0b041f8e882b1e6f41f427169be25bcb0e94f352` | [Piper GPL-3.0](https://github.com/OHF-Voice/piper1-gpl) · [Rasa voice card](https://huggingface.co/tinisoft/piper-ta_IN-rasa_male-medium) |
| Tamil verification | Faster Whisper multilingual `tiny`, CPU INT8, cache snapshot `d90ca5fe260221311c53c58e660288d3deb8d356` | [Model card](https://huggingface.co/Systran/faster-whisper-tiny) |
| Background separation | Demucs 4.0.1 `htdemucs`, CPU Torch and Torchaudio 2.5.1, NumPy 1.26.4, and SoundFile 0.13.1 in a separate optional environment | [Demucs MIT](https://github.com/facebookresearch/demucs) |

Tamil voice preparation verifies SHA-256 digests for both model and config. Demucs checks the SHA-256 digest and exact model manifest before inference. Torch and Piper are installed separately from the backend. Review upstream licences and dependency advisories before redistributing model files or packaged environments.
