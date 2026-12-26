import hashlib

import license_tool
import pytest

from app import activation, machine
from app.core import license
from app.ui.activation import ActivationWindow

UUID = "4C4C4544-0051-3510-8052-B4C04F4A3732"
OTHER = "4C4C4544-0051-3510-8052-B4C04F4A3733"
SECRET = hashlib.sha256(b"khoa thu").digest()


@pytest.mark.parametrize(
    "secret, public, message, signature",
    [  # RFC 8032, mục 7.1, trường hợp 1 đến 3
        (
            "9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60",
            "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a",
            "",
            "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39"
            "701cf9b46bd25bf5f0595bbe24655141438e7a100b",
        ),
        (
            "4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb",
            "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c",
            "72",
            "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da085ac1e43e15996e458f36"
            "13d0f11d8c387b2eaeb4302aeeb00d291612bb0c00",
        ),
        (
            "c5aa8df43f9f837bedb7442f31dcb7b166d38535076f094b85ce3a2e0b4458f7",
            "fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025",
            "af82",
            "6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac18ff9b538d16f290ae67f7"
            "60984dc6594a7c15e9716ed28dc027beceea1ec40a",
        ),
    ],
)
def test_signature_matches_rfc(secret, public, message, signature):
    secret, message, signature = map(bytes.fromhex, (secret, message, signature))
    assert license_tool.public_key(secret).hex() == public
    assert license_tool.sign(secret, message) == signature
    assert license.verify(bytes.fromhex(public), message, signature)
    assert not license.verify(bytes.fromhex(public), message + b"x", signature)


def test_key_works_on_one_machine_only():
    public = license_tool.public_key(SECRET)
    key = license_tool.make_key(SECRET, f" {UUID.lower()} ")
    assert license.is_valid(key, UUID, public)
    assert license.is_valid(key.replace("-", " ").lower() + "\n", UUID, public)
    assert not license.is_valid(key, OTHER, public)
    assert not license.is_valid(key, "", public)
    assert not license.is_valid(key, UUID, b"")  # bản đóng gói thiếu khóa công khai
    assert not license.is_valid(key, UUID, license_tool.public_key(b"x" * 32))
    assert not license.is_valid(("B" if key[0] == "A" else "A") + key[1:], UUID, public)
    for broken in ("", "ABC", key[:-3], "7" * license.KEY_LENGTH):
        assert not license.is_valid(broken, UUID, public)
    with pytest.raises(ValueError):
        license_tool.make_key(SECRET, "khong phai uuid")


def test_secret_is_created_once_outside_the_code(tmp_path):
    secret = license_tool.load_secret(tmp_path)
    assert license_tool.load_secret(tmp_path) == secret and len(secret) == 32
    assert license_tool.ROOT not in license_tool.secret_folder().parents


def test_uuid_from_firmware_table():
    data = bytes.fromhex("4445 4c4c 5100 1035 8052 b4c04f4a3732".replace(" ", ""))
    other = bytes([0, 24]) + bytes(22) + b"BIOS\0\0"
    system = bytes([1, 27, 0, 1, 1, 2, 3, 4]) + data + bytes(3) + b"Dell\0May\0\0"
    assert machine._smbios_uuid(bytes(8) + other + system) == UUID
    blank = bytes([1, 27, 0, 1, 1, 2, 3, 4]) + b"\xff" * 16 + bytes(3) + b"\0\0"
    assert machine._smbios_uuid(bytes(8) + other + blank) == ""
    assert machine._smbios_uuid(b"") == ""


def test_packaged_app_asks_for_key_once(app, tmp_path, monkeypatch):
    monkeypatch.setattr(activation.sys, "frozen", True, raising=False)
    monkeypatch.setattr(activation, "machine_uuid", lambda: UUID)
    monkeypatch.setattr(activation, "public_key", lambda: license_tool.public_key(SECRET))
    opened = []

    def use(window):
        opened.append(window)
        window.key.setPlainText(license_tool.make_key(SECRET, OTHER))
        window.activate()
        assert not window.activated and "không đúng" in window.error.text()
        file = tmp_path / "gui-khach.key"
        file.write_text(license_tool.make_key(SECRET, UUID), encoding="utf-8")
        window.load_file(file)
        return window.activated

    monkeypatch.setattr(ActivationWindow, "run", use)
    assert activation.ensure_activated(tmp_path)
    assert activation.ensure_activated(tmp_path) and len(opened) == 1
    # Chép cả thư mục dữ liệu sang máy khác thì phải nhập key lại.
    monkeypatch.setattr(activation, "machine_uuid", lambda: OTHER)
    monkeypatch.setattr(ActivationWindow, "run", lambda window: False)
    assert not activation.ensure_activated(tmp_path)


def test_source_code_runs_without_key(tmp_path):
    assert activation.ensure_activated(tmp_path)
