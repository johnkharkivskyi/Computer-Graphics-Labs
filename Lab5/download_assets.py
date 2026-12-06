"""Download real CC0 2D textures, glTF 3D models (Poly Haven), and winter wind audio (Wikimedia Commons)."""

from __future__ import annotations
import io
import os
import wave
import numpy as np
import requests


LAB5_DIR = os.path.dirname(os.path.abspath(__file__))
ASSETS_DIR = os.path.join(LAB5_DIR, "assets")
TEX_DIR = os.path.join(ASSETS_DIR, "textures")
MODELS_DIR = os.path.join(ASSETS_DIR, "models")
AUDIO_DIR = os.path.join(ASSETS_DIR, "audio")

HEADERS = {
    "User-Agent": "ComputerGraphicsLabs/1.0 (https://github.com/johnkharkivskyi/Computer-Graphics-Labs) python-requests/2.32"
}

TEXTURE_URLS = {
    "rosewood_veneer1.jpg": "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/rosewood_veneer1/rosewood_veneer1_diff_1k.jpg",
    "herringbone_parquet.jpg": "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/herringbone_parquet/herringbone_parquet_diff_1k.jpg",
    "snow_02.jpg": "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/snow_02/snow_02_diff_1k.jpg",
    "asphalt_snow.jpg": "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/asphalt_snow/asphalt_snow_diff_1k.jpg",
    "painted_plaster_wall.jpg": "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/painted_plaster_wall/painted_plaster_wall_diff_1k.jpg",
}

POLYHAVEN_MODELS = [
    "tea_set_01",
    "potted_plant_02",
    "side_table_tall_01",
    "concrete_cat_statue",
]

WIND_WAV_URL = (
    "https://upload.wikimedia.org/wikipedia/commons/1/11/"
    "20221229_-_Abisko_Turiststation_at_night_-_Wind_and_snow.wav"
)

DRONE_CLIP_URLS = [
    f"https://raw.githubusercontent.com/saraalemadi/DroneAudioDataset/master/Binary_Drone_Audio/yes_drone/B_S2_D1_067-bebop_{i:03d}_.wav"
    for i in range(5)
]


def _download(url: str, dest: str) -> None:
    if os.path.exists(dest) and os.path.getsize(dest) > 256:
        print(f"  [Cached] {os.path.relpath(dest, LAB5_DIR)}")
        return
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    resp = requests.get(url, headers=HEADERS, timeout=45)
    resp.raise_for_status()
    with open(dest, "wb") as f:
        f.write(resp.content)
    print(f"  [Downloaded] {os.path.relpath(dest, LAB5_DIR)} ({len(resp.content) // 1024} KB)")


def download_textures() -> None:
    print("1. Завантаження 2D-текстур (Poly Haven CC0)...")
    for fname, url in TEXTURE_URLS.items():
        _download(url, os.path.join(TEX_DIR, fname))


def download_models() -> None:
    print("2. Завантаження 3D-моделей glTF (Poly Haven CC0)...")
    for model_id in POLYHAVEN_MODELS:
        meta = requests.get(f"https://api.polyhaven.com/files/{model_id}", headers=HEADERS, timeout=20).json()
        gltf_info = meta["gltf"]["1k"]["gltf"]
        mdir = os.path.join(MODELS_DIR, model_id)
        _download(gltf_info["url"], os.path.join(mdir, f"{model_id}_1k.gltf"))
        for rel_path, inc_info in gltf_info["include"].items():
            # Download binary geometry (.bin) and diffuse/color textures
            if rel_path.endswith(".bin") or "diff" in rel_path.lower() or "alpha" in rel_path.lower():
                _download(inc_info["url"], os.path.join(mdir, rel_path))
        if "leaves_alpha" in meta and "1k" in meta["leaves_alpha"] and "jpg" in meta["leaves_alpha"]["1k"]:
            _download(
                meta["leaves_alpha"]["1k"]["jpg"]["url"],
                os.path.join(mdir, "textures", f"{model_id}_leaves_alpha_1k.jpg"),
            )


