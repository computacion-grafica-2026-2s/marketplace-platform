#!/usr/bin/env python3
"""Check the rendered Compose models (output of `docker compose config --format json`).

Usage: check_compose_model.py base.json catalog.json

Rules (Railway-like architecture):
- Base: the browser bundle gets no API URL build argument; the frontend has BACKEND_INTERNAL_URL and PROXY_SHARED_SECRET;
  backend and workers have a TRUSTED_PROXY_SECRET equal to the frontend's PROXY_SHARED_SECRET (at least 16 characters).
- Catalog overlay: backend, quotation-worker and email-worker mount NO volume (nothing shared), use TEMP_PDF_STORE=s3 with the
  tmp/ prefix, and set CATALOG_REQUIRED_TEMPLATES. The bucket keys they receive are not the MinIO admin key.
"""
import json
import sys

APP = ("backend", "quotation-worker", "email-worker")
errors: list[str] = []


def err(msg: str) -> None:
    errors.append(msg)


def env(model: dict, svc: str) -> dict:
    return model["services"][svc].get("environment") or {}


def check_proxy(model: dict, label: str) -> None:
    front = model["services"]["frontend"]
    build_args = (front.get("build") or {}).get("args") or {}
    if "NEXT_PUBLIC_API_BASE_URL" in build_args:
        err(f"{label}: frontend still passes the NEXT_PUBLIC_API_BASE_URL build argument")
    fe = env(model, "frontend")
    if not fe.get("BACKEND_INTERNAL_URL", "").startswith("http://backend:"):
        err(f"{label}: frontend BACKEND_INTERNAL_URL must point at the backend service (got {fe.get('BACKEND_INTERNAL_URL')!r})")
    secret = fe.get("PROXY_SHARED_SECRET", "")
    if len(secret) < 16:
        err(f"{label}: frontend PROXY_SHARED_SECRET missing or shorter than 16 characters")
    for svc in APP + ("migrate",):
        if env(model, svc).get("TRUSTED_PROXY_SECRET") != secret:
            err(f"{label}: {svc} TRUSTED_PROXY_SECRET differs from the frontend PROXY_SHARED_SECRET")


def main(base_path: str, cat_path: str) -> int:
    base = json.load(open(base_path))
    cat = json.load(open(cat_path))
    check_proxy(base, "base")
    check_proxy(cat, "catalog")
    builder_dependency = cat["services"]["backend"].get("depends_on", {}).get("catalog-builder", {})
    if builder_dependency.get("condition") != "service_completed_successfully":
        err("catalog: backend must wait for catalog-builder to publish the catalog")
    cors_origins = set(env(cat, "minio").get("MINIO_API_CORS_ALLOW_ORIGIN", "").split(","))
    frontend_origin = env(cat, "backend").get("APP_BASE_URL", "")
    frontend_ports = cat["services"]["frontend"].get("ports") or []
    frontend_port = str(frontend_ports[0].get("published", "3000")) if frontend_ports else "3000"
    for origin in (frontend_origin, f"http://127.0.0.1:{frontend_port}"):
        if origin not in cors_origins:
            err(f"catalog: MinIO CORS must allow the frontend origin {origin!r}")
    # Base keeps the shared directory volume (no bucket needed): document-by-test that it is the ONLY thing shared.
    mounts = [m["source"] for svc in APP for m in base["services"][svc].get("volumes") or []]
    if sorted(mounts) != ["cad-temp"] * 3:
        err(f"base: expected the three app services to share the cad-temp volume, got {mounts}")
    # Catalog: nothing mounted, nothing shared.
    seen: dict[str, str] = {}
    for svc in APP:
        vols = cat["services"][svc].get("volumes") or []
        if vols:
            err(f"catalog: {svc} mounts volumes: {[v.get('source') for v in vols]}")
        for v in vols:
            if v.get("source") in seen:
                err(f"catalog: {svc} and {seen[v['source']]} share the volume {v['source']}")
            seen[v.get("source")] = svc
        e = env(cat, svc)
        if e.get("TEMP_PDF_STORE") != "s3":
            err(f"catalog: {svc} TEMP_PDF_STORE must be s3 (got {e.get('TEMP_PDF_STORE')!r})")
        if e.get("TEMP_PDF_S3_PREFIX") != "tmp/":
            err(f"catalog: {svc} TEMP_PDF_S3_PREFIX must be tmp/ (got {e.get('TEMP_PDF_S3_PREFIX')!r})")
        if not e.get("CATALOG_REQUIRED_TEMPLATES"):
            err(f"catalog: {svc} CATALOG_REQUIRED_TEMPLATES is empty")
        admin = env(cat, "minio").get("MINIO_ROOT_USER")
        if admin and e.get("S3_ACCESS_KEY_ID") == admin:
            err(f"catalog: {svc} uses the MinIO admin key instead of the runtime key")
    for name, svc in cat["services"].items():
        if name in APP:
            continue
        for v in svc.get("volumes") or []:
            if v.get("source") == "cad-temp":
                err(f"catalog: {name} still mounts cad-temp")
    if errors:
        print("FAIL: compose model checks:")
        for e in errors:
            print("  - " + e)
        return 1
    print("compose model checks OK (no shared volume with the catalog, same-origin proxy settings)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2]))
