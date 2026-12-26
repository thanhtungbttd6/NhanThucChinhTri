"""License key gắn với UUID của máy, kiểm tra được khi không có mạng.

Key là chữ ký Ed25519 (RFC 8032) trên UUID. Phần mềm chỉ mang khóa công khai nên kiểm tra
được key nhưng không tạo được key. Khóa bí mật nằm ở máy người cấp, xem `tools/license_tool.py`.
"""

import base64
import binascii
import hashlib
import re

_MESSAGE = "NhanThucChinhTri license 1\n{}"
_UUID = re.compile(r"[0-9A-F]{8}(-[0-9A-F]{4}){3}-[0-9A-F]{12}")
KEY_LENGTH = 103  # số ký tự của key, không kể dấu gạch


def clean_uuid(text: str) -> str:
    """UUID viết hoa đúng mẫu, hoặc chuỗi rỗng nếu không phải UUID."""
    text = text.strip().strip("{}").upper()
    return text if _UUID.fullmatch(text) else ""


def message_for(uuid: str) -> bytes:
    return _MESSAGE.format(clean_uuid(uuid)).encode()


def format_key(signature: bytes) -> str:
    """Chữ ký viết bằng chữ cái và số, chia nhóm 6 ký tự cho dễ đối chiếu."""
    text = base64.b32encode(signature).decode().rstrip("=")
    return "-".join(text[i : i + 6] for i in range(0, len(text), 6))


def parse_key(text: str) -> bytes | None:
    """Đọc key người dùng dán vào, bỏ qua dấu gạch, dấu cách và xuống dòng."""
    text = re.sub(r"[^A-Z2-7]", "", text.upper())
    if len(text) != KEY_LENGTH:
        return None
    try:
        return base64.b32decode(text + "=")
    except binascii.Error:
        return None


def is_valid(key: str, uuid: str, public_key: bytes) -> bool:
    signature = parse_key(key)
    if signature is None or not clean_uuid(uuid) or len(public_key) != 32:
        return False
    return verify(public_key, message_for(uuid), signature)


# --- Ed25519, viết theo mã tham khảo trong RFC 8032 ---

P = 2**255 - 19
ORDER = 2**252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, P - 2, P) % P
_ROOT = pow(2, (P - 1) // 4, P)

Point = tuple[int, int, int, int]  # tọa độ mở rộng (X, Y, Z, T)


def hash_number(data: bytes) -> int:
    return int.from_bytes(hashlib.sha512(data).digest(), "little") % ORDER


def _add(p: Point, q: Point) -> Point:
    a = (p[1] - p[0]) * (q[1] - q[0]) % P
    b = (p[1] + p[0]) * (q[1] + q[0]) % P
    c = 2 * p[3] * q[3] * _D % P
    d = 2 * p[2] * q[2] % P
    e, f, g, h = b - a, d - c, d + c, b + a
    return e * f % P, g * h % P, f * g % P, e * h % P


def multiply(number: int, point: Point) -> Point:
    result = (0, 1, 1, 0)
    while number:
        if number & 1:
            result = _add(result, point)
        point = _add(point, point)
        number >>= 1
    return result


def _recover_x(y: int, sign: int) -> int | None:
    if y >= P:
        return None
    square = (y * y - 1) * pow(_D * y * y + 1, P - 2, P) % P
    if square == 0:
        return None if sign else 0
    x = pow(square, (P + 3) // 8, P)
    if (x * x - square) % P:
        x = x * _ROOT % P
    if (x * x - square) % P:
        return None
    return P - x if x & 1 != sign else x


_BASE_Y = 4 * pow(5, P - 2, P) % P
_BASE_X = _recover_x(_BASE_Y, 0)
BASE: Point = (_BASE_X, _BASE_Y, 1, _BASE_X * _BASE_Y % P)


def compress(point: Point) -> bytes:
    inverse = pow(point[2], P - 2, P)
    x, y = point[0] * inverse % P, point[1] * inverse % P
    return (y | (x & 1) << 255).to_bytes(32, "little")


def _decompress(data: bytes) -> Point | None:
    number = int.from_bytes(data, "little")
    y = number & ((1 << 255) - 1)
    x = _recover_x(y, number >> 255)
    return None if x is None else (x, y, 1, x * y % P)


def verify(public_key: bytes, message: bytes, signature: bytes) -> bool:
    public, nonce = _decompress(public_key), _decompress(signature[:32])
    number = int.from_bytes(signature[32:], "little")
    if public is None or nonce is None or number >= ORDER:
        return False
    challenge = hash_number(signature[:32] + public_key + message)
    left = multiply(number, BASE)
    right = _add(nonce, multiply(challenge, public))
    return compress(left) == compress(right)