def download_wind_audio() -> None:
    print("3. Завантаження аудіо зимового вітру (Wikimedia Commons)...")
    out_wav = os.path.join(AUDIO_DIR, "winter_wind.wav")
    if os.path.exists(out_wav) and os.path.getsize(out_wav) > 10_000:
        print(f"  [Cached] {os.path.relpath(out_wav, LAB5_DIR)}")
        return
    os.makedirs(AUDIO_DIR, exist_ok=True)
    resp = requests.get(WIND_WAV_URL, headers=HEADERS, timeout=60)
    resp.raise_for_status()

    # Read PCM WAV, normalize gentle winter wind howl, and save clean 18-second seamless loop
    with wave.open(io.BytesIO(resp.content), "rb") as wf:
        n_channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        framerate = wf.getframerate()
        max_frames = min(wf.getnframes(), int(framerate * 18))
        raw = wf.readframes(max_frames)

    if sampwidth == 2:
        samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
    elif sampwidth == 3:
        # 24-bit PCM -> convert to 16-bit PCM for universal Windows MCI / winsound compatibility!
        b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3)
        val = (
            b[:, 0].astype(np.int32)
            | (b[:, 1].astype(np.int32) << 8)
            | (b[:, 2].astype(np.int8).astype(np.int32) << 16)
        )
        samples = (val / 256.0).astype(np.float32)
    else:
        samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32)

    samples = samples.reshape(-1, n_channels)
    # Normalize peak to comfortable ambient level and apply 1.5s crossfade for seamless looping
    peak = max(float(np.max(np.abs(samples))), 1.0)
    samples = samples / peak * 21000.0

    fade_len = min(int(framerate * 1.5), len(samples) // 4)
    if fade_len > 0:
        t = np.linspace(0.0, 1.0, fade_len, dtype=np.float32)[:, None]
        head = samples[:fade_len]
        tail = samples[-fade_len:]
        blended = tail * (1.0 - t) + head * t
        samples = np.vstack([blended, samples[fade_len:-fade_len]])

    pcm16 = np.clip(samples, -32767, 32767).astype(np.int16)
    with wave.open(out_wav, "wb") as out:
        out.setnchannels(n_channels)
        out.setsampwidth(2)
        out.setframerate(framerate)
        out.writeframes(pcm16.tobytes())
    print(f"  [Saved 16-bit PCM] {os.path.relpath(out_wav, LAB5_DIR)} ({os.path.getsize(out_wav) // 1024} KB)")


def download_drone_audio() -> None:
    print("4. Завантаження аудіо FPV-дрона (DroneAudioDataset)...")
    out_wav = os.path.join(AUDIO_DIR, "fpv_drone.wav")
    if os.path.exists(out_wav) and os.path.getsize(out_wav) > 10_000:
        print(f"  [Cached] {os.path.relpath(out_wav, LAB5_DIR)}")
        return
    os.makedirs(AUDIO_DIR, exist_ok=True)

    segments: list[np.ndarray] = []
    sr = 16000
    for url in DRONE_CLIP_URLS:
        resp = requests.get(url, headers=HEADERS, timeout=20)
        resp.raise_for_status()
        with wave.open(io.BytesIO(resp.content), "rb") as wf:
            sr = wf.getframerate()
            n_ch = wf.getnchannels()
            raw = wf.readframes(wf.getnframes())
            seg = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
            if n_ch > 1:
                seg = seg.reshape(-1, n_ch)[:, 0]
            segments.append(seg)

    # Ping-pong sequence [0,1,2,3,4,3,2,1] with 80ms crossfades for seamless 8s FPV loop
    seq = segments + [s.copy() for s in reversed(segments[1:-1])]
    xfade = int(sr * 0.08)
    full = seq[0]
    for seg in seq[1:]:
        if len(full) > xfade and len(seg) > xfade:
            w = np.linspace(0.0, 1.0, xfade, dtype=np.float32)
            blended = full[-xfade:] * (1.0 - w) + seg[:xfade] * w
            full = np.concatenate([full[:-xfade], blended, seg[xfade:]])
        else:
            full = np.concatenate([full, seg])

    # Loop-seam crossfade between end and start + dynamic FPV maneuver amplitude envelope
    if len(full) > xfade * 4:
        w = np.linspace(0.0, 1.0, xfade * 2, dtype=np.float32)
        loop_blend = full[-xfade * 2 :] * (1.0 - w) + full[: xfade * 2] * w
        full = np.concatenate([loop_blend, full[xfade * 2 : -xfade * 2]])

    t = np.linspace(0.0, 2.0 * np.pi, len(full), endpoint=False, dtype=np.float32)
    throttle_env = 0.84 + 0.16 * np.sin(t * 2.0)
    full = full * throttle_env
    peak = max(float(np.max(np.abs(full))), 1.0)
    pcm16 = np.clip(full / peak * 22000.0, -32767, 32767).astype(np.int16)

    with wave.open(out_wav, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(sr)
        out.writeframes(pcm16.tobytes())
    print(f"  [Saved 16-bit PCM] {os.path.relpath(out_wav, LAB5_DIR)} ({os.path.getsize(out_wav) // 1024} KB)")


if __name__ == "__main__":
    download_textures()
    download_models()
    download_wind_audio()
    download_drone_audio()
    print("Усі зовнішні ресурси успішно завантажено!")
