"""Spatial multi-channel Win32 MCI audio controller (winter wind + flying FPV drone)."""

from __future__ import annotations
import ctypes
import math
import os
import sys
import numpy as np


class _MCILoopChannel:
    """Single looping audio channel controlled via Win32 winmm mciSendStringW."""

    def __init__(self, alias: str, wav_path: str, enabled: bool) -> None:
        self.alias = alias
        self.wav_path = os.path.abspath(wav_path)
        self.active = False
        self._mci = None
        self._last_vol = -1

        if not enabled or sys.platform != "win32" or not os.path.exists(self.wav_path):
            return
        try:
            self._mci = ctypes.windll.winmm.mciSendStringW
            rc1 = self._mci(f'open "{self.wav_path}" type mpegvideo alias {self.alias}', None, 0, None)
            if rc1 == 0:
                rc2 = self._mci(f"play {self.alias} repeat", None, 0, None)
                if rc2 == 0:
                    self.active = True
                    return
                self._mci(f"close {self.alias}", None, 0, None)
        except Exception:
            self.active = False

    def set_volume(self, vol_0_to_1: float, muted: bool = False) -> None:
        if not self.active or self._mci is None:
            return
        v = 0 if muted else int(round(max(0.0, min(1.0, vol_0_to_1)) * 1000))
        if abs(v - self._last_vol) >= 8:
            self._mci(f"setaudio {self.alias} volume to {v}", None, 0, None)
            self._last_vol = v

    def stop(self) -> None:
        if self.active and self._mci is not None:
            self._mci(f"stop {self.alias}", None, 0, None)
            self._mci(f"close {self.alias}", None, 0, None)
            self.active = False


class WindAudioController:
    """Simultaneous 3D spatial audio for winter wind and the outdoor FPV drone."""

    WINDOW_GAP_POS = np.array([2.18, 1.48, 0.16], dtype=np.float32)

    def __init__(self, wind_wav_path: str, drone_wav_path: str | None = None, enabled: bool = True) -> None:
        self.muted = False
        self.wind_ch = _MCILoopChannel("winter_wind", wind_wav_path, enabled)
        self.drone_ch = (
            _MCILoopChannel("fpv_drone", drone_wav_path, enabled)
            if drone_wav_path is not None
            else None
        )
        self.wind_ch.set_volume(0.36)
        if self.drone_ch is not None:
            self.drone_ch.set_volume(0.28)

    def toggle_mute(self) -> None:
        self.muted = not self.muted
        self.wind_ch._last_vol = -1
        self.wind_ch.set_volume(0.36, muted=self.muted)
        if self.drone_ch is not None:
            self.drone_ch._last_vol = -1
            self.drone_ch.set_volume(0.28, muted=self.muted)

    def update_spatial(
        self,
        cam_pos: np.ndarray,
        window_ajar: bool,
        drone_pos: np.ndarray | None = None,
        drone_active: bool = True,
    ) -> None:
        if self.muted:
            return

        x = float(cam_pos[0])
        is_outdoor = x > 2.32
        in_hallway = x < -2.22

        # 1) Winter wind spatial volume
        if is_outdoor:
            wind_vol = 0.90
        else:
            dist_win = float(np.linalg.norm(cam_pos - self.WINDOW_GAP_POS))
            prox = math.exp(-dist_win * 0.42)
            wind_vol = (0.16 + 0.68 * prox) if window_ajar else (0.04 + 0.12 * prox)
            if in_hallway:
                wind_vol *= 0.60
        self.wind_ch.set_volume(wind_vol, muted=False)

        # 2) FPV drone 3D spatial volume (attenuates with real distance & window occlusion!)
        if self.drone_ch is not None:
            if not drone_active or drone_pos is None:
                self.drone_ch.set_volume(0.0, muted=False)
            else:
                dist_drone = float(np.linalg.norm(cam_pos - drone_pos))
                # Inverse-distance perceptual curve: loud right beside drone, natural falloff away
                raw_drone = 1.0 / (1.0 + 0.28 * dist_drone + 0.04 * dist_drone * dist_drone)
                if not is_outdoor:
                    # Sound passes through cracked-open window gap; heavily muffled if closed
                    occlusion = 0.72 if window_ajar else 0.16
                    if in_hallway:
                        occlusion *= 0.50
                    raw_drone *= occlusion
                self.drone_ch.set_volume(min(0.95, raw_drone * 1.15), muted=False)

    def stop(self) -> None:
        self.wind_ch.stop()
        if self.drone_ch is not None:
            self.drone_ch.stop()
