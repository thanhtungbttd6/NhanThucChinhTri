"""Tạo các tệp âm thanh giao diện. Chạy: python tools/make_sounds.py"""

import wave
from pathlib import Path

import numpy as np

RATE = 44100
OUT = Path(__file__).resolve().parent.parent / "assets" / "sounds"


def note(freq: float, length: float, decay: float, overtones=(1.0, 0.28, 0.1)) -> np.ndarray:
    t = np.arange(int(RATE * length)) / RATE
    wave_sum = sum(a * np.sin(2 * np.pi * freq * (i + 1) * t) for i, a in enumerate(overtones))
    attack = np.minimum(t / 0.006, 1)
    release = np.minimum((length - t) / 0.02, 1)
    return wave_sum * np.exp(-t / decay) * attack * release


def mix(*parts: tuple[float, np.ndarray]) -> np.ndarray:
    total = max(int(RATE * start) + len(data) for start, data in parts)
    out = np.zeros(total)
    for start, data in parts:
        begin = int(RATE * start)
        out[begin : begin + len(data)] += data
    return out


C5, E5, G5, A5, C6, E6 = 523.25, 659.25, 783.99, 880.0, 1046.5, 1318.5

SOUNDS = {
    "welcome": (
        mix(*[(i * 0.13, note(f, 1.0, 0.32)) for i, f in enumerate((C5, E5, G5, C6))]),
        0.30,
    ),
    "click": (note(1250, 0.05, 0.012, (1.0, 0.2)), 0.16),
    "open": (mix((0, note(G5, 0.16, 0.05)), (0.05, note(C6, 0.2, 0.06))), 0.18),
    "success": (
        mix((0, note(G5, 0.3, 0.1)), (0.1, note(C6, 0.3, 0.12)), (0.2, note(E6, 0.55, 0.18))),
        0.28,
    ),
    "info": (mix((0, note(A5, 0.4, 0.13))), 0.24),
    "warning": (mix((0, note(A5, 0.25, 0.09)), (0.16, note(A5, 0.4, 0.12))), 0.28),
    "error": (mix((0, note(311.1, 0.3, 0.12)), (0.14, note(233.1, 0.5, 0.17))), 0.32),
    "delete": (mix((0, note(E5, 0.2, 0.06)), (0.07, note(392.0, 0.3, 0.09))), 0.24),
}  # fmt: skip


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, (data, peak) in SOUNDS.items():
        samples = (data / np.abs(data).max() * peak * 32767).astype("<i2")
        with wave.open(str(OUT / f"{name}.wav"), "wb") as file:
            file.setnchannels(1)
            file.setsampwidth(2)
            file.setframerate(RATE)
            file.writeframes(samples.tobytes())


if __name__ == "__main__":
    main()
