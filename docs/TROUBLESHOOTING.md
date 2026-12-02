# Troubleshooting

| Symptom | Check |
| --- | --- |
| Python unavailable | Install 64-bit Python 3.11 or 3.12 and reopen the terminal. Confirm `python --version`. |
| npm unavailable | Use a Node.js distribution bundled with npm. The Windows script also recognises the workspace-local npm installation if present. |
| FFmpeg or FFprobe missing | Put the matching binaries on PATH or set full executable paths in backend settings. Restart API and worker. |
| Model unavailable | Use `python -m scripts.download_models` in the virtual environment or provide an offline converted model directory. Verify that model, config and tokenizer files exist. |
| Slow inference | Use the readiness page to check the inference device. Smaller models can reduce CPU time. Test accuracy before choosing a smaller model. |
| CUDA load error | Verify GPU compute support and compatible CUDA libraries or return to `cpu` and `int8`. |
| SQLite locking | Keep storage on local disk. Confirm the API, migration and worker use the same database path. Avoid copying a live WAL database. |
| Jobs stay queued | Start the worker and check readiness. An expired worker lease can take up to the configured stale timeout to recover. |
| Upload is rejected | Verify extension, media container, size, duration and presence of usable audio and video streams. |
| Disk space error | Free space on the configured storage drive and retry when eligible. |
| Port already in use | Stop the process using the port or update frontend proxy and backend settings together. |
| Preview cannot play | Download the original or allow the worker to create the optional H.264/AAC preview. Some OS/browser codec combinations vary. |
| Project deletion is pending | Close players or other software holding those files and repeat deletion. |
