# Release acceptance

| Gate | Status |
| --- | --- |
| Versioned English, Tamil and dubbing inputs with separate automatic authorisation | Implemented and tested |
| Durable automatic workflow and explicit spending and review gates | Implemented and tested |
| Real local English recognition, two Tamil voices, and real FFmpeg rendering | Exercised on Windows |
| Live OpenAI and full live translation-to-video acceptance | Separate explicit spending approval required |
| Native Tamil review and representative real-media acceptance | Pending |
| Public deployment and Docker acceptance | Pending |

## Live provider gate

When a live charge has been explicitly authorised, set a backend key and positive job and daily caps. From `backend`, with FFmpeg on PATH, run the isolated live test once with the exact authorised limit.

```powershell
$env:TAMIL_DUB_LIVE_OPENAI_TEST = 'I_AUTHORISE_OPENAI_CHARGES'
$env:TAMIL_DUB_LIVE_TEST_CAP_USD = '<your authorised USD limit>'
../.venv/Scripts/python.exe -m pytest tests/test_live_translation.py -m live_openai
Remove-Item Env:TAMIL_DUB_LIVE_OPENAI_TEST, Env:TAMIL_DUB_LIVE_TEST_CAP_USD
```

Record the observed provider usage, model IDs and request outcome before any release claim. The ordinary Windows and Linux regression commands explicitly exclude paid testing.
