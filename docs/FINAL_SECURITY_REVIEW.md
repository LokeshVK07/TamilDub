# Security and privacy review

- **Network boundary.** The API binds to loopback, checks trusted hosts, and applies origin restrictions to state-changing browser requests. The launcher permits only loopback frontend origins. Anyone with equivalent access to the local account and its filesystem is inside the trust boundary.
- **Uploads and artifacts.** Media paths are scoped to the project, file format is probed, inputs and processing sizes are bounded, validated work is versioned, and source artifacts are retained. A queued or running job prevents unsafe competing project writes. Artifact downloads verify current file integrity where the contract requires it.
- **Text processing.** OpenAI credentials are backend-only. Translation requires an exact estimate, a spending cap, and explicit text-processing consent. A worker reservation precedes each request. Media rendering and recognition use the local models.
- **Release boundary.** The source archive excludes secrets, uploads, databases and model caches. Native Windows and offline CI tests cover the local trust model. Shared or internet-hosted use needs a separate authentication and isolation design.

The Step 4 pinned-backend advisory check found outdated Starlette, Pydantic Settings and python-multipart versions. The patched pins were rechecked with pip-audit and had no known findings in the audited direct requirements. The npm production dependency audit reported zero advisories. These checks cover the packages and advisory snapshots queried, with model binaries, FFmpeg builds, optional PyTorch environments and system dependencies assessed separately.

[Security tests and release checks](FINAL_TEST_REPORT.md) · [Model licences](THIRD_PARTY_NOTICES.md)
