# Test TamilDub in your browser

## 1. Start the local app

From `E:\Dubbing`, run `./scripts/launch.ps1` and leave that terminal open. Wait for the launcher to say **TamilDub is ready**, then open [TamilDub Studio](http://localhost:5173). If an earlier instance owns the ports, use that instance or see [troubleshooting](TROUBLESHOOTING.md).

## 2. Try transcription without an API key

1. Choose **New project** and use a 5–15 second MP4 with clear English speech and no private data.
2. Name it and choose **Upload and transcribe**. Wait for **Open transcript**.
3. Play a cue, compare its text to the video and edit it if required. Use **Mark reviewed** on flagged cues, then **Approve transcript** when ready.
4. Reload the page. Confirm the saved dialogue is present. Download the English **SRT** and check its timing.

## 3. Try automatic Tamil dubbing

Live translation requires an OpenAI key in the backend settings file, positive budgets and your explicit approval of the charge and text transfer. Use [installation and configuration](INSTALLATION_GUIDE.md) to enable it, then restart the launcher.

1. Create a new test project and choose **Upload for automatic dubbing**, or open **Automatic dubbing** from the existing project details.
2. Select the Tamil speaking style, quality mode, voice, and background. For the first run, use **Tamil dialogue only**. Enable automatic authorisation if you want structurally validated English and Tamil snapshots to advance without a separate human approval. Choose **Start dubbing workflow**.
3. If prompted, review English flags in the transcript editor and return to **Automatic dubbing**. With automatic authorisation off, approve English explicitly.
4. Choose **Estimate translation cost**. Enter the maximum you are willing to spend, confirm charges and text processing, and choose **Authorise Tamil translation**. The workflow can keep running while you reload the page.
5. If the workflow requests review, open the relevant studio. Correct and verify Tamil edits, listen to flagged audio, and resolve any cue that overflows. For a mix warning, listen to the complete render and acknowledge it in the dubbing studio when satisfied.
6. Open **Tamil video**, enable the Tamil subtitles in the video controls, and download **Dubbed MP4** and **Tamil SRT**. The MP4 should retain the original picture, with Tamil speech at the fitted cue positions.

For the professional route, open **Tamil localisation** after approving English, then **Tamil dubbing** after approving the Tamil script. Use **Assign speaker** on English cues before approving that revision if you need per-speaker voices. In the dubbing studio, a cue voice override synthesizes that cue again.

## 4. Run the no-cost regression

```powershell
cd E:\Dubbing
$env:TAMIL_DUB_BROWSER = 'chrome'
./scripts/run-tests.ps1 -Browser
```

This exercises the complete browser workflow, including the spending controls, with fixture translation, local FFmpeg, and isolated test storage. Real paid provider access is exercised only with the separate [live-test opt-in](FINAL_RELEASE_CHECKLIST.md#live-provider-gate).
