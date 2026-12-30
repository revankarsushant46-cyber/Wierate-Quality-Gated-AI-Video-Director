# Security Policy

## Reporting a Vulnerability

Please report security issues privately through GitHub Security Advisories on this repository rather than opening a public issue.

## Security Hygiene in Wierate

- **No secrets in code or logs:** `GEMINI_API_KEY` and `PHAI_WORKER_TOKEN` are loaded exclusively from environment variables and never written to `storyboard.json`, `trace.jsonl`, or `run_report.json`.
- **Safe subprocess handling:** FFmpeg is always invoked via argument lists (`shell=False`), never shell-interpolated strings from LLM outputs.
- **Worker authentication:** The Colab T4 worker generates a random per-run Bearer token (`secrets.token_urlsafe(24)`) and verifies it in constant time (`secrets.compare_digest`).
- **URL validation:** `PhaiWorkerClipProvider` only permits `http://` and `https://` schemes.
