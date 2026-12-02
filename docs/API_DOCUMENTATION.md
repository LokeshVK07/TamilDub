# REST API

All routes below use `/api/v1`. See [OpenAPI](http://127.0.0.1:8000/docs) for live request and response schemas.

| Method | Path | Description |
| --- | --- | --- |
| GET | /health | API version and process health |
| GET | /ready | Database, storage, FFmpeg, FFprobe, worker, model files and limits, with 503 for degraded runtime |
| POST | /projects | Create from JSON with `name`, optional `source_language: "en"` and `target_language: "ta"`, returns 201 |
| GET | /projects | List with `offset` and `limit` (1–100), most recently updated first |
| GET | /projects/{id} | Project details, source metadata and latest job |
| DELETE | /projects/{id} | Delete inactive project and files, returns 204 |
| POST | /projects/{id}/upload | Multipart `file` and optional `audio_stream` numeric FFprobe index |
| POST | /projects/{id}/transcribe | Queue the immutable source, returns 202 |
| GET | /jobs/{id} | Stage, progress, attempts, error and retry eligibility |
| POST | /jobs/{id}/retry | Requeue an eligible failed or cancelled job, returns 202 |
| POST | /jobs/{id}/cancel | Cancel queued work or request cancellation |
| GET | /projects/{id}/segments | Current segments, approval and transcript versions |
| PATCH | /segments/{id} | JSON `revision` and one of `source_text` or `reviewed` |
| POST | /projects/{id}/approve | Explicit approval of the submitted `transcript_version` |
| GET | /projects/{id}/artifacts | Current artifact IDs. Add `?version=N` to find historical artifacts |
| GET | /artifacts/{id}/download | Download registered artifact by immutable ID |
| GET | /projects/{id}/video | Range-capable media, add `?original=true` for source |
| GET | /projects/{id}/subtitles | Current WebVTT for browser caption tracks |

```powershell
$api = 'http://127.0.0.1:8000/api/v1'
$project = Invoke-RestMethod "$api/projects" -Method Post -ContentType 'application/json' -Body '{"name":"Workshop"}'
curl.exe -f -F "file=@workshop.mp4" "$api/projects/$($project.id)/upload"
Invoke-RestMethod "$api/projects/$($project.id)/transcribe" -Method Post
```

Application errors use `{"error":{"code":"REVISION_CONFLICT","message":"This segment changed elsewhere. Reload the latest revision before saving.","details":null,"request_id":"..."}}`. Typical codes include 404 for missing records, 409 for concurrent or invalid state changes, 413 for upload limits, 415 for unsupported containers, 422 for validation, 503 for missing dependencies and 507 for storage. Trusted-host and transport errors can originate in the HTTP middleware. On a conflict, fetch the current revision before trying again.
