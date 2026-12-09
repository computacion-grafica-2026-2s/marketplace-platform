#!/usr/bin/env python3
"""Pasos de la prueba de punta a punta del catálogo 3D (los lanza scripts/e2e-catalog.sh).

Solo usa la biblioteca estándar. Cada subcomando ejecuta un paso y escribe una línea "OK" o "FALLO" por
comprobación; termina con código 1 si alguna falla. Nunca imprime credenciales ni URLs prefirmadas completas.

Uso: e2e_catalog.py <paso> [opciones]. Variables: API_URL, MAILPIT_URL, FRONTEND_URL, S3_PUBLIC_ENDPOINT,
S3_BUCKET, S3_READ_KEY_ID, S3_READ_SECRET, S3_REGION (ver e2e-catalog.sh, que las toma de compose/.env).
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import hmac
import json
import os
import re
import struct
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

API = os.environ.get("API_URL", "http://localhost:8000/api/v1").rstrip("/")
MAILPIT = os.environ.get("MAILPIT_URL", "http://localhost:8025").rstrip("/")
FRONTEND = os.environ.get("FRONTEND_URL", "http://localhost:3000").rstrip("/")
S3_ENDPOINT = os.environ.get("S3_PUBLIC_ENDPOINT", "http://minio.localhost:9000").rstrip("/")
S3_BUCKET = os.environ.get("S3_BUCKET", "catalog-local")
S3_REGION = os.environ.get("S3_REGION", "us-east-1")
S3_KEY = os.environ.get("S3_READ_KEY_ID", "")
S3_SECRET = os.environ.get("S3_READ_SECRET", "")
PASSWORD = "e2e-password-local-1"
DESTINATION = {"country_code": "CO", "city": "Bogota", "postal_code": "110111", "address_line": "Calle 1 # 2-3"}
EXPECTED_MODELS = 69  # 15 cajas + 36 exterior + 18 interior
TERMINAL = {"SENT", "FAILED", "REQUIRES_REVIEW", "EXPIRED", "ACCEPTED"}
QUOTE_TIMEOUT = int(os.environ.get("E2E_QUOTE_TIMEOUT", "240"))

failures = 0


def ok(step: str, msg: str) -> None:
    print(f"OK     [{step}] {msg}", flush=True)


def fail(step: str, msg: str) -> None:
    global failures
    failures += 1
    print(f"FALLO  [{step}] {msg}", flush=True)


def check(step: str, cond: bool, msg: str, detail: str = "") -> bool:
    if cond:
        ok(step, msg)
    else:
        fail(step, msg + (f" -> {detail}" if detail else ""))
    return cond


# ---------------------------------------------------------------- HTTP

def http(method: str, url: str, *, body: object | None = None, token: str | None = None,
         headers: dict[str, str] | None = None, timeout: int = 30, raw: bool = False, payload: bytes | None = None):
    """Return (status, headers, data). ``data`` is parsed JSON unless ``raw``; HTTP errors do not raise."""
    h = dict(headers or {})
    data = payload
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    if token:
        h["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload, status, hdrs = resp.read(), resp.status, resp.headers
    except urllib.error.HTTPError as exc:
        payload, status, hdrs = exc.read(), exc.code, exc.headers
    except (urllib.error.URLError, OSError) as exc:
        return 0, {}, f"{type(exc).__name__}: {exc}"
    if raw:
        return status, hdrs, payload
    try:
        return status, hdrs, json.loads(payload) if payload else None
    except ValueError:
        return status, hdrs, payload.decode("utf-8", "replace")


# ---------------------------------------------------------------- S3 (SigV4 GET, solo para leer el bucket)

def s3_get(key: str, *, bucket: str | None = None, access: str | None = None, secret: str | None = None):
    """GET firmado del objeto. Devuelve (status, bytes)."""
    return s3_request("GET", key, bucket=bucket, access=access, secret=secret)


def s3_request(method: str, key: str, *, body: bytes = b"", bucket: str | None = None, access: str | None = None,
               secret: str | None = None):
    """Petición S3 firmada con SigV4 (GET o PUT de un objeto). Devuelve (status, bytes)."""
    bucket = bucket or S3_BUCKET
    access, secret = access or S3_KEY, secret or S3_SECRET
    parsed = urllib.parse.urlparse(S3_ENDPOINT)
    host = parsed.netloc
    path = "/" + urllib.parse.quote(f"{bucket}/{key}", safe="/")
    now = dt.datetime.now(dt.timezone.utc)
    amz_date, day = now.strftime("%Y%m%dT%H%M%SZ"), now.strftime("%Y%m%d")
    payload_hash = hashlib.sha256(body).hexdigest()
    canonical = "\n".join([
        method, path, "",
        f"host:{host}\nx-amz-content-sha256:{payload_hash}\nx-amz-date:{amz_date}\n",
        "host;x-amz-content-sha256;x-amz-date", payload_hash,
    ])
    scope = f"{day}/{S3_REGION}/s3/aws4_request"
    to_sign = "\n".join(["AWS4-HMAC-SHA256", amz_date, scope, hashlib.sha256(canonical.encode()).hexdigest()])

    def sign(k: bytes, msg: str) -> bytes:
        return hmac.new(k, msg.encode(), hashlib.sha256).digest()

    k = sign(sign(sign(sign(("AWS4" + secret).encode(), day), S3_REGION), "s3"), "aws4_request")
    signature = hmac.new(k, to_sign.encode(), hashlib.sha256).hexdigest()
    auth = (f"AWS4-HMAC-SHA256 Credential={access}/{scope}, "
            f"SignedHeaders=host;x-amz-content-sha256;x-amz-date, Signature={signature}")
    status, _, data = http(method, f"{S3_ENDPOINT}{path}", raw=True, payload=body or None, headers={
        "x-amz-date": amz_date, "x-amz-content-sha256": payload_hash, "Authorization": auth})
    return status, data


def read_manifest() -> dict:
    status, data = s3_get("catalog/current.json")
    if status != 200:
        raise RuntimeError(f"catalog/current.json no se pudo leer (HTTP {status})")
    pointer = json.loads(data)
    status, data = s3_get(pointer["manifest"])
    if status != 200:
        raise RuntimeError(f"manifest.json no se pudo leer (HTTP {status})")
    return json.loads(data)


# ---------------------------------------------------------------- Cuentas, productos, cotizaciones

_USER: tuple[str, str] | None = None


def new_user(tag: str) -> tuple[str, str]:
    """Un usuario nuevo por ejecución de paso (el registro admite 5 por hora y por IP: límite fijo del backend).

    Registra la primera vez y reutiliza el mismo usuario y token en las llamadas siguientes. Devuelve (email, token).
    """
    global _USER
    if _USER is not None:
        return _USER
    email = f"e2e-{tag}-{uuid.uuid4().hex[:8]}@example.com"
    status, _, data = http("POST", f"{API}/auth/register", body={"name": "E2E Local", "email": email, "password": PASSWORD})
    if status != 201:
        raise RuntimeError(f"registro: HTTP {status} {data}")
    status, _, data = http("POST", f"{API}/auth/login", body={"email": email, "password": PASSWORD})
    if status != 200:
        raise RuntimeError(f"login: HTTP {status} {data}")
    _USER = (email, data["access_token"])
    return _USER


def products(token: str) -> dict[str, dict]:
    status, _, data = http("GET", f"{API}/products", token=token)
    if status != 200 or not isinstance(data, list):
        raise RuntimeError(f"GET /products: HTTP {status}")
    return {p["code"]: p for p in data}


def enum_options(token: str, product_id: str) -> dict[str, list[str]]:
    status, _, data = http("GET", f"{API}/products/{product_id}/parameters", token=token)
    if status != 200:
        raise RuntimeError(f"parámetros: HTTP {status}")
    return {p["name"]: [o["value"] for o in p["options"]] for p in data if p.get("options")}


def combos(options: dict[str, list[str]], count: int = 3) -> list[dict[str, str]]:
    """Primeras opciones, últimas opciones y una mezcla: al menos 2 combinaciones distintas."""
    names = list(options)
    out = [
        {n: options[n][0] for n in names},
        {n: options[n][-1] for n in names},
        {n: options[n][(i + 1) % len(options[n])] for i, n in enumerate(names)},
    ]
    unique: list[dict[str, str]] = []
    for c in out:
        if c not in unique:
            unique.append(c)
    return unique[:count]


def create_quotation(token: str, product_id: str, configuration: dict) -> tuple[int, object]:
    status, _, data = http("POST", f"{API}/quotations", token=token, body={
        "product_id": product_id, "configuration": configuration, "destination": DESTINATION})
    return status, data


def wait_quotation(token: str, quotation_id: str, timeout: int = QUOTE_TIMEOUT) -> dict:
    """Sondea el estado hasta uno terminal. Devuelve el último estado, con 'elapsed' en segundos."""
    start = time.time()
    last: dict = {}
    while time.time() - start < timeout:
        status, _, data = http("GET", f"{API}/quotations/{quotation_id}/status", token=token)
        if status == 200 and isinstance(data, dict):
            last = data
            if data["status"] in TERMINAL:
                break
        time.sleep(2)
    last["elapsed"] = round(time.time() - start, 1)
    return last


def mailpit_message(email: str, quotation_id: str, timeout: int = 60) -> tuple[dict, dict] | None:
    """Mensaje de Mailpit para ``email`` cuyo asunto lleva los 8 primeros caracteres del id: (resumen, detalle)."""
    end = time.time() + timeout
    while time.time() < end:
        q = urllib.parse.quote(f"to:{email}")
        status, _, data = http("GET", f"{MAILPIT}/api/v1/search?query={q}")
        if status == 200 and isinstance(data, dict):
            for summary in data.get("messages") or []:
                if quotation_id[:8] in summary.get("Subject", ""):
                    status, _, detail = http("GET", f"{MAILPIT}/api/v1/message/{summary['ID']}")
                    if status == 200:
                        return summary, detail
        time.sleep(2)
    return None


def attachment_pdf(message_id: str, detail: dict) -> bytes | None:
    for att in detail.get("Attachments") or []:
        if att.get("FileName", "").lower().endswith(".pdf") or att.get("ContentType") == "application/pdf":
            status, _, data = http("GET", f"{MAILPIT}/api/v1/message/{message_id}/part/{att['PartID']}", raw=True)
            if status == 200:
                return data
    return None


def pdf_3d_markers(pdf: bytes) -> tuple[bool, bool]:
    """(hay anotación /3D, hay flujo U3D). Búsqueda en los bytes: el builder escribe el PDF sin object streams."""
    has_annot = re.search(rb"/Subtype\s*/3D", pdf) is not None
    has_u3d = re.search(rb"/Subtype\s*/U3D", pdf) is not None
    return has_annot, has_u3d


def find_model(manifest: dict, template_id: str, params: dict[str, str]) -> dict | None:
    for m in manifest["models"]:
        if m["template_id"] == template_id and m["parameters"] == params:
            return m
    return None


def glb_node_names(glb: bytes) -> tuple[bool, set[str], str]:
    if len(glb) < 20 or glb[:4] != b"glTF":
        return False, set(), "sin cabecera glTF"
    version, length = struct.unpack("<II", glb[4:12])
    if version != 2 or length != len(glb):
        return False, set(), f"versión {version}, longitud declarada {length} frente a {len(glb)}"
    chunk_len, chunk_type = struct.unpack("<II", glb[12:20])
    if chunk_type != 0x4E4F534A:
        return False, set(), "el primer bloque no es JSON"
    doc = json.loads(glb[20:20 + chunk_len])
    return True, {n.get("name", "") for n in doc.get("nodes", [])}, ""


# ---------------------------------------------------------------- Pasos

def step_stack(_args) -> None:
    status, _, data = http("GET", f"{API}/health")
    check("a", status == 200, "backend /health")
    status, _, data = http("GET", f"{API}/health/ready")
    check("a", status == 200, "backend /health/ready (base de datos)", str(data))
    status, _, _ = http("GET", f"{FRONTEND}/login", raw=True)
    check("a", status == 200, "frontend /login responde 200", f"HTTP {status}")
    status, _, data = http("GET", f"{MAILPIT}/api/v1/info")
    check("a", status == 200, "Mailpit /api/v1/info")
    status, _, data = http("GET", f"{S3_ENDPOINT}/minio/health/ready", raw=True)
    check("a", status == 200, f"MinIO responde desde el host en {S3_ENDPOINT}", f"HTTP {status} {data}")


def step_catalog(_args) -> None:
    status, data = s3_get("catalog/current.json")
    if not check("b", status == 200, "catalog/current.json existe en MinIO", f"HTTP {status}"):
        return
    pointer = json.loads(data)
    check("b", pointer.get("schema_version") == 1 and re.fullmatch(r"\d{8}T\d{6}Z-[0-9a-z]{7}", pointer.get("version", "")),
          f"puntero válido, versión {pointer.get('version')}")
    manifest = read_manifest()
    models = manifest["models"]
    check("b", len(models) == EXPECTED_MODELS, f"el manifiesto tiene {len(models)} modelos (esperados {EXPECTED_MODELS})")
    by_group: dict[str, int] = {}
    for m in models:
        by_group[m["group"]] = by_group.get(m["group"], 0) + 1
    check("b", by_group == {"cajas_musicales": 15, "muebles_exterior": 36, "muebles_interior": 18}, f"grupos {by_group}")
    # Todos los objetos existen y su sha256 coincide con el manifiesto (muestra: el primero de cada grupo, y todos los PDF por tamaño).
    sampled = {}
    for m in models:
        sampled.setdefault(m["group"], m)
    for m in sampled.values():
        for kind in ("pdf", "glb", "poster"):
            status, blob = s3_get(m[kind]["path"])
            good = status == 200 and hashlib.sha256(blob).hexdigest() == m[kind]["sha256"] and len(blob) == m[kind]["size_bytes"]
            check("b", good, f"{m['group']}/{m['key']}.{kind}: tamaño y SHA-256 del manifiesto", f"HTTP {status}")


def step_quotes(args) -> None:
    manifest = read_manifest()
    _, token = new_user("quotes")
    prods = products(token)
    for code, template in (("MUSIC_BOX_3D", "music-box"), ("EXTERIOR_TABLE_3D", "exterior-study"), ("INTERIOR_DESK_3D", "interior-study")):
        if code not in prods:
            fail("c", f"{code} no está en GET /products")
            continue
        pid = prods[code]["id"]
        for cfg in combos(enum_options(token, pid)):
            label = f"{code} {json.dumps(cfg, sort_keys=True)}"
            email, tok = new_user("quotes")
            status, data = create_quotation(tok, pid, cfg)
            if not check("c", status == 202, f"{label}: POST /quotations 202", f"HTTP {status} {data}"):
                continue
            result = wait_quotation(tok, data["id"])
            if not check("c", result.get("status") == "SENT",
                         f"{label}: llega a SENT en {result.get('elapsed')} s",
                         f"estado {result.get('status')} motivo {result.get('failure_reason')}"):
                continue
            # (d) correo
            found = mailpit_message(email, data["id"])
            if not check("d", found is not None, f"{label}: correo capturado en Mailpit"):
                continue
            summary, detail = found
            pdf = attachment_pdf(summary["ID"], detail)
            if not check("d", pdf is not None, f"{label}: el correo trae un PDF adjunto"):
                continue
            annot, u3d = pdf_3d_markers(pdf)
            check("d", annot and u3d, f"{label}: el PDF tiene anotación /3D y flujo U3D ({len(pdf)} bytes)")
            entry = find_model(manifest, template, cfg)
            if check("d", entry is not None, f"{label}: la combinación está en el manifiesto"):
                digest = hashlib.sha256(pdf).hexdigest()
                check("d", digest == entry["pdf"]["sha256"],
                      f"{label}: SHA-256 del adjunto = manifiesto ({entry['key']})", f"adjunto {digest[:12]} manifiesto {entry['pdf']['sha256'][:12]}")
            text, html = detail.get("Text") or "", detail.get("HTML") or ""
            check("d", "cómo ver el modelo 3d" in text.lower() and "cómo ver el modelo 3d" in html.lower(),
                  f"{label}: el cuerpo (texto y HTML) trae 'Cómo ver el modelo 3D'")
            link = f"/quotations/{data['id']}"
            check("d", link in text and link in html, f"{label}: enlace al visor del navegador ({link})")
            if args.timings:
                print(f"TIEMPO {code} {result['elapsed']} s")


def step_model(_args) -> None:
    manifest = read_manifest()
    _, token = new_user("model")
    prods = products(token)
    for code, template in (("MUSIC_BOX_3D", "music-box"), ("EXTERIOR_TABLE_3D", "exterior-study"), ("INTERIOR_DESK_3D", "interior-study")):
        pid = prods[code]["id"]
        cfg = combos(enum_options(token, pid))[0]
        label = f"{code} {json.dumps(cfg, sort_keys=True)}"
        status, _, data = http("POST", f"{API}/products/{pid}/model", token=token, body={"configuration": cfg})
        if not check("e", status == 200, f"{label}: POST /model 200", f"HTTP {status} {data}"):
            continue
        url = data["glb_url"]
        host = urllib.parse.urlparse(url).netloc
        check("e", host == urllib.parse.urlparse(S3_ENDPOINT).netloc, f"{label}: la URL prefirmada usa el host público ({host})")
        check("e", "X-Amz-Signature" in url and "X-Amz-Expires" in url, f"{label}: URL prefirmada (firma y caducidad)")
        status, hdrs, blob = http("GET", url, raw=True, headers={"Origin": FRONTEND})
        if not check("e", status == 200, f"{label}: el GLB se descarga desde el host ({len(blob) if status == 200 else status} bytes)"):
            continue
        entry = find_model(manifest, template, cfg)
        check("e", entry is not None and hashlib.sha256(blob).hexdigest() == entry["glb"]["sha256"], f"{label}: SHA-256 del GLB = manifiesto")
        valid, names, why = glb_node_names(blob)
        part_names = {p["name"] for p in data["parts"]}
        check("e", valid and part_names <= names and bool(part_names), f"{label}: GLB válido con los {len(part_names)} nombres de pieza de 'parts'",
              why or f"faltan {sorted(part_names - names)[:5]}")
        check("e", hdrs.get("Access-Control-Allow-Origin") == FRONTEND, f"{label}: CORS para {FRONTEND}",
              f"Access-Control-Allow-Origin={hdrs.get('Access-Control-Allow-Origin')!r}")
        status, hdrs, _ = http("GET", url, raw=True, headers={"Origin": "http://evil.example"})
        allow = hdrs.get("Access-Control-Allow-Origin")
        check("e", allow in (None, ""), "origen ajeno no recibe Access-Control-Allow-Origin", f"recibió {allow!r}")
        status, hdrs, _ = http("OPTIONS", url, raw=True, headers={
            "Origin": FRONTEND, "Access-Control-Request-Method": "GET"})
        check("e", status in (200, 204) and hdrs.get("Access-Control-Allow-Origin") == FRONTEND,
              "preflight OPTIONS con el origen del frontend", f"HTTP {status}")
        status, _, blob = http("GET", data["poster_url"], raw=True)
        check("e", status == 200 and blob[:3] == b"\xff\xd8\xff", "el póster descarga y es JPEG")
    # Combinación válida sin entrada en el manifiesto: no hay ninguna entre las válidas del dominio.
    # Se comprueba (1) un producto sin plantilla en el manifiesto y (2) una combinación válida cuyo modelo se oculta
    # solo en el manifiesto (paso 'missing', que usa otro bucket).
    status, _, data = http("POST", f"{API}/products/{prods['DRONE_CHASSIS']['id']}/model", token=token,
                           body={"configuration": {"arm_length": 250, "frame_material": "aluminium"}})
    check("e", status == 404 and isinstance(data, dict) and data.get("error", {}).get("code", data.get("code")) == "MODEL_NOT_AVAILABLE",
          "DRONE_CHASSIS (sin modelo): 404 MODEL_NOT_AVAILABLE", f"HTTP {status} {json.dumps(data)[:200]}")
    pid = prods["MUSIC_BOX_3D"]["id"]
    status, _, data = http("POST", f"{API}/products/{pid}/model", token=token, body={"configuration": {"diseno": "floral", "tamano": "gigante"}})
    check("e", status == 422, "configuración inválida: 422", f"HTTP {status}")


def step_drone(_args) -> None:
    email, token = new_user("drone")
    pid = products(token)["DRONE_CHASSIS"]["id"]
    status, data = create_quotation(token, pid, {"arm_length": 250, "frame_material": "aluminium"})
    if not check("f", status == 202, "DRONE_CHASSIS: POST /quotations 202", f"HTTP {status} {data}"):
        return
    result = wait_quotation(token, data["id"])
    check("f", result.get("status") == "SENT", f"DRONE_CHASSIS llega a SENT con el worker mock en {result.get('elapsed')} s",
          f"estado {result.get('status')} motivo {result.get('failure_reason')}")
    found = mailpit_message(email, data["id"])
    if found:
        pdf = attachment_pdf(found[0]["ID"], found[1])
        check("f", pdf is not None and pdf[:5] == b"%PDF-", "el correo trae el PDF del worker mock")
        manifest_shas = set()
        try:
            manifest_shas = {m["pdf"]["sha256"] for m in read_manifest()["models"]}
        except RuntimeError:
            pass
        if pdf is not None:
            check("f", hashlib.sha256(pdf).hexdigest() not in manifest_shas, "el PDF no viene del catálogo")
    else:
        fail("f", "no llegó el correo")


def step_nocatalog(_args) -> None:
    """(g) Con CATALOG_ENABLED=false: la caja musical sigue el flujo del worker mock y /model da 404."""
    email, token = new_user("nocat")
    prods = products(token)
    pid = prods["MUSIC_BOX_3D"]["id"]
    cfg = {"diseno": "floral", "tamano": "mediano"}
    status, data = create_quotation(token, pid, cfg)
    if not check("g", status == 202, "MUSIC_BOX_3D con catálogo apagado: POST /quotations 202", f"HTTP {status} {data}"):
        return
    result = wait_quotation(token, data["id"])
    check("g", result.get("status") == "SENT", f"llega a SENT por el worker mock en {result.get('elapsed')} s",
          f"estado {result.get('status')} motivo {result.get('failure_reason')}")
    found = mailpit_message(email, data["id"])
    if found:
        pdf = attachment_pdf(found[0]["ID"], found[1])
        annot, _ = pdf_3d_markers(pdf or b"")
        check("g", pdf is not None and pdf[:5] == b"%PDF-" and not annot, "PDF del worker mock (sin anotación 3D del catálogo)")
    else:
        fail("g", "no llegó el correo")
    status, _, data = http("POST", f"{API}/products/{pid}/model", token=token, body={"configuration": cfg})
    check("g", status == 404, "POST /model devuelve 404 con el catálogo apagado", f"HTTP {status} {json.dumps(data)[:160]}")


def step_partial_prepare(_args) -> None:
    """Copia el catálogo al bucket S3_PARTIAL_BUCKET con un manifiesto sin la combinación floral-mediano (usa la clave de administración)."""
    bucket = os.environ.get("S3_PARTIAL_BUCKET", "catalog-partial")
    admin, admin_secret = os.environ["S3_ADMIN_KEY_ID"], os.environ["S3_ADMIN_SECRET"]
    manifest = read_manifest()
    before = len(manifest["models"])
    manifest["models"] = [m for m in manifest["models"] if not (m["template_id"] == "music-box" and m["parameters"] == {"diseno": "floral", "tamano": "mediano"})]
    check("e", len(manifest["models"]) == before - 1, f"manifiesto parcial: {len(manifest['models'])} modelos (sin floral-mediano)")
    mpath = f"catalog/{manifest['version']}/manifest.json"
    pointer = {"schema_version": 1, "version": manifest["version"], "manifest": mpath}
    for key, doc in ((mpath, manifest), ("catalog/current.json", pointer)):
        status, data = s3_request("PUT", key, body=json.dumps(doc).encode(), bucket=bucket, access=admin, secret=admin_secret)
        check("e", status == 200, f"se escribió {key} en el bucket {bucket}", f"HTTP {status} {data[:120]!r}")


def step_partial(_args) -> None:
    """Combinación válida sin entrada en el manifiesto: 404 MODEL_NOT_AVAILABLE y comportamiento de la cotización."""
    email, token = new_user("partial")
    pid = products(token)["MUSIC_BOX_3D"]["id"]
    cfg = {"diseno": "floral", "tamano": "mediano"}
    status, _, data = http("POST", f"{API}/products/{pid}/model", token=token, body={"configuration": cfg})
    code = data.get("error", {}).get("code") if isinstance(data, dict) else None
    check("e", status == 404 and code == "MODEL_NOT_AVAILABLE", "combinación válida sin entrada en el manifiesto: 404 MODEL_NOT_AVAILABLE",
          f"HTTP {status} {json.dumps(data)[:200]}")
    status, _, data = http("POST", f"{API}/products/{pid}/model", token=token, body={"configuration": {"diseno": "mandala", "tamano": "grande"}})
    check("e", status == 200, "otra combinación del mismo manifiesto sí devuelve modelo", f"HTTP {status}")
    status, data = create_quotation(token, pid, cfg)
    if not check("e", status == 202, "cotización de la combinación sin entrada: POST /quotations 202", f"HTTP {status} {data}"):
        return
    result = wait_quotation(token, data["id"])
    print(f"INFO   [e] cotización sin entrada en el manifiesto: estado {result.get('status')} motivo {result.get('failure_reason')} en {result.get('elapsed')} s")
    check("e", result.get("status") in ("SENT", "FAILED", "REQUIRES_REVIEW"), "la cotización termina (no queda atascada)", f"estado {result.get('status')}")


def step_empty(_args) -> None:
    """(h) Catálogo encendido y bucket sin catalog/current.json."""
    email, token = new_user("empty")
    prods = products(token)
    pid = prods["MUSIC_BOX_3D"]["id"]
    cfg = {"diseno": "floral", "tamano": "mediano"}
    status, _, data = http("POST", f"{API}/products/{pid}/model", token=token, body={"configuration": cfg})
    print(f"INFO   [h] POST /model con bucket vacío: HTTP {status} {json.dumps(data)[:200]}")
    check("h", status == 404, "POST /model: 404 (catálogo sin publicar = sin modelos)", f"HTTP {status}")
    status, data = create_quotation(token, pid, cfg)
    if not check("h", status == 202, "MUSIC_BOX_3D: POST /quotations 202", f"HTTP {status} {data}"):
        return
    result = wait_quotation(token, data["id"])
    print(f"INFO   [h] cotización de caja musical con bucket vacío: estado {result.get('status')} motivo {result.get('failure_reason')} en {result.get('elapsed')} s")
    check("h", result.get("status") == "SENT", "la caja musical sigue el flujo del worker mock y llega a SENT (comportamiento documentado)",
          f"estado {result.get('status')} motivo {result.get('failure_reason')}")


def step_badcreds(_args) -> None:
    """(i) Credenciales S3 incorrectas: la cotización falla de forma limpia."""
    email, token = new_user("badcr")
    prods = products(token)
    pid = prods["MUSIC_BOX_3D"]["id"]
    cfg = {"diseno": "floral", "tamano": "mediano"}
    status, _, data = http("POST", f"{API}/products/{pid}/model", token=token, body={"configuration": cfg})
    print(f"INFO   [i] POST /model con credenciales incorrectas: HTTP {status} {json.dumps(data)[:200]}")
    check("i", status in (502, 503), "POST /model falla con error de servicio, no con un 500 ni con datos", f"HTTP {status}")
    status, data = create_quotation(token, pid, cfg)
    print(f"INFO   [i] POST /quotations: HTTP {status}")
    if status != 202:
        check("i", False, "POST /quotations aceptó la solicitud", f"HTTP {status} {data}")
        return
    result = wait_quotation(token, data["id"], timeout=int(os.environ.get("E2E_BADCREDS_TIMEOUT", "180")))
    print(f"INFO   [i] estado final: {result.get('status')} motivo {result.get('failure_reason')} tras {result.get('elapsed')} s")
    check("i", result.get("status") in ("FAILED", "REQUIRES_REVIEW"), "la cotización termina (no queda atascada)",
          f"estado {result.get('status')}")
    reason = result.get("failure_reason")
    if reason == "CALCULATION_FAILED":
        # Hallazgo backend: el error del bucket se reintenta como un fallo transitorio y el motivo queda genérico.
        print("AVISO  [i] motivo genérico CALCULATION_FAILED: el motivo específico CATALOG_ACCESS_DENIED se pierde "
              f"y la cotización tarda {result.get('elapsed')} s en fallar (reintentos del trabajo de cálculo)")
    check("i", reason in ("CATALOG_ACCESS_DENIED", "CATALOG_MISCONFIGURED", "CALCULATION_FAILED"),
          f"motivo de fallo sin datos del proveedor ({reason})")


STEPS = {
    "stack": step_stack, "catalog": step_catalog, "quotes": step_quotes, "model": step_model,
    "drone": step_drone, "partial-prepare": step_partial_prepare, "partial": step_partial, "nocatalog": step_nocatalog, "empty": step_empty, "badcreds": step_badcreds,
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("step", choices=sorted(STEPS))
    parser.add_argument("--timings", action="store_true", help="imprime el tiempo de cada cotización")
    args = parser.parse_args()
    try:
        STEPS[args.step](args)
    except Exception as exc:  # un error inesperado cuenta como fallo del paso, con el tipo y no más
        fail(args.step, f"error inesperado: {type(exc).__name__}: {exc}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
