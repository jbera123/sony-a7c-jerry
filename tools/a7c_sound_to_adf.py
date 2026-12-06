#!/usr/bin/env python3
"""a7c_sound_to_adf.py - turn a WAV file into an a7C FW 2.00 system-sound .bin.

Own code for sony-a7c-jerry. Standard library only (runs on Python 3.9+).

The camera's sound files (/usr/share/avsystemsound/*.bin) are headerless,
signed 8-bit, mono PCM, padded with zeros to a whole number of 32-byte
blocks. The 24 kHz rate comes from prior reverse engineering and still has
to be confirmed by ear on the camera (a wrong rate shows up as wrong pitch).

  python3 tools/a7c_sound_to_adf.py click.wav -o MYCLICK.bin [--preview MYCLICK_preview.wav]

Steps: read WAV (8/16/24/32-bit integer PCM), mix to mono, resample to
24 kHz with a windowed-sinc low-pass, optional trim of leading silence,
peak-normalise, short fade-out, TPDF-dither to int8, pad to 32 bytes.
"""
import argparse
import math
import random
import struct
import sys
import wave

RATE = 24000
BLOCK = 32
MAX_BYTES = 0x7300   # capacity of the shutter buffer seen on FW 2.00 (29440 B, ~1.23 s)


def read_wav(path):
    with wave.open(path, "rb") as w:
        ch, width, rate, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        raw = w.readframes(n)
    if width not in (1, 2, 3, 4):
        sys.exit(f"unsupported sample width {width}")
    frames = len(raw) // (width * ch)
    mono = [0.0] * frames
    full = float(1 << (8 * width - 1))
    for i in range(frames):
        acc = 0.0
        for c in range(ch):
            o = (i * ch + c) * width
            b = raw[o:o + width]
            if width == 1:                      # 8-bit WAV is unsigned
                v = b[0] - 128
            elif width == 3:
                v = int.from_bytes(b, "little", signed=True)
            else:
                v = int.from_bytes(b, "little", signed=True)
            acc += v / full
        mono[i] = acc / ch
    return mono, rate


def resample(x, src, dst, taps=32):
    """Windowed-sinc resampler (Blackman window), cut-off at the lower Nyquist."""
    if src == dst:
        return list(x)
    ratio = dst / src
    cutoff = min(1.0, ratio)               # relative to the source Nyquist
    n_out = int(len(x) * ratio)
    out = [0.0] * n_out
    half = taps if ratio >= 1 else int(math.ceil(taps / ratio))
    for j in range(n_out):
        t = j / ratio                       # position in source samples
        c = int(math.floor(t))
        acc = 0.0
        for k in range(c - half + 1, c + half + 1):
            if 0 <= k < len(x):
                d = t - k
                arg = math.pi * d * cutoff
                s = cutoff if d == 0 else math.sin(arg) / (math.pi * d)
                wpos = (d + half) / (2 * half)          # 0..1 across the window
                if 0.0 <= wpos <= 1.0:
                    win = 0.42 - 0.5 * math.cos(2 * math.pi * wpos) + 0.08 * math.cos(4 * math.pi * wpos)
                    acc += x[k] * s * win
        out[j] = acc
    return out


def convert(x, rate, max_ms=300.0, gain_db=-1.0, fade_ms=5.0, trim=True):
    """Mono float samples at `rate` -> camera .bin bytes. Raises ValueError on bad input."""
    if not x:
        raise ValueError("empty WAV")
    y = resample(x, rate, RATE)

    if trim:                                # drop leading silence below -50 dBFS
        thr = 10 ** (-50 / 20)
        first = next((i for i, v in enumerate(y) if abs(v) > thr), len(y))
        y = y[first:]
    y = y[: int(RATE * max_ms / 1000)]
    if not y:
        raise ValueError("nothing left after trimming; try --no-trim")

    peak = max(abs(v) for v in y) or 1.0
    g = (10 ** (gain_db / 20)) / peak
    y = [v * g for v in y]

    nf = min(len(y), int(RATE * fade_ms / 1000))
    for i in range(nf):
        y[len(y) - nf + i] *= 1.0 - (i + 1) / nf

    rnd = random.Random(0)                  # fixed seed: same input, same output
    pcm = bytearray()
    for v in y:
        d = (rnd.random() - rnd.random())   # TPDF dither, +-1 LSB
        q = int(round(v * 127.0 + d))
        pcm.append(max(-128, min(127, q)) & 0xFF)

    pcm += bytes((-len(pcm)) % BLOCK)
    if len(pcm) > MAX_BYTES:
        raise ValueError(f"{len(pcm)} bytes is more than the camera buffer ({MAX_BYTES}); use a lower --max-ms")
    return bytes(pcm)


def convert_file(path, **kw):
    x, rate = read_wav(path)
    return convert(x, rate, **kw)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("wav")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--preview", help="also write the exact camera result back as a WAV to listen to")
    ap.add_argument("--max-ms", type=float, default=300.0, help="cut longer sounds (default 300 ms)")
    ap.add_argument("--gain-db", type=float, default=-1.0, help="peak level after normalising (default -1 dBFS)")
    ap.add_argument("--fade-ms", type=float, default=5.0, help="fade-out at the end (default 5 ms)")
    ap.add_argument("--no-trim", action="store_true", help="keep leading silence")
    a = ap.parse_args()

    x, rate = read_wav(a.wav)
    try:
        pcm = convert(x, rate, max_ms=a.max_ms, gain_db=a.gain_db, fade_ms=a.fade_ms, trim=not a.no_trim)
    except ValueError as e:
        sys.exit(str(e))

    with open(a.out, "wb") as f:
        f.write(pcm)
    if a.preview:
        with wave.open(a.preview, "wb") as w:
            w.setnchannels(1); w.setsampwidth(1); w.setframerate(RATE)
            w.writeframes(bytes(((b ^ 0x80) for b in pcm)))   # WAV 8-bit is unsigned
    print(f"{a.out}: {len(pcm)} bytes, {len(pcm) / RATE * 1000:.1f} ms at {RATE} Hz "
          f"(source {rate} Hz, {len(x) / rate * 1000:.1f} ms)")


if __name__ == "__main__":
    main()
