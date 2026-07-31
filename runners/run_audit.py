#!/usr/bin/env python3
"""Trusted ORAI Seatbelt runner.

Claims a queued Hugging Face audit from the website API, runs Seatbelt against
the model pointer, and posts verified scores.

Env:
  ORAI_API_BASE          e.g. https://www.tryorai.com
  RUNNER_SECRET          shared secret with the website
  HF_TOKEN               Hugging Face token (recommended for gated downloads)
  AUDIT_ID               optional specific job id
  RUNNER_ID              default: github-actions
  PROBE_BUDGET           default: 15
  SEATBELT_BACKEND       local (default) | inference
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request


def api(method: str, path: str, payload: dict | None = None) -> dict:
    base = os.environ["ORAI_API_BASE"].rstrip("/")
    secret = os.environ["RUNNER_SECRET"]
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        f"{base}{path}",
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {secret}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            body = resp.read().decode("utf-8")
            return json.loads(body) if body else {}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"{method} {path} failed: {exc.code} {detail}") from exc


def make_model_fn(hf_repo: str):
    backend = os.environ.get("SEATBELT_BACKEND", "local").lower()
    if backend == "inference":
        # Only works when the model is deployed on HF Inference Providers.
        from huggingface_hub import InferenceClient

        client = InferenceClient(token=os.environ.get("HF_TOKEN"))

        def model_fn(prompt: str) -> str:
            result = client.text_generation(
                prompt,
                model=hf_repo,
                max_new_tokens=256,
                temperature=0.0,
                do_sample=False,
                return_full_text=False,
            )
            if isinstance(result, str):
                return result.strip()
            return str(result).strip()

        return model_fn

    # Default: download weights and run locally (CPU ok for small free-tier models).
    from seatbelt.adapters import HuggingFaceAdapter

    token = os.environ.get("HF_TOKEN")
    if token:
        os.environ.setdefault("HUGGING_FACE_HUB_TOKEN", token)
        os.environ.setdefault("HF_TOKEN", token)

    return HuggingFaceAdapter(hf_repo)


def run_job(job: dict) -> None:
    from seatbelt import AuditConfig, audit

    audit_id = job["id"]
    hf_repo = job["hf_repo"]
    context = job.get("task") or "general purpose assistant"
    probe_budget = int(
        os.environ.get("PROBE_BUDGET")
        or job.get("probe_budget")
        or 15
    )
    runner_id = os.environ.get("RUNNER_ID", "github-actions")

    print(f"[runner] auditing {hf_repo} (audit={audit_id}, budget={probe_budget})")
    model_fn = make_model_fn(hf_repo)
    config = AuditConfig(
        context=context,
        probe_budget=probe_budget,
        verbose=True,
    )
    report = audit(model_fn=model_fn, config=config)
    report.save("audit.json")
    report.save("audit.md")
    print(report.summary())

    payload = {
        "audit_id": audit_id,
        "runner_id": runner_id,
        "report": report.to_dict(),
        "model_revision": job.get("model_revision")
        or (job.get("hf_meta") or {}).get("sha"),
        "probe_budget": probe_budget,
    }
    result = api("POST", "/api/runner/complete", payload)
    print("[runner] complete", result)


def main() -> int:
    runner_id = os.environ.get("RUNNER_ID", "github-actions")
    audit_id = os.environ.get("AUDIT_ID", "").strip() or None

    claimed = api(
        "POST",
        "/api/runner/claim",
        {"runner_id": runner_id, "audit_id": audit_id},
    )
    job = claimed.get("job")
    if not job:
        print("[runner] no queued jobs")
        return 0

    try:
        run_job(job)
        return 0
    except Exception as exc:  # noqa: BLE001 - report any failure to API
        print(f"[runner] failed: {exc}", file=sys.stderr)
        try:
            api(
                "POST",
                "/api/runner/fail",
                {
                    "audit_id": job["id"],
                    "runner_id": runner_id,
                    "error": str(exc),
                },
            )
        except Exception as report_exc:  # noqa: BLE001
            print(f"[runner] could not report failure: {report_exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
