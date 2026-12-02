# Local deployment

The Windows source package is installed by the [installation guide](INSTALLATION_GUIDE.md). The launcher runs the local interface, API and worker with one SQLite database and one configured storage directory. Store backups separately from Git and include both SQLite and the associated project files. Keep the runtime version and model preferences with the backup.

For a prebuilt frontend, run `npm run build` in `frontend`, then use `./scripts/launch.ps1 -Preview`. The API still binds to loopback and uses the configured frontend origin. The launcher is intended for a local workstation. A public deployment needs authentication, per-user ownership enforcement, HTTPS, rate limits, a complete media sandbox and operational isolation. Docker build and runtime verification are pending.
