import base64
import contextvars
import uuid
import hashlib
import hmac
import json
import re
import os
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from PIL import Image, ImageStat


RAG_ROOT = os.environ.get("CERAMIQ_RAG_ROOT", "/Users/piguin/Desktop/Helix AI Office Files/" + "yoli" + "to-ceram/rag")
KNOWLEDGE_ROOT = "/Users/piguin/.openclaw/workspace/ceramiq-mvp"
ATLAS_RECORDS_ROOT = Path(KNOWLEDGE_ROOT) / "atlas_records"
COURSE_ISOLATION = os.environ.get("CERAMIQ_COURSE_ISOLATION") == "1"
COURSE_SECRET = os.environ.get("VAI_ORIGIN_SECRET", "")
COURSE_DATA = Path(os.environ.get("CERAMIQ_COURSE_DATA_DIR", "/var/tmp/ceramiq-course")).resolve()
COURSE_UID = contextvars.ContextVar("ceramiq_student", default=None)
if COURSE_ISOLATION and len(COURSE_SECRET) < 32:
    raise RuntimeError("Course isolation requires a private gateway secret (32+ characters)")

def student_record_root():
    if not COURSE_ISOLATION:
        return ATLAS_RECORDS_ROOT
    uid = COURSE_UID.get()
    if not uid or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", uid):
        raise ValueError("Missing authenticated student")
    root = COURSE_DATA / "users" / uid
    if root.resolve() != root:
        raise ValueError("Invalid student directory")
    return root

RAG_PYTHON = RAG_ROOT + "/.venv/bin/python"
RAG_QUERY = RAG_ROOT + "/scripts/query_" + "yoli" + "to_rag.py"
STABLE_RAG_ROOT = Path(os.environ.get("CERAMIQ_STABLE_RAG_ROOT", "/Users/piguin/.openclaw/workspace/yolito-ceram-stable-rag"))
STABLE_RAG_QUERY = STABLE_RAG_ROOT / "scripts" / "query_power_rag.py"
WHISPER_BIN = "/opt/homebrew/bin/whisper"
FFMPEG_BIN = "/opt/homebrew/bin/ffmpeg"
BASIC_AUTH_USER = os.environ.get("CERAMIQ_BASIC_AUTH_USER", "").strip()
BASIC_AUTH_PASSWORD = os.environ.get("CERAMIQ_BASIC_AUTH_PASSWORD", "").strip()
BASIC_AUTH_ENABLED = bool(BASIC_AUTH_USER and BASIC_AUTH_PASSWORD)
AUTH_MODE = os.environ.get("CERAMIQ_AUTH_MODE", "cookie").strip().lower()
SESSION_COOKIE = "ceramiq_session"
SESSION_TOKEN = hashlib.sha256(f"{BASIC_AUTH_USER}:{BASIC_AUTH_PASSWORD}".encode("utf-8")).hexdigest() if BASIC_AUTH_ENABLED else ""
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "").strip()
OPENAI_AGENT_MODEL = os.environ.get("CERAMIQ_AGENT_MODEL", "gpt-4.1-mini").strip()
OPENAI_TRANSCRIBE_MODEL = os.environ.get("CERAMIQ_TRANSCRIBE_MODEL", "gpt-4o-mini-transcribe").strip()
OPENAI_AGENT_ENABLED = os.environ.get("CERAMIQ_ENABLE_OPENAI_AGENT", "1").strip().lower() in {"1", "true", "yes"}
OPENAI_WEB_SEARCH_ENABLED = os.environ.get("CERAMIQ_ENABLE_WEB_SEARCH", "1").strip().lower() in {"1", "true", "yes"}


MATERIALS = {
    "ips_emax_ceram": {
        "label": "IPS e.max Ceram",
        "cervical_body": "IPS e.max Ceram Deep Dentin A2",
        "dentin": "IPS e.max Ceram Dentin A1",
        "dentin_chroma": "IPS e.max Ceram Dentin A2",
        "value": "IPS e.max Ceram Incisal I1",
        "warm": "IPS e.max Ceram Dentin A2",
        "yellow": "IPS e.max Ceram Dentin A2",
        "neutral": "IPS e.max Ceram Transpa neutral",
        "opal": "IPS e.max Ceram Opal Effect OE1",
        "incisal_low": "IPS e.max Ceram Incisal I1",
        "incisal_high": "IPS e.max Ceram Incisal I2",
        "blue": "IPS e.max Ceram Transpa blue",
        "mamelon_light": "IPS e.max Ceram Dentin A1",
        "mamelon_warm": "IPS e.max Ceram Dentin A2",
        "blocker": "IPS e.max Ceram Deep Dentin BL3",
        "allowed_masses": {
            "IPS e.max Ceram Deep Dentin A2",
            "IPS e.max Ceram Deep Dentin BL3",
            "IPS e.max Ceram Dentin A1",
            "IPS e.max Ceram Dentin A2",
            "IPS e.max Ceram Incisal I1",
            "IPS e.max Ceram Incisal I2",
            "IPS e.max Ceram Transpa neutral",
            "IPS e.max Ceram Transpa blue",
            "IPS e.max Ceram Opal Effect OE1",
        },
    },
    "ips_emax_style": {
        "label": "IPS e.max Style",
        "cervical_body": "Deep Dentin A2",
        "dentin": "Dentin A1",
        "value": "Opal Effect Bright",
        "warm": "Essence copper",
        "yellow": "Essence lemon",
        "neutral": "Transpa Neutral",
        "opal": "Opal Effect",
        "incisal_low": "Incisal I1",
        "incisal_high": "Incisal I2",
        "blue": "Transpa blue",
        "mamelon_light": "Mamelon light",
        "mamelon_warm": "Mamelon orange",
        "blocker": "Deep Dentin bleach + Essence white",
    },
    "creation": {
        "label": "Creation",
        "cervical_body": "Cervical Dentin A2",
        "dentin": "Dentin A1",
        "value": "Enamel Effect Light",
        "warm": "Make In Orange",
        "yellow": "Make In Yellow",
        "neutral": "Clear Neutral",
        "opal": "Opal Incisal",
        "incisal_low": "Enamel E1",
        "incisal_high": "Enamel E2",
        "blue": "Blue Transparent",
        "mamelon_light": "Mamelon Ivory",
        "mamelon_warm": "Mamelon Orange",
        "blocker": "Opaque Dentin bleach",
    },
    "noritake_czr": {
        "label": "Noritake CZR",
        "cervical_body": "Cervical 2",
        "dentin": "Body A1B",
        "value": "Value Plus",
        "warm": "Cervical Orange",
        "yellow": "Creamy Enamel",
        "neutral": "T-0",
        "opal": "Opal T",
        "incisal_low": "E1",
        "incisal_high": "E2",
        "blue": "Blue Modifier",
        "mamelon_light": "Mamelon Light",
        "mamelon_warm": "Mamelon Orange",
        "blocker": "Opaque Dentin Light",
    },
    "vita_vm9": {
        "label": "VITA VM9",
        "cervical_body": "Base Dentine A2",
        "dentin": "Base Dentine A1",
        "value": "Effect Enamel EE1",
        "warm": "Effect Chroma EC4",
        "yellow": "Effect Chroma EC3",
        "neutral": "Window",
        "opal": "Effect Opal EO1",
        "incisal_low": "Enamel ENL",
        "incisal_high": "Enamel END",
        "blue": "Effect Enamel EE9",
        "mamelon_light": "Mamelon MM1",
        "mamelon_warm": "Mamelon MM3",
        "blocker": "Opaque Dentine bleach",
    },
}


