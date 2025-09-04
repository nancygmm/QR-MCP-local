import os
import io
import re
import base64
import uuid
from pathlib import Path
from typing import Optional, List, Dict, Any

from dotenv import load_dotenv
load_dotenv()

import qrcode
from qrcode.constants import ERROR_CORRECT_L, ERROR_CORRECT_M, ERROR_CORRECT_Q, ERROR_CORRECT_H
from PIL import Image

_DECODER = None
try:
    from pyzbar.pyzbar import decode as zbar_decode
    _DECODER = "pyzbar"
except Exception:
    _DECODER = None

try:
    import cv2
except Exception:
    cv2 = None 

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("qr-mcp")

BASE_DIR = Path(__file__).parent.resolve()
OUT_DIR = BASE_DIR / "storage" / "qr"
OUT_DIR.mkdir(parents=True, exist_ok=True)

EC_MAP = {
    "L": ERROR_CORRECT_L,
    "M": ERROR_CORRECT_M,
    "Q": ERROR_CORRECT_Q,
    "H": ERROR_CORRECT_H,
}

def _sanitize_filename(name: str) -> str:
    name = re.sub(r"[^a-zA-Z0-9._-]+", "_", name)
    if not name:
        name = uuid.uuid4().hex[:8]
    if not name.endswith(".png"):
        name += ".png"
    return name

def _ensure_png_path(filename: Optional[str], prefix: str = "qr") -> Path:
    if filename:
        return OUT_DIR / _sanitize_filename(filename)
    return OUT_DIR / f"{prefix}_{uuid.uuid4().hex[:8]}.png"

def _mk_qr_image(
    data: str,
    box_size: int = 10,
    border: int = 4,
    error_correction: str = "M",
    fill_color: str = "black",
    back_color: str = "white",
) -> Image.Image:
    ec = EC_MAP.get(error_correction.upper(), ERROR_CORRECT_M)
    qr = qrcode.QRCode(
        version=None,
        error_correction=ec,
        box_size=box_size,
        border=border,
    )
    qr.add_data(data)
    qr.make(fit=True)
    img = qr.make_image(fill_color=fill_color, back_color=back_color)
    return img

def _save_and_optionally_b64(img: Image.Image, path: Path, return_b64: bool = False) -> Dict[str, Any]:
    img.save(path)
    result: Dict[str, Any] = {"path": str(path)}
    if return_b64:
        with io.BytesIO() as buf:
            img.save(buf, format="PNG")
            result["bytes"] = base64.b64encode(buf.getvalue()).decode("utf-8")
    return result

def _decode_with_pyzbar(pil_img: Image.Image) -> List[str]:
    decoded = zbar_decode(pil_img)
    return [d.data.decode("utf-8", errors="replace") for d in decoded]

def _decode_with_opencv(image_path: str) -> List[str]:
    if cv2 is None:
        return []
    im = cv2.imread(image_path)
    if im is None:
        return []
    detector = cv2.QRCodeDetector()
    try:
        retval, decoded_info, points, _ = detector.detectAndDecodeMulti(im)
        if retval and decoded_info:
            return [s for s in decoded_info if s]
    except Exception:
        data, pts, _ = detector.detectAndDecode(im)
        return [data] if data else []
    return []

def _looks_like_url(s: str) -> bool:
    return bool(re.match(r"^https?://", s, re.IGNORECASE))

def _wifi_payload(ssid: str, password: str, auth: str = "WPA", hidden: bool = False) -> str:
    auth = (auth or "WPA").upper()
    if auth not in ("WPA", "WEP", "NOPASS"):
        auth = "WPA"
    hidden_flag = "true" if hidden else "false"
    return f"WIFI:T:{auth};S:{ssid};P:{password};H:{hidden_flag};;"

def _vcard_payload(
    full_name: str,
    org: Optional[str] = None,
    title: Optional[str] = None,
    phone: Optional[str] = None,
    email: Optional[str] = None,
    url: Optional[str] = None,
) -> str:
    lines = [
        "BEGIN:VCARD",
        "VERSION:3.0",
        f"N:{full_name};;;;",
        f"FN:{full_name}",
    ]
    if org:
        lines.append(f"ORG:{org}")
    if title:
        lines.append(f"TITLE:{title}")
    if phone:
        lines.append(f"TEL;TYPE=CELL:{phone}")
    if email:
        lines.append(f"EMAIL;TYPE=INTERNET:{email}")
    if url:
        lines.append(f"URL:{url}")
    lines.append("END:VCARD")
    return "\n".join(lines)

