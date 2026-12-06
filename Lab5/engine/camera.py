"""Interactive Free-Fly Camera (WASD + Space/Shift/Q/E + Mouse/Arrows) and Catmull-Rom Auto-Flythrough."""

from __future__ import annotations
import math
import numpy as np
from engine.math3d import catmull_rom_closed, look_at, normalize, perspective


class Camera:
    """3D Interactive Camera with both manual free-navigation and complex spline flythrough."""

    def __init__(self) -> None:
        # Default viewpoint resembling Photo 1 (standing slightly behind & above the desk chair)
        self.position = np.array([-0.18, 1.62, 0.58], dtype=np.float32)
        self.yaw = -84.0     # degrees (-90 faces -Z toward main monitor)
        self.pitch = -20.0   # degrees
        self.fov = 58.0
        self.near = 0.06
        self.far = 75.0

        self.move_speed = 2.4
        self.sprint_multiplier = 2.2
        self.mouse_sensitivity = 0.11
        self.key_look_speed = 72.0  # degrees/sec with arrow keys

        self.world_up = np.array([0.0, 1.0, 0.0], dtype=np.float32)
        self.front = np.array([0.0, 0.0, -1.0], dtype=np.float32)
        self.right = np.array([1.0, 0.0, 0.0], dtype=np.float32)
        self.up = np.array([0.0, 1.0, 0.0], dtype=np.float32)

        # Complex multi-turn Catmull-Rom closed trajectory (position + look-at target splines)
        self.auto_orbit = False
        self.orbit_t = 0.0
        self.orbit_duration = 34.0  # seconds per full cinematic tour

        self._tour_positions = [
            np.array([-0.22, 1.68,  0.58], dtype=np.float32),  # 0: Overview behind chair (Photo 1 angle)
            np.array([-0.85, 1.15, -0.62], dtype=np.float32),  # 1: Swoop toward teacup with steam, cat & left monitor
            np.array([-0.28, 1.02, -0.72], dtype=np.float32),  # 2: Close flyby across desk, RGB mic & main screen
            np.array([ 0.55, 1.72, -0.52], dtype=np.float32),  # 3: Sharp climb up toward wall shelf & organizer
            np.array([ 0.82, 1.52, -0.30], dtype=np.float32),  # 4: Pivot right to inspect corner rack, router, Samsung & clock
            np.array([ 0.45, 1.48,  0.55], dtype=np.float32),  # 5: Wide turn facing ajar window, curtains & radiator
            np.array([ 1.88, 1.42, -0.05], dtype=np.float32),  # 6: Fly right up to ajar window looking at snowy landscape
            np.array([ 0.65, 1.35,  0.85], dtype=np.float32),  # 7: Turn across room toward open left doorway
            np.array([-1.55, 1.40,  0.22], dtype=np.float32),  # 8: Peek through left doorway into lit hallway & potted plant
            np.array([-0.95, 1.48,  0.95], dtype=np.float32),  # 9: Banking curve back to desk overview
        ]
        self._tour_targets = [
            np.array([ 0.02, 1.05, -1.35], dtype=np.float32),  # 0: Center monitor & desk
            np.array([-0.52, 0.86, -1.28], dtype=np.float32),  # 1: Hot teacup with steam & left monitor
            np.array([ 0.35, 0.98, -1.38], dtype=np.float32),  # 2: Laptop & RGB mic
            np.array([-0.15, 1.68, -1.62], dtype=np.float32),  # 3: Wall shelf books, wicker bowl & top organizer
            np.array([ 1.55, 1.32, -1.42], dtype=np.float32),  # 4: Router, digital clock 18:11 & power station
            np.array([ 2.25, 1.32,  0.05], dtype=np.float32),  # 5: Cracked-open window sash, curtains & radiator
            np.array([ 6.80, 1.25, -0.40], dtype=np.float32),  # 6: Snowy pine trees, snowman & falling snow outside
            np.array([-2.60, 1.20,  0.16], dtype=np.float32),  # 7: Open doorway on left wall
            np.array([-4.00, 1.05,  0.10], dtype=np.float32),  # 8: Hallway console table, teapot, plant & painting
            np.array([-0.15, 1.12, -1.25], dtype=np.float32),  # 9: Smooth panoramic return to desk
        ]
        self._current_look_target: np.ndarray | None = None
        self.update_vectors()

    def set_preset(self, index: int) -> None:
        """Jump to curated camera presets (useful both interactively via F1-F5 and for screenshots)."""
        self.auto_orbit = False
        self._current_look_target = None
        presets = [
            # 0 (F1): Photo 1 faithful room, top-of-shelf organizer, teacup & desk overview
            ((-0.26, 1.72, 0.56), -82.0, -20.0),
            # 1 (F2): Photo 2 faithful ajar window, curtains, radiator & corner rack view
            ((-0.15, 1.38, -0.18), -1.0, -5.0),
            # 2 (F3): Close-up on desk setup (teacup with steam, RGB mic, monitors, laptop)
            ((-0.74, 1.06, -0.66), -58.0, -14.5),
            # 3 (F4): Looking directly through ajar window at snowy courtyard, snowman & pines
            ((1.72, 1.40, -0.05), 4.0, -7.0),
            # 4 (F5): Exterior winter view looking across snowy courtyard, snowman & streetlamp toward cozy lit room
            ((10.8, 2.55, 3.35), -156.0, -9.0),
            # 5 (F6): View left of workspace showing open doorway on left wall & cozy hallway interior
            ((-0.12, 1.38, 0.38), -172.0, -7.5),
        ]
        pos, yaw, pitch = presets[index % len(presets)]
        self.position = np.array(pos, dtype=np.float32)
        self.yaw = yaw
        self.pitch = pitch
        self.update_vectors()

    def update_vectors(self) -> None:
        yaw_r = math.radians(self.yaw)
        pitch_r = math.radians(self.pitch)
        fx = math.cos(yaw_r) * math.cos(pitch_r)
        fy = math.sin(pitch_r)
        fz = math.sin(yaw_r) * math.cos(pitch_r)
        self.front = normalize(np.array([fx, fy, fz], dtype=np.float32))
        self.right = normalize(np.cross(self.front, self.world_up))
        self.up = normalize(np.cross(self.right, self.front))

    def process_mouse(self, dx: float, dy: float) -> None:
        if self.auto_orbit:
            return
        self.yaw += dx * self.mouse_sensitivity
        self.pitch = max(-89.0, min(89.0, self.pitch + dy * self.mouse_sensitivity))
        self.update_vectors()

    def update(self, dt: float, keys: dict[str, bool]) -> None:
        if self.auto_orbit:
            self.orbit_t = (self.orbit_t + dt / self.orbit_duration) % 1.0
            pos = catmull_rom_closed(self._tour_positions, self.orbit_t)
            tgt = catmull_rom_closed(self._tour_targets, self.orbit_t)
            self.position = pos.astype(np.float32)
            self._current_look_target = tgt.astype(np.float32)
            # Keep yaw/pitch synchronized so disabling auto_orbit continues seamlessly!
            d = normalize(tgt - pos)
            self.pitch = math.degrees(math.asin(float(np.clip(d[1], -0.999, 0.999))))
            self.yaw = math.degrees(math.atan2(float(d[2]), float(d[0])))
            self.update_vectors()
            return

        self._current_look_target = None

        # Arrow key rotation
        if keys.get("LEFT"):
            self.yaw -= self.key_look_speed * dt
        if keys.get("RIGHT"):
            self.yaw += self.key_look_speed * dt
        if keys.get("UP"):
            self.pitch = min(89.0, self.pitch + self.key_look_speed * dt)
        if keys.get("DOWN"):
            self.pitch = max(-89.0, self.pitch - self.key_look_speed * dt)
        if any(keys.get(k) for k in ("LEFT", "RIGHT", "UP", "DOWN")):
            self.update_vectors()

        speed = self.move_speed * (self.sprint_multiplier if keys.get("CTRL") else 1.0) * dt
        if keys.get("W"):
            self.position = self.position + self.front * speed
        if keys.get("S"):
            self.position = self.position - self.front * speed
        if keys.get("A"):
            self.position = self.position - self.right * speed
        if keys.get("D"):
            self.position = self.position + self.right * speed
        if keys.get("SPACE") or keys.get("E"):
            self.position = self.position + self.world_up * speed
        if keys.get("SHIFT") or keys.get("Q"):
            self.position = self.position - self.world_up * speed

    def get_view_matrix(self) -> np.ndarray:
        if self.auto_orbit and self._current_look_target is not None:
            return look_at(self.position, self._current_look_target, self.world_up)
        return look_at(self.position, self.position + self.front, self.up)

    def get_proj_matrix(self, aspect: float) -> np.ndarray:
        return perspective(self.fov, aspect, self.near, self.far)