def material_config(material_payload):
    material_id = material_payload.get("id", "ips_emax_ceram") if isinstance(material_payload, dict) else "ips_emax_ceram"
    if material_id == "ips_emax_ceram_bleach":
        material_id = "ips_emax_ceram"
    if material_id == "custom":
        custom = material_payload.get("custom_name", "").strip() if isinstance(material_payload, dict) else ""
        base = MATERIALS["ips_emax_ceram"].copy()
        base["label"] = custom or "Material personalizado"
        return base
    return MATERIALS.get(material_id, MATERIALS["ips_emax_ceram"]).copy()


def safe_name(name):
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", name.strip())
    return cleaned.strip(".-") or "archivo"


def clean_form_payload(payload):
    return payload.rstrip(b"\r\n-")


def write_atlas_record(file_names, photo_payloads, photo_roles, material_payload, case_description, audio_names, audio_transcripts):
    case_id = "CERAMIQ-ATLAS-" + uuid.uuid4().hex
    record_root = student_record_root()
    record_dir = record_root / case_id
    photos_dir = record_dir / "photos"
    record_dir.mkdir(parents=True, exist_ok=True)
    photos_dir.mkdir(parents=True, exist_ok=True)

    stored_photos = []
    for index, photo in enumerate(photo_payloads, start=1):
        original_name = photo.get("name") or f"foto-{index}.jpg"
        file_name = f"{index:02d}-{safe_name(original_name)}"
        path = photos_dir / file_name
        path.write_bytes(clean_form_payload(photo.get("payload", b"")))
        role = next((item.get("role") for item in photo_roles if item.get("name") == original_name), "")
        stored_photos.append({"name": original_name, "stored_as": str(path), "role": role or "Foto clinica"})

    material = material_config(material_payload)
    manifest = {
        "case_id": case_id,
        "indexed_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "engine": "Ceramic IQ Case Store",
        "status": "indexed_pending_graph_enrichment",
        "material_system": material["label"],
        "material_payload": material_payload,
        "case_description": case_description,
        "input_photos": stored_photos,
        "input_audio": audio_names,
        "case_audio_transcript": "\n".join(audio_transcripts),
        "next_step": "run Ceramic IQ enrichment over this manifest and associated photos",
    }
    manifest_path = record_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    log_path = record_root / "indexed_cases.jsonl"
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"case_id": case_id, "manifest": str(manifest_path), "photos": len(stored_photos)}, ensure_ascii=False) + "\n")
    return manifest


def apply_case_modifiers(material, case_text):
    text = case_text.lower()
    if material["label"] == "IPS e.max Ceram" and any(term in text for term in ["bleach", "bl1", "bl2", "bl3", "bl4"]):
        material = material.copy()
        material.update(
            {
                "cervical_body": "IPS e.max Ceram Deep Dentin BL3",
                "dentin": "IPS e.max Ceram Dentin A1",
                "dentin_chroma": "IPS e.max Ceram Dentin A2",
                "value": "IPS e.max Ceram Incisal I1",
                "incisal_low": "IPS e.max Ceram Incisal I1",
                "blocker": "IPS e.max Ceram Deep Dentin BL3",
                "case_modifier": "bleach_masses",
            }
        )
    if material["label"] == "IPS e.max Ceram" and any(term in text for term in ["guia a1", "guía a1", "shade a1", "a1 visible"]):
        material = material.copy()
        material.update(
            {
                "cervical_body": "IPS e.max Ceram Deep Dentin A2",
                "dentin": "IPS e.max Ceram Dentin A1",
                "dentin_chroma": "IPS e.max Ceram Dentin A1",
                "warm": "IPS e.max Ceram Dentin A2",
                "yellow": "IPS e.max Ceram Dentin A2",
                "case_modifier": "a1_guide",
            }
        )
    return material