@mcp.tool(name="qr.generate_text", title="QR desde texto")
def qr_generate_text(
    text: str,
    box_size: int = 10,
    border: int = 4,
    error_correction: str = "M",
    fill_color: str = "black",
    back_color: str = "white",
    filename: Optional[str] = None,
    return_base64: bool = False,
) -> dict[str, Any]:
    if not isinstance(text, str) or not text.strip():
        return {"error": "Parámetro 'text' es requerido."}
    img = _mk_qr_image(text.strip(), box_size, border, error_correction, fill_color, back_color)
    out_path = _ensure_png_path(filename, prefix="text")
    return _save_and_optionally_b64(img, out_path, return_b64=return_base64)

@mcp.tool(name="qr.generate_url", title="QR desde URL")
def qr_generate_url(
    url: str,
    box_size: int = 10,
    border: int = 4,
    error_correction: str = "M",
    fill_color: str = "black",
    back_color: str = "white",
    filename: Optional[str] = None,
    return_base64: bool = False,
) -> dict[str, Any]:
    if not isinstance(url, str) or not _looks_like_url(url.strip()):
        return {"error": "Se esperaba una URL válida que inicie con http:// o https://"}
    return qr_generate_text(
        url.strip(),
        box_size=box_size,
        border=border,
        error_correction=error_correction,
        fill_color=fill_color,
        back_color=back_color,
        filename=filename,
        return_base64=return_base64,
    )

@mcp.tool(name="qr.generate_wifi", title="QR WiFi")
def qr_generate_wifi(
    ssid: str,
    password: str,
    auth: str = "WPA",
    hidden: bool = False,
    box_size: int = 10,
    border: int = 4,
    error_correction: str = "M",
    fill_color: str = "black",
    back_color: str = "white",
    filename: Optional[str] = None,
    return_base64: bool = False,
) -> dict[str, Any]:
    if not ssid:
        return {"error": "Parámetro 'ssid' es requerido."}
    if auth.upper() != "NOPASS" and not password:
        return {"error": "Para WPA/WEP se requiere 'password'."}
    payload = _wifi_payload(ssid, password or "", auth, hidden)
    return qr_generate_text(
        payload,
        box_size=box_size,
        border=border,
        error_correction=error_correction,
        fill_color=fill_color,
        back_color=back_color,
        filename=filename,
        return_base64=return_base64,
    )

@mcp.tool(name="qr.generate_vcard", title="QR vCard")
def qr_generate_vcard(
    full_name: str,
    org: Optional[str] = None,
    title: Optional[str] = None,
    phone: Optional[str] = None,
    email: Optional[str] = None,
    url: Optional[str] = None,
    box_size: int = 10,
    border: int = 4,
    error_correction: str = "M",
    fill_color: str = "black",
    back_color: str = "white",
    filename: Optional[str] = None,
    return_base64: bool = False,
) -> dict[str, Any]:
    if not full_name:
        return {"error": "Parámetro 'full_name' es requerido."}
    payload = _vcard_payload(full_name, org, title, phone, email, url)
    return qr_generate_text(
        payload,
        box_size=box_size,
        border=border,
        error_correction=error_correction,
        fill_color=fill_color,
        back_color=back_color,
        filename=filename,
        return_base64=return_base64,
    )

@mcp.tool(name="qr.decode_image", title="Decodificar QR")
def qr_decode_image(
    image_path: Optional[str] = None,
    image_bytes_base64: Optional[str] = None,
) -> dict[str, Any]:
    if not image_path and not image_bytes_base64:
        return {"error": "Proporciona 'image_path' o 'image_bytes_base64'."}

    try:
        if image_bytes_base64:
            raw = base64.b64decode(image_bytes_base64)
            pil_img = Image.open(io.BytesIO(raw)).convert("RGB")
            tmp_path = OUT_DIR / f"decode_{uuid.uuid4().hex[:8]}.png"
            pil_img.save(tmp_path)
            image_path = str(tmp_path)
        else:
            pil_img = Image.open(image_path).convert("RGB")
    except Exception as e:
        return {"error": f"No se pudo abrir la imagen: {e}"}

    contents: List[str] = []
    engine = None

    try:
        if _DECODER == "pyzbar":
            contents = _decode_with_pyzbar(pil_img)
            engine = "pyzbar"
    except Exception:
        contents = []

    if not contents and image_path:
        try:
            contents = _decode_with_opencv(image_path)
            engine = "opencv"
        except Exception:
            pass

    if not contents:
        return {"error": "No se detectó ningún QR en la imagen dada."}

    return {"contents": contents, "engine_used": engine or "unknown"}

if __name__ == "__main__":
    mcp.run(transport="stdio")