def query_power_rag(query, trust="any", limit=5):
    if not STABLE_RAG_QUERY.exists():
        return {"status": "unavailable", "results": [], "error": "stable_rag_query_missing"}
    try:
        completed = subprocess.run(
            [
                "python3",
                str(STABLE_RAG_QUERY),
                "--trust",
                trust,
                "--limit",
                str(limit),
                query,
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=12,
            env={**os.environ, "PATH": "/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"},
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"status": "unavailable", "results": [], "error": type(exc).__name__}
    if completed.returncode != 0:
        return {"status": "unavailable", "results": [], "error": completed.stderr[:240]}
    try:
        return json.loads(completed.stdout)
    except json.JSONDecodeError:
        return {"status": "unavailable", "results": [], "error": "invalid_rag_json"}


def query_clinical_rag(query_text):
    query = query_text.strip() or "receta ceramica por tercios material cemento CIELAB Delta E calibracion"
    result = query_power_rag(query, trust="any", limit=5)
    if result.get("status") == "matched" and result.get("results"):
        excerpts = []
        for item in result["results"][:4]:
            excerpts.append(
                "Fuente: "
                + item.get("citation", "sin cita")
                + "\nConfianza: "
                + item.get("trust", "unknown")
                + "\n"
                + item.get("excerpt", "")[:900]
            )
        return {
            "status": "stable_ceramiq_rag",
            "excerpt": public_text("\n\n---\n\n".join(excerpts)),
            "results": result["results"][:4],
        }
    return fallback_reviewed_rag("stable ceramic RAG not available for this query; reviewed fallback used synchronously")


def fallback_reviewed_rag(reason):
    paths = [
        KNOWLEDGE_ROOT + "/rag_reviewed/protocolo-recetas-por-tercios-bigcolor.md",
        KNOWLEDGE_ROOT + "/rag_reviewed/miatlas-campos-minimos-color-ceramica.md",
        KNOWLEDGE_ROOT + "/rag_reviewed/protocolo-bloqueo-sustrato-oscuro-feldespatica.md",
    ]
    excerpts = []
    for path in paths:
        try:
            with open(path, "r", encoding="utf-8") as handle:
                text = handle.read().strip()
            excerpts.append("Fuente: " + path + "\n" + text[:900])
        except OSError:
            continue
    if not excerpts:
        return {"status": "unavailable", "excerpt": public_text(reason)}
    return {
        "status": "reviewed_fallback",
        "excerpt": public_text("Reviewed knowledge fallback: " + reason[:240] + "\n\n" + "\n\n---\n\n".join(excerpts)),
    }


def public_text(value):
    return re.sub("yoli" + "to", "Ceramic IQ", value, flags=re.IGNORECASE)


def parse_multipart_form(content_type, body):
    boundary_token = "boundary="
    boundary = content_type.split(boundary_token, 1)[-1].strip().strip('"') if boundary_token in content_type else ""
    fields = {}
    files = {}
    if not boundary:
        return fields, files
    marker = ("--" + boundary).encode("utf-8")
    for part in body.split(marker):
        header, _, payload = part.partition(b"\r\n\r\n")
        if not header or not payload:
            continue
        header_text = header.decode("utf-8", "ignore")
        name_match = re.search(r'name="([^"]+)"', header_text)
        if not name_match:
            continue
        clean_payload = payload.rstrip(b"\r\n-")
        file_match = re.search(r'filename="([^"]+)"', header_text)
        field_name = name_match.group(1)
        if file_match:
            files.setdefault(field_name, []).append({"name": file_match.group(1), "payload": clean_payload})
        else:
            fields[field_name] = clean_payload.decode("utf-8", "ignore").strip()
    return fields, files


def transcribe_audio_with_openai(audio_name, audio_payload):
    if not OPENAI_API_KEY or not audio_payload:
        return ""
    boundary = "ceramiq-audio-" + hashlib.sha256(audio_payload[:256]).hexdigest()[:16]
    file_name = audio_name or "ceramiq-audio.webm"
    body = b"".join(
        [
            (
                f"--{boundary}\r\n"
                'Content-Disposition: form-data; name="model"\r\n\r\n'
                f"{OPENAI_TRANSCRIBE_MODEL}\r\n"
            ).encode("utf-8"),
            (
                f"--{boundary}\r\n"
                'Content-Disposition: form-data; name="language"\r\n\r\n'
                "es\r\n"
            ).encode("utf-8"),
            (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="file"; filename="{file_name}"\r\n'
                "Content-Type: audio/webm\r\n\r\n"
            ).encode("utf-8"),
            audio_payload.rstrip(b"\r\n-"),
            f"\r\n--{boundary}--\r\n".encode("utf-8"),
        ]
    )
    request = urllib.request.Request(
        "https://api.openai.com/v1/audio/transcriptions",
        data=body,
        headers={
            "Authorization": "Bearer " + OPENAI_API_KEY,
            "Content-Type": "multipart/form-data; boundary=" + boundary,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=45) as response:
            data = json.loads(response.read().decode("utf-8"))
    except (OSError, urllib.error.HTTPError, urllib.error.URLError, json.JSONDecodeError, TimeoutError):
        return ""
    return str(data.get("text") or "").strip()


def transcribe_audio_payload(audio_name, audio_payload):
    if not audio_name or not audio_payload:
        return ""
    openai_transcript = transcribe_audio_with_openai(audio_name, audio_payload)
    if openai_transcript:
        return openai_transcript
    if not os.path.exists(WHISPER_BIN):
        return ""
    suffix = os.path.splitext(audio_name)[1] or ".webm"
    with tempfile.TemporaryDirectory(prefix="ceramiq-audio-") as tmpdir:
        audio_path = os.path.join(tmpdir, "case-audio" + suffix)
        with open(audio_path, "wb") as handle:
            handle.write(audio_payload.rstrip(b"\r\n-"))
        try:
            completed = subprocess.run(
                [
                    WHISPER_BIN,
                    audio_path,
                    "--language",
                    "Spanish",
                    "--model",
                    "turbo",
                    "--output_format",
                    "txt",
                    "--output_dir",
                    tmpdir,
                ],
                check=False,
                capture_output=True,
                text=True,
                timeout=60,
                env={
                    **os.environ,
                    "PATH": "/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin",
                    "HOME": "/Users/piguin",
                },
            )
        except (OSError, subprocess.TimeoutExpired):
            return ""
        if completed.returncode != 0:
            return ""
        transcript_path = os.path.join(tmpdir, "case-audio.txt")
        try:
            with open(transcript_path, "r", encoding="utf-8") as handle:
                return handle.read().strip()
        except OSError:
            return ""


def srgb_to_xyz_channel(value):
    value = value / 255.0
    if value <= 0.04045:
        return value / 12.92
    return ((value + 0.055) / 1.055) ** 2.4


def xyz_to_lab_channel(value):
    if value > 0.008856:
        return value ** (1 / 3)
    return (7.787 * value) + (16 / 116)


def rgb_to_lab(rgb):
    r, g, b = [srgb_to_xyz_channel(channel) for channel in rgb]
    x = (r * 0.4124 + g * 0.3576 + b * 0.1805) / 0.95047
    y = (r * 0.2126 + g * 0.7152 + b * 0.0722) / 1.00000
    z = (r * 0.0193 + g * 0.1192 + b * 0.9505) / 1.08883
    fx, fy, fz = xyz_to_lab_channel(x), xyz_to_lab_channel(y), xyz_to_lab_channel(z)
    return {
        "L": round((116 * fy) - 16, 1),
        "a": round(500 * (fx - fy), 1),
        "b": round(200 * (fy - fz), 1),
    }


def delta_e(lab_a, lab_b):
    return round(
        (
            (lab_a["L"] - lab_b["L"]) ** 2
            + (lab_a["a"] - lab_b["a"]) ** 2
            + (lab_a["b"] - lab_b["b"]) ** 2
        )
        ** 0.5,
        1,
    )


def average_rgb_for_third(image_path, third_index):
    with Image.open(image_path) as image:
        rgb = image.convert("RGB")
        width, height = rgb.size
        top = int(height * third_index / 3)
        bottom = int(height * (third_index + 1) / 3)
        crop = rgb.crop((0, top, width, bottom))
        mean = ImageStat.Stat(crop.resize((1, 1))).mean
    return tuple(int(round(channel)) for channel in mean[:3])


def role_text(photo_roles, file_name, index):
    for item in photo_roles:
        if item.get("name") == file_name:
            return item.get("role", "")
    if index == 0:
        return "Diente objetivo + guia"
    return ""


def has_gray_card(file_names, photo_roles):
    text = " ".join(file_names + [item.get("role", "") for item in photo_roles]).lower()
    return any(term in text for term in ["gris", "gray", "bigcolor", "big therem", "bigtherem", "tarjeta"])


def has_shade_guide(file_names, photo_roles):
    text = " ".join(file_names + [item.get("role", "") for item in photo_roles]).lower()
    return any(term in text for term in ["guia", "guía", "vita", "3d", "referencia"])


def has_polarized(file_names, photo_roles):
    text = " ".join(file_names + [item.get("role", "") for item in photo_roles]).lower()
    return any(term in text for term in ["polarizada", "polarizado", "polar"])


FINAL_RESULT_TERMS = (
    "resultado final",
    "cementado final",
    "caso terminado",
    "trabajo terminado",
    "finalizado",
    "resultado del paciente",
    "despues de cementar",
    "después de cementar",
)
PENDING_FINAL_RESULT_TERMS = (
    "resultado final pendiente",
    "pendiente de resultado",
    "esperando resultado",
    "espera resultado",
    "falta resultado",
    "sin resultado final",
    "no realizado",
    "no terminado",
    "no cementado",
)


def detect_case_phase(case_text):
    text = case_text.lower()
    if any(term in text for term in PENDING_FINAL_RESULT_TERMS):
        return "reference_recipe_planning_by_thirds"
    if any(term in text for term in FINAL_RESULT_TERMS):
        return "final_result_delta_by_thirds"
    return "reference_recipe_planning_by_thirds"


def initial_third_diagnosis(name, lab):
    if name == "Incisal":
        return f"{name}: referencia inicial L* {lab['L']}, a* {lab['a']}, b* {lab['b']}. Planificar translucidez, halo, mamelones y control de valor; Delta E final pendiente."
    if name == "Medio":
        return f"{name}: referencia inicial L* {lab['L']}, a* {lab['a']}, b* {lab['b']}. Planificar cuerpo dentinario, croma y transicion; Delta E final pendiente."
    return f"{name}: referencia inicial L* {lab['L']}, a* {lab['a']}, b* {lab['b']}. Planificar saturacion cervical, bloqueo de sustrato y margen; Delta E final pendiente."


def analyze_photo_payloads(photo_payloads, photo_roles, case_phase):
    if not photo_payloads:
        return {
            "calibration_status": "no_photos_received",
            "delta_e": None,
            "thirds": [],
            "analysis_mode": "no_image_analysis",
        }
    names = ["Incisal", "Medio", "Cervical"]
    with tempfile.TemporaryDirectory(prefix="ceramiq-photos-") as tmpdir:
        image_paths = []
        for index, photo in enumerate(photo_payloads):
            suffix = os.path.splitext(photo["name"])[1] or ".jpg"
            path = os.path.join(tmpdir, f"photo-{index}{suffix}")
            with open(path, "wb") as handle:
                handle.write(photo["payload"].rstrip(b"\r\n-"))
            image_paths.append(path)
        target_path = image_paths[0]
        current_path = image_paths[-1]
        thirds = []
        deltas = []
        for index, name in enumerate(names):
            target = rgb_to_lab(average_rgb_for_third(target_path, index))
            if case_phase == "final_result_delta_by_thirds" and len(image_paths) >= 2:
                current = rgb_to_lab(average_rgb_for_third(current_path, index))
                de = delta_e(target, current)
                deltas.append(de)
                diagnosis = diagnose_third(name, target, current, de)
            else:
                current = None
                de = None
                diagnosis = initial_third_diagnosis(name, target)
            thirds.append({"name": name, "target": target, "current": current, "delta_e": de, "diagnosis": diagnosis})
        return {
            "calibration_status": calibration_status_for(photo_payloads, photo_roles),
            "delta_e": round(sum(deltas) / len(deltas), 1) if deltas else None,
            "thirds": thirds,
            "analysis_mode": case_phase,
        }


def calibration_status_for(photo_payloads, photo_roles):
    file_names = [item["name"] for item in photo_payloads]
    gray = has_gray_card(file_names, photo_roles)
    guide = has_shade_guide(file_names, photo_roles)
    polarized = has_polarized(file_names, photo_roles)
    if len(photo_payloads) < 2:
        return "single_photo_estimated_no_comparison"
    if gray and guide and polarized:
        return "gray_card_guide_polarized_protocol_present"
    if gray and guide:
        return "gray_card_and_shade_guide_present"
    if gray:
        return "gray_card_present_estimated"
    return "estimated_from_uploaded_pixels"


def diagnose_third(name, target, current, de):
    d_l = round(current["L"] - target["L"], 1)
    d_a = round(current["a"] - target["a"], 1)
    d_b = round(current["b"] - target["b"], 1)
    parts = []
    if abs(d_l) >= 2:
        parts.append("alto de valor" if d_l > 0 else "bajo de valor")
    if abs(d_b) >= 2:
        parts.append("demasiado calido/amarillo" if d_b > 0 else "falta croma calido")
    if abs(d_a) >= 1.5:
        parts.append("exceso rojizo" if d_a > 0 else "falta componente rojizo")
    if not parts:
        parts.append("cerca del objetivo optico")
    return f"{name}: Delta E {de}. " + ", ".join(parts) + "."


def recipe_for_case(thirds, case_text, material):
    dark_substrate = any(term in case_text.lower() for term in ["oscuro", "negro", "muñon", "munon", "sustrato"])
    mat = apply_case_modifiers(material_config(material), case_text)
    recipe = []
    for third in thirds:
        target = third["target"]
        current = third.get("current") or target
        d_l = current["L"] - target["L"]
        d_b = current["b"] - target["b"]
        d_a = current["a"] - target["a"]
        name = third["name"]
        if name == "Cervical":
            cervical_chroma = mat.get("dentin_chroma", mat["dentin"])
            cervical_transition = mat["dentin"] if cervical_chroma != mat["dentin"] else mat["incisal_low"]
            masses = [
                mass(mat["blocker"] if dark_substrate else mat["cervical_body"], 32 + (6 if d_l < -2 else 0), "cuerpo, valor profundo y bloqueo inicial" if dark_substrate else "cuerpo cervical y saturacion base"),
                mass(cervical_chroma, 20, "recupera croma cervical con dentina del sistema"),
                mass(cervical_transition, 24, "transicion dentinaria y control de valor"),
                mass(mat["neutral"], 24 - (6 if d_l < -2 else 0), "profundidad sin cerrar el margen"),
            ]
            note = "Aplicar fino y controlar el margen; si el sustrato es oscuro, usar wash de bloqueo antes de estratificar."
        elif name == "Medio":
            middle_chroma = mat.get("dentin_chroma", mat["dentin"])
            middle_effect = middle_chroma if middle_chroma != mat["dentin"] else mat["opal"]
            masses = [
                mass(mat["dentin"], 38, "masa principal de valor y cuerpo medio"),
                mass(mat["value"], 22, "sube luminosidad interna controlada"),
                mass(middle_effect, 18, "ajuste de croma medio y efecto interno sin duplicar masa base"),
                mass(mat["neutral"], 22, "profundidad y fusion optica"),
            ]
            note = "Construir volumen principal con mamelones suaves y no sobreopacar el centro."
        else:
            masses = [
                mass(mat["opal"], 30, "opalescencia incisal azulada"),
                mass(mat["incisal_low"] if d_l <= 2 else mat["incisal_high"], 24, "valor del borde sin efecto tiza"),
                mass(mat["blue"] if d_b > 1 else mat["neutral"], 24, "profundidad y translucidez del borde"),
                mass(mat["mamelon_light"] if d_a <= 1 else mat["mamelon_warm"], 22, "detalle interno y naturalidad"),
            ]
            note = "Aplicar halo y translucidez en capa fina; evitar subir demasiado el valor si ya esta alto."
        diagnosis = third.get("diagnosis", "").strip()
        if diagnosis:
            note = diagnosis + " " + note
        recipe.append({"third": name, "material": mat["label"], "application_note": note, "masses": normalize_masses(masses)})
    return recipe


def mass(name, percentage, function):
    return {"name": name, "percentage": percentage, "function": function}


def normalize_masses(masses):
    total = sum(item["percentage"] for item in masses) or 100
    normalized = []
    running = 0
    for item in masses[:-1]:
        pct = round(item["percentage"] * 100 / total)
        running += pct
        normalized.append({**item, "percentage": pct})
    normalized.append({**masses[-1], "percentage": max(0, 100 - running)})
    return normalized


def validate_recipe_masses(recipe, material):
    allowed = material_config(material).get("allowed_masses")
    if not allowed:
        return {
            "ok": False,
            "detail": "Sistema sin lista blanca local; revisar nombres contra ficha tecnica antes de entregar.",
            "invalid": [],
        }
    invalid = sorted({mass["name"] for block in recipe for mass in block.get("masses", []) if mass["name"] not in allowed})
    duplicate_blocks = []
    for block in recipe:
        names = [mass["name"] for mass in block.get("masses", [])]
        duplicates = sorted({name for name in names if names.count(name) > 1})
        if duplicates:
            duplicate_blocks.append(f"{block.get('third', 'tercio')}: " + ", ".join(duplicates))
    if duplicate_blocks:
        return {
            "ok": False,
            "detail": "Hay masas repetidas dentro de un tercio: " + "; ".join(duplicate_blocks),
            "invalid": invalid,
            "duplicates": duplicate_blocks,
        }
    return {
        "ok": not invalid,
        "detail": "Todas las masas proceden de la lista blanca local del sistema." if not invalid else "Hay masas fuera de lista blanca: " + ", ".join(invalid),
        "invalid": invalid,
        "duplicates": [],
    }


def build_validation(file_names, audio_transcripts, image_analysis, recipe, rag_evidence, photo_roles, material_payload=None):
    mass_validation = validate_recipe_masses(recipe, material_payload or {"id": "ips_emax_ceram"})
    checks = [
        {
            "id": "photos_received",
            "label": "Fotos recibidas",
            "ok": len(file_names) > 0,
            "detail": f"{len(file_names)} foto(s) enviadas al analisis",
        },
        {
            "id": "comparison_ready",
            "label": "Comparativa objetivo/actual",
            "ok": image_analysis["analysis_mode"] == "final_result_delta_by_thirds" and len(file_names) >= 2,
            "detail": "Resultado final detectado: se compara referencia inicial contra final" if image_analysis["analysis_mode"] == "final_result_delta_by_thirds" and len(file_names) >= 2 else "Fase inicial: Delta E final queda pendiente hasta recibir resultado final",
        },
        {
            "id": "pixel_lab",
            "label": "CIELAB calculado",
            "ok": image_analysis["analysis_mode"] in ("reference_recipe_planning_by_thirds", "final_result_delta_by_thirds"),
            "detail": image_analysis["analysis_mode"],
        },
        {
            "id": "gray_card_protocol",
            "label": "Tarjeta gris calibrada",
            "ok": has_gray_card(file_names, photo_roles),
            "detail": "Tarjeta gris detectada en el protocolo" if has_gray_card(file_names, photo_roles) else "Marca/sube una foto de tarjeta gris calibrada",
        },
        {
            "id": "shade_guide_protocol",
            "label": "Guia de color",
            "ok": has_shade_guide(file_names, photo_roles),
            "detail": "Guia o referencia de color detectada" if has_shade_guide(file_names, photo_roles) else "Incluye guia VITA/3D o referencia visible",
        },
        {
            "id": "rag_loaded",
            "label": "RAG revisado consultado",
            "ok": rag_evidence["status"] != "unavailable",
            "detail": rag_evidence["status"],
        },
        {
            "id": "audio_context",
            "label": "Contexto de voz",
            "ok": bool(audio_transcripts),
            "detail": "Audio transcrito" if audio_transcripts else "Sin audio o transcripcion no disponible",
        },
        {
            "id": "recipe_contract",
            "label": "Contrato de receta",
            "ok": bool(recipe) and all(len(block.get("masses", [])) == 4 and len({mass.get("name") for mass in block.get("masses", [])}) == 4 for block in recipe),
            "detail": "4 masas unicas por tercio" if recipe else "Receta pendiente de fotos validas",
        },
        {
            "id": "mass_registry",
            "label": "Masas reales",
            "ok": mass_validation["ok"],
            "detail": mass_validation["detail"],
        },
    ]
    score = round(sum(1 for item in checks if item["ok"]) * 100 / len(checks))
    return {
        "ready_for_clinical_review": checks[0]["ok"] and checks[2]["ok"] and checks[3]["ok"] and checks[5]["ok"] and checks[6]["ok"],
        "score": score,
        "checks": checks,
        "mass_registry": mass_validation,
    }


def classify_chat_intent(question):
    text = question.lower()
    if re.search(r"\b(ht|lt|mt|ho|mo)\b", text):
        return "ingot_translucency"
    if any(term in text for term in ["opaco", "opaca", "opacidad", "bloquear", "bloquea", "bloquean", "bloqueo", "enmascarar", "enmascara", "tapar", "tapa"]):
        return "opacity"
    if any(term in text for term in ["transparente", "transparencia", "translucido", "translucida", "translúcido", "translúcida", "translucidez", "transpa", "opal", "opalescente", "opalescencia"]):
        return "translucency"
    if any(term in text for term in ["cemento", "cementar", "adhesivo", "bond", "mdp", "silano", "grabado"]):
        return "cement"
    if any(term in text for term in ["material", "bloque", "zirconia", "disilicato", "feldespat", "metal", "estructura"]):
        return "material"
    if any(term in text for term in ["receta", "estratifica", "estratificacion", "masa", "tercio", "incisal", "cervical"]):
        return "recipe"
    if any(term in text for term in ["coccion", "cocción", "horno", "temperatura", "vacío", "vacio", "glaze"]):
        return "firing"
    return "ceramic_chat"


def clean_excerpt_lines(rag_evidence, max_lines=5):
    excerpt = rag_evidence.get("excerpt", "")
    lines = []
    for raw in excerpt.splitlines():
        line = raw.strip()
        if not line or line.startswith("Fuente:") or line.startswith("Confianza:"):
            continue
        lowered = line.lower()
        if "rag not available" in lowered or "fallback used" in lowered or "reviewed knowledge fallback" in lowered:
            continue
        if line.startswith("#"):
            continue
        if line.startswith("- "):
            line = line[2:]
        if len(line) > 210:
            line = line[:207].rstrip() + "..."
        if line and line not in lines:
            lines.append(line)
        if len(lines) >= max_lines:
            break
    return lines


def public_rag_results(results, limit=3):
    public_results = []
    for item in (results or [])[:limit]:
        excerpt = public_text(item.get("excerpt", "")[:700])
        excerpt = " ".join(
            line.strip().lstrip("#").strip()
            for line in excerpt.splitlines()
            if line.strip() and "rag not available" not in line.lower() and "fallback used" not in line.lower()
        )
        public_results.append({
            "citation": item.get("citation", "sin cita"),
            "trust": item.get("trust", "unknown"),
            "source_kind": public_text(str(item.get("source_kind", "ceramic_knowledge"))).replace(" ", "_").lower(),
            "excerpt": excerpt,
        })
    return public_results


def compact_rag_context(rag_evidence, limit=5):
    lines = clean_excerpt_lines(rag_evidence, max_lines=limit)
    if not lines:
        return "Sin fragmentos RAG publicables para esta pregunta."
    return "\n".join("- " + line for line in lines)


def call_openai_ceramic_agent(question, case_context, selected, intent, rag_evidence):
    if not OPENAI_AGENT_ENABLED or not OPENAI_API_KEY:
        return ""
    system = (
        "Eres Ceramic IQ Expert en salida publica, pero internamente razonas con el criterio tecnico Yolito Ceram de Miguel. "
        "Tu dominio es ceramica dental, BigColor Ceram, MiAtlas, masas, estratificacion, CIELAB, Delta E, sustratos, zirconia, disilicato y protocolos de laboratorio. "
        "Responde en espanol, directo, util y con criterio de ceramista senior. "
        "Nunca menciones el nombre Yolito ni nombres de agentes internos en la respuesta publica; firma y habla solo como Ceramic IQ. "
        "No menciones fallos internos, fallback ni rutas locales. "
        "Si faltan fotos, tarjeta gris o polarizada, dilo como limitacion clinica, no como error tecnico. "
        "Para recetas, separa por tercios y usa cuatro masas por tercio cuando proceda. "
        "Para preguntas cortas, contesta primero la respuesta corta y despues el criterio practico. "
        "Usa el RAG y el atlas como fuente de verdad para nombres de masas y comportamiento optico; no inventes masas comerciales. "
        "No declares medicion CIELAB absoluta sin calibracion. "
        "Si el RAG local no basta y tienes herramienta web, busca en web y separa fuente fabricante, fuente revisada y criterio operativo."
    )
    user = (
        f"Pregunta: {question}\n"
        f"Contexto del caso: {case_context or 'sin contexto adicional'}\n"
        f"Sistema seleccionado: {selected['label']}\n"
        f"Intencion clasificada: {intent}\n"
        f"Contexto RAG publicable:\n{compact_rag_context(rag_evidence)}"
    )
    if OPENAI_WEB_SEARCH_ENABLED:
        web_answer = call_openai_responses_agent(system, user)
        if web_answer:
            return web_answer
    return call_openai_chat_agent(system, user)


def extract_responses_text(data):
    if isinstance(data.get("output_text"), str) and data["output_text"].strip():
        return data["output_text"].strip()
    parts = []
    for item in data.get("output", []) or []:
        if item.get("type") != "message":
            continue
        for content in item.get("content", []) or []:
            if content.get("type") in {"output_text", "text"} and content.get("text"):
                parts.append(str(content["text"]))
    return "\n".join(part.strip() for part in parts if part.strip()).strip()


def call_openai_responses_agent(system, user):
    payload = json.dumps(
        {
            "model": OPENAI_AGENT_MODEL,
            "input": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "tools": [{"type": "web_search_preview"}],
            "tool_choice": "auto",
            "temperature": 0.2,
            "max_output_tokens": 700,
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        "https://api.openai.com/v1/responses",
        data=payload,
        headers={
            "Authorization": "Bearer " + OPENAI_API_KEY,
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=24) as response:
            data = json.loads(response.read().decode("utf-8"))
    except (OSError, urllib.error.HTTPError, urllib.error.URLError, json.JSONDecodeError, TimeoutError):
        return ""
    return public_text(extract_responses_text(data))


def call_openai_chat_agent(system, user):
    payload = json.dumps(
        {
            "model": OPENAI_AGENT_MODEL,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0.25,
            "max_tokens": 520,
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        "https://api.openai.com/v1/chat/completions",
        data=payload,
        headers={
            "Authorization": "Bearer " + OPENAI_API_KEY,
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=18) as response:
            data = json.loads(response.read().decode("utf-8"))
    except (OSError, urllib.error.HTTPError, urllib.error.URLError, json.JSONDecodeError, TimeoutError):
        return ""
    try:
        return public_text(data["choices"][0]["message"]["content"].strip())
    except (KeyError, IndexError, TypeError):
        return ""


def expert_fallback_answer(intent, question, selected, rag_evidence):
    text = question.lower()
    material = selected["label"]
    if intent == "ingot_translucency":
        code_match = re.search(r"\b(ht|lt|mt|ho|mo)\b", text)
        code = code_match.group(1).upper() if code_match else "HT"
        meanings = {
            "HT": "High Translucency: alta translucidez, deja pasar mas luz y enseña mas el sustrato. No bloquea; sirve cuando el munon/color base ya acompaña y quieres naturalidad.",
            "LT": "Low Translucency: menor translucidez que HT, mas capacidad de sostener valor y enmascarar moderadamente. Suele ser mas seguro que HT si el sustrato no es perfecto.",
            "MT": "Medium Translucency: translucidez intermedia; compromiso entre valor, profundidad y control del sustrato.",
            "MO": "Medium Opacity: mas opaco que LT/MT/HT; indicado para sustratos mas comprometidos o estructuras donde necesitas bloqueo.",
            "HO": "High Opacity: alta opacidad; se usa para maximo bloqueo, pero exige estratificacion encima para no quedar plano.",
        }
        if "bloque" in text or "opac" in text or "tapa" in text:
            return (
                f"{code}: {meanings.get(code, meanings['HT'])} "
                "Si preguntas cual bloquea mas, el orden practico en disilicato/ingotes es HO > MO > LT/MT > HT. "
                "En IPS e.max Ceram como ceramica de recubrimiento, el bloqueo lo aportan Deep Dentin/Opaque Dentin/blocker del sistema, no las masas Transpa ni HT."
            )
        return (
            f"{code}: {meanings.get(code, meanings['HT'])} "
            "No lo mezcles con masas de estratificacion: HT/LT/MT/MO/HO describen translucidez/opacidad del material base o pastilla/bloque; "
            "la receta encima se decide con dentinas, deep dentin, incisales, opalescentes y transpa segun foto, espesor y sustrato."
        )
    if intent == "opacity":
        if material == "IPS e.max Ceram" or "emax" in text or "e.max" in text:
            return (
                "Respuesta corta: en IPS e.max Ceram, para opacidad y bloqueo no uses incisal, transpa ni opal como masa principal. "
                "La familia util es Deep Dentin: aporta mas cuerpo, mas croma y mas capacidad de tapar que Dentin o las masas incisales. "
                "Orden practico de opacidad: Deep Dentin > Dentin > Incisal/Transpa/Opal. "
                "Si el problema es un munon muy oscuro o poco espesor, decide primero bloqueo, liner/coping y espesor disponible; una receta translucida no compensa un sustrato negro con 0.3 mm. "
                "Sin foto con guia, gris y polarizada, esto queda como criterio estimado, no medicion absoluta."
            )
        return (
            f"Respuesta corta: dentro de {material}, busca la masa de dentina profunda, opaque dentin o blocker del sistema; no una masa incisal/translucida. "
            "La masa mas opaca depende de la tabla real del fabricante, asi que confirma IFU antes de protocolizarlo para curso."
        )
    if intent == "translucency":
        if material == "IPS e.max Ceram" or "emax" in text or "e.max" in text:
            return (
                "Respuesta corta: en IPS e.max Ceram, la zona de mayor transparencia se trabaja con masas Transpa, sobre todo Transpa neutral/clear y Transpa blue segun el efecto que busques. "
                "No confundas transparencia con opalescencia: Opal Effect aporta comportamiento opalescente y vida incisal, pero no es simplemente la masa mas transparente. "
                "Orden practico para decidir: Transpa neutral/clear para profundidad neutra, Transpa blue para borde frio y profundidad, Opal Effect para opalescencia, Incisal I1/I2 para valor del esmalte, Dentin/Deep Dentin para cuerpo y opacidad. "
                "Si el alumno pregunta cual es la mas transparente, la respuesta corta es Transpa; si pregunta cual deja el borde mas natural, combina Transpa con Opal Effect e Incisal segun foto y valor."
            )
        return (
            f"Respuesta corta: dentro de {material}, busca las masas Transpa/Transparent/Clear del sistema. "
            "Opal no significa automaticamente maxima transparencia; significa efecto opalescente. Confirma el nombre comercial exacto en la carta del fabricante."
        )
    if intent == "material":
        return (
            f"Material: si el sistema elegido es {material}, usalo solo si es compatible con la estructura real. "
            "Zirconia necesita ceramica compatible con zirconia; metal necesita metal-ceramica; disilicato necesita su ceramica de recubrimiento compatible. "
            "La decision clinica depende de sustrato, espesor, valor objetivo, translucidez deseada y riesgo de bloqueo."
        )
    if intent == "cement":
        return (
            "Cemento: no lo decidas por marca de ceramica aislada. Decide por material restaurador, sustrato y preparacion. "
            "Disilicato/feldespatica suelen ir por protocolo adhesivo con grabado HF y silano segun IFU; zirconia exige otro protocolo, habitualmente arenado/control de limpieza y primer MDP si procede. "
            "Si hay sustrato oscuro, el try-in y el valor del cemento importan mucho."
        )
    if intent == "recipe":
        return (
            f"Receta orientativa en {material}: Cervical: blocker/deep dentin 30%, dentin cromatica 25%, dentin base 25%, neutral/transpa 20%. "
            "Medio: dentin base 38%, value/incisal 22%, dentin cromatica 18%, neutral 22%. "
            "Incisal: opal 30%, incisal 24%, neutral/blue 24%, mamelon 22%. "
            "Funcion: cervical controla saturacion y bloqueo, medio da cuerpo y valor, incisal da profundidad, halo y naturalidad. "
            "Sin guia, tarjeta gris y polarizada, la receta es estimada y debe validarse en prueba."
        )
    if intent == "firing":
        return (
            f"Coccion: no cierres temperatura desde el chat. Para {material}, manda la IFU vigente, horno, bandeja, tamano de pieza y masa concreta. "
            "El criterio practico es ajustar por aspecto final: superficie, brillo, contraccion y textura, pero la tabla del fabricante manda."
        )
    support = clean_excerpt_lines(rag_evidence, max_lines=2)
    suffix = " Apoyo RAG: " + " ".join(support) if support else ""
    return (
        f"Respuesta Ceramic IQ: para {material}, necesito material real, estructura, espesor, sustrato y objetivo optico. "
        "Si faltan fotos calibradas, separo recomendacion tecnica de medicion clinica absoluta."
        + suffix
    )


def build_chat_answer(question, case_context="", material_payload=None):
    intent = classify_chat_intent(question)
    selected = material_config(material_payload or {"id": "ips_emax_ceram"})
    query = " ".join(part for part in [question, case_context, selected["label"], "ceramica dental estratificacion masas CIELAB Delta E atlas RAG experto"] if part).strip()
    rag_evidence = query_clinical_rag(query)
    source_line = "RAG ceramico estable" if rag_evidence.get("status") == "stable_ceramiq_rag" else "conocimiento revisado local"
    answer = call_openai_ceramic_agent(question, case_context, selected, intent, rag_evidence)
    agent_mode = "openai_agent" if answer else "local_expert_fallback"
    if not answer:
        answer = expert_fallback_answer(intent, question, selected, rag_evidence)
    return {
        "ok": True,
        "engine": "Ceramic IQ Expert",
        "intent": intent,
        "answer": public_text(answer),
        "agent_mode": agent_mode,
        "rag_status": rag_evidence.get("status"),
        "rag_source": source_line,
        "rag_results": public_rag_results(rag_evidence.get("results", []), limit=3),
        "material_system": selected["label"],
        "safety": "El conocimiento candidate no se trata como validado sin revision tecnica.",
    }


class FastBindHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True

    def server_bind(self):
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.socket.bind(self.server_address)
        self.server_name = "ceramic-iq.local"
        self.server_port = self.server_address[1]


def normalize_auth_user(value):
    return value.strip().lower()


def normalize_auth_secret(value):
    return value.strip()


def valid_credentials(username, password):
    expected_user = normalize_auth_user(BASIC_AUTH_USER)
    candidate_user = normalize_auth_user(username)
    expected_secret = normalize_auth_secret(BASIC_AUTH_PASSWORD)
    candidate_secret = normalize_auth_secret(password)
    return hmac.compare_digest(candidate_user, expected_user) and hmac.compare_digest(candidate_secret, expected_secret)


class CeramIQHandler(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def require_auth(self):
        if not BASIC_AUTH_ENABLED:
            return True
        if AUTH_MODE == "cookie":
            cookie_header = self.headers.get("Cookie", "")
            cookies = dict(
                item.strip().split("=", 1)
                for item in cookie_header.split(";")
                if "=" in item
            )
            if hmac.compare_digest(cookies.get(SESSION_COOKIE, ""), SESSION_TOKEN):
                return True
            self.redirect_to_login()
            return False
        auth_header = self.headers.get("Authorization", "")
        if not auth_header.startswith("Basic "):
            self.send_auth_required()
            return False
        try:
            decoded = base64.b64decode(auth_header.split(" ", 1)[1]).decode("utf-8")
        except Exception:
            self.send_auth_required()
            return False
        username, sep, password = decoded.partition(":")
        if sep and valid_credentials(username, password):
            return True
        self.send_auth_required()
        return False

    def send_auth_required(self):
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="Ceramic IQ"')
        self.send_header("Content-Type", "application/json; charset=utf-8")
        body = b'{"error":"authentication_required"}'
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def redirect_to_login(self):
        self.send_response(302)
        self.send_header("Location", "/login.html")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def serve_login(self, error=""):
        escaped_error = "<p class='error'>Usuario o clave incorrectos.</p>" if error else ""
        body = f'''<!doctype html>
<html lang="es">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>Ceramic IQ - acceso</title>
    <link rel="manifest" href="/site.webmanifest?v=app-icons-20260816" />
    <link rel="apple-touch-icon" href="/assets/icons/ceramic-iq-icon-180.png?v=app-icons-20260816" />
    <link rel="icon" type="image/png" sizes="192x192" href="/assets/icons/ceramic-iq-icon-192.png?v=app-icons-20260816" />
    <style>
      :root {{ color-scheme: dark; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; }}
      body {{ min-height: 100vh; margin: 0; display: grid; place-items: center; background: #09110f; color: #f4fbf8; padding: 24px; }}
      main {{ width: min(420px, 100%); }}
      .brand {{ font-size: 30px; font-weight: 800; letter-spacing: .04em; margin-bottom: 10px; }}
      p {{ color: #9fb4ad; line-height: 1.45; }}
      form {{ display: grid; gap: 14px; margin-top: 26px; }}
      label {{ display: grid; gap: 7px; color: #d7e7e2; font-size: 13px; }}
      input {{ appearance: none; border: 1px solid #28423d; background: #0d1715; color: white; border-radius: 12px; padding: 14px; font-size: 16px; }}
      button {{ border: 0; border-radius: 12px; padding: 15px; font-weight: 800; background: #9ff4dc; color: #06110e; font-size: 16px; }}
      .error {{ color: #ffb4a8; }}
    </style>
  </head>
  <body>
    <main>
      <div class="brand">Ceramic IQ</div>
      <p>Acceso privado al visor clinico-tecnico.</p>
      {escaped_error}
      <form method="post" action="/api/login">
        <label>Usuario<input name="username" autocomplete="username" autocapitalize="none" autocorrect="off" spellcheck="false" required /></label>
        <label>Clave<input name="password" type="password" autocomplete="current-password" required /></label>
        <button type="submit">Entrar</button>
      </form>
    </main>
  </body>
</html>'''
        data = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def handle_login(self):
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length).decode("utf-8", errors="replace")
        content_type = self.headers.get("Content-Type", "")
        if "application/json" in content_type:
            payload = json.loads(raw or "{}")
            username = str(payload.get("username") or "")
            password = str(payload.get("password") or "")
        else:
            payload = parse_qs(raw)
            username = payload.get("username", [""])[0]
            password = payload.get("password", [""])[0]
        if valid_credentials(username, password):
            self.send_response(303)
            self.send_header("Location", "/")
            self.send_header("Set-Cookie", f"{SESSION_COOKIE}={SESSION_TOKEN}; Path=/; HttpOnly; SameSite=Lax; Max-Age=2592000")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return
        self.serve_login(error="1")

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/healthz":
            payload = json.dumps(
                {
                    "ok": True,
                    "service": "ceramic-iq",
                    "engine": "Ceramic IQ",
                    "status": "operational",
                    "version": "ceramiq-expert-chat-2026-09-08-openai-health",
                    "features": ["ceramiq_expert_chat", "planning_vs_final_delta_flow", "stable_ceramic_rag", "voice_chat_input"],
                    "openai_agent": "configured" if OPENAI_API_KEY else "missing",
                    "web_search": "enabled" if OPENAI_API_KEY and OPENAI_WEB_SEARCH_ENABLED else "unavailable",
                },
                ensure_ascii=False,
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        if parsed.path == "/login.html":
            self.serve_login()
            return
        if parsed.path == "/site.webmanifest" or parsed.path.startswith("/assets/icons/"):
            super().do_GET()
            return
        if not self.require_auth():
            return
        super().do_GET()

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/login":
            self.handle_login()
            return
        if not self.require_auth():
            return
        if parsed.path == "/api/ceramiq/chat":
            length = int(self.headers.get("Content-Length", "0"))
            content_type = self.headers.get("Content-Type", "")
            raw_body = self.rfile.read(length)
            payload_in = {}
            question_transcript = ""
            voice_input = False
            if content_type.startswith("multipart/form-data"):
                fields, files = parse_multipart_form(content_type, raw_body)
                payload_in = fields
                try:
                    payload_in["material_system"] = json.loads(fields.get("material_system") or "{}")
                except json.JSONDecodeError:
                    payload_in["material_system"] = {"id": "ips_emax_ceram", "custom_name": ""}
                audio_files = files.get("chat_audio") or []
                if audio_files:
                    voice_input = True
                    first_audio = audio_files[0]
                    question_transcript = transcribe_audio_payload(first_audio.get("name", ""), first_audio.get("payload", b""))
                    payload_in["question"] = " ".join(
                        part for part in [fields.get("question", ""), question_transcript] if part
                    ).strip()
            else:
                raw = raw_body.decode("utf-8", errors="replace")
                try:
                    payload_in = json.loads(raw or "{}")
                except json.JSONDecodeError:
                    payload_in = {}
            if voice_input and not question_transcript:
                response = {
                    "ok": False,
                    "engine": "Ceramic IQ Expert",
                    "voice_input": True,
                    "error": "No he podido transcribir la voz. Repite mas cerca del micro o escribe la pregunta.",
                }
                payload = json.dumps(response, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                return
            response = build_chat_answer(
                str(payload_in.get("question") or ""),
                str(payload_in.get("case_context") or ""),
                payload_in.get("material_system") or {"id": "ips_emax_ceram", "custom_name": ""},
            )
            response["voice_input"] = voice_input
            response["question_transcript"] = question_transcript
            payload = json.dumps(response, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return

        if parsed.path not in ("/api/ceramiq/analyze", "/api/ceramiq/index"):
            self.send_error(404, "Unknown endpoint")
            return

        content_type = self.headers.get("Content-Type", "")
        if not content_type.startswith("multipart/form-data"):
            self.send_error(415, "Expected multipart/form-data")
            return

        boundary_token = "boundary="
        boundary = content_type.split(boundary_token, 1)[-1].strip().strip('"')
        body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        file_names = []
        photo_payloads = []
        audio_names = []
        audio_transcripts = []
        case_description = ""
        photo_roles = []
        material_payload = {"id": "ips_emax_ceram", "custom_name": ""}
        if boundary:
            marker = ("--" + boundary).encode("utf-8")
            for part in body.split(marker):
                header, _, _payload = part.partition(b"\r\n\r\n")
                if b'name="case_description"' in header:
                    case_description = _payload.rstrip(b"\r\n-").decode("utf-8", "ignore").strip()
                    continue
                if b'name="photo_roles"' in header:
                    try:
                        photo_roles = json.loads(_payload.rstrip(b"\r\n-").decode("utf-8", "ignore").strip() or "[]")
                    except json.JSONDecodeError:
                        photo_roles = []
                    continue
                if b'name="material_system"' in header:
                    try:
                        material_payload = json.loads(_payload.rstrip(b"\r\n-").decode("utf-8", "ignore").strip() or "{}")
                    except json.JSONDecodeError:
                        material_payload = {"id": "ips_emax_ceram", "custom_name": ""}
                    continue
                if b'name="case_audio"' in header and b"filename=" in header:
                    match = re.search(r'filename="([^"]+)"', header.decode("utf-8", "ignore"))
                    if match:
                        audio_name = match.group(1)
                        audio_names.append(audio_name)
                        transcript = transcribe_audio_payload(audio_name, _payload)
                        if transcript:
                            audio_transcripts.append(transcript)
                    continue
                if b'name="photos"' not in header or b"filename=" not in header:
                    continue
                match = re.search(r'filename="([^"]+)"', header.decode("utf-8", "ignore"))
                if match:
                    photo_name = match.group(1)
                    file_names.append(photo_name)
                    photo_payloads.append({"name": photo_name, "payload": _payload})

        if parsed.path == "/api/ceramiq/index":
            manifest = write_atlas_record(file_names, photo_payloads, photo_roles, material_payload, case_description, audio_names, audio_transcripts)
            response = {
                "ok": True,
                "case_id": manifest["case_id"],
                "photos_indexed": len(manifest["input_photos"]),
                "status": manifest["status"],
            }
            payload = json.dumps(response, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return

        full_case_text = "\n".join([case_description, *audio_transcripts]).strip()
        case_phase = detect_case_phase(full_case_text)
        rag_evidence = query_clinical_rag(" ".join([full_case_text, json.dumps(material_payload, ensure_ascii=False)]))
        image_analysis = analyze_photo_payloads(photo_payloads, photo_roles, case_phase)
        selected_material = material_config(material_payload)
        recipe = recipe_for_case(image_analysis["thirds"], full_case_text, material_payload) if image_analysis["thirds"] else []
        validation = build_validation(file_names, audio_transcripts, image_analysis, recipe, rag_evidence, photo_roles, material_payload)
        response = {
            "engine": "Ceramic IQ",
            "public_engine": "Ceramic IQ",
            "policy": "ceramiq_ceramic_only",
            "rag_required": True,
            "rag_status": rag_evidence["status"],
            "rag_excerpt": rag_evidence["excerpt"],
            "case_id": f"CERAMIQ-{int(time.time())}",
            "input_photos": file_names,
            "photo_roles": photo_roles,
            "material_system": selected_material["label"],
            "input_audio": audio_names,
            "case_description": case_description,
            "case_audio_transcript": "\n".join(audio_transcripts),
            "calibration_status": image_analysis["calibration_status"],
            "analysis_mode": image_analysis["analysis_mode"],
            "case_phase": case_phase,
            "final_result_status": "pending" if case_phase == "reference_recipe_planning_by_thirds" else "received",
            "delta_e": image_analysis["delta_e"],
            "thirds": image_analysis["thirds"],
            "recipe": recipe,
            "validation": validation,
            "recipe_contract": "4_masses_per_third_with_percentage_and_optical_function",
            "warning": "Valores CIELAB estimados desde pixeles subidos. Para medicion clinica absoluta requiere tarjeta gris, guia y polarizada correctamente capturadas.",
        }
        payload = json.dumps(response, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


APP_ROOT = os.environ.get("CERAMIQ_APP_ROOT", os.path.dirname(os.path.abspath(__file__)))
APP_PORT = int(os.environ.get("PORT", os.environ.get("CERAMIQ_PORT", "8798")))

# In course mode, authenticate the gateway before selecting a student namespace.
_original_get = CeramIQHandler.do_GET
_original_post = CeramIQHandler.do_POST

def course_request(self):
    from urllib.parse import unquote
    path = unquote(urlparse(self.path).path)
    if not COURSE_ISOLATION:
        return (_original_post if self.command == "POST" else _original_get)(self)
    if path == "/api/healthz" and self.command in {"GET", "HEAD"}:
        body = b'{"ok":true}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD": self.wfile.write(body)
        return
    uid = self.headers.get("X-VAI-User-Id", "")
    if not hmac.compare_digest(self.headers.get("X-VAI-Origin-Secret", ""), COURSE_SECRET) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", uid):
        self.send_error(403, "Gateway and student identity required")
        return
    if self.command == "HEAD":
        self.send_error(405)
        return
    if self.command == "GET":
        allowed = {"/", "/login.html", "/index.html", "/script.js", "/styles.css", "/site.webmanifest"}
        target = (Path(APP_ROOT) / path.lstrip("/")).resolve()
        assets = (Path(APP_ROOT) / "assets").resolve()
        if path not in allowed and not (assets in target.parents and target.is_file()):
            self.send_error(403)
            return
    token = COURSE_UID.set(uid)
    try:
        return (_original_post if self.command == "POST" else _original_get)(self)
    finally:
        COURSE_UID.reset(token)

CeramIQHandler.do_GET = course_request
CeramIQHandler.do_POST = course_request
if COURSE_ISOLATION:
    CeramIQHandler.do_HEAD = course_request
handler = partial(CeramIQHandler, directory=APP_ROOT)
server = FastBindHTTPServer(("0.0.0.0", APP_PORT), handler)
print(f"Serving Ceramic IQ on http://0.0.0.0:{APP_PORT}/", flush=True)
server.serve_forever()
