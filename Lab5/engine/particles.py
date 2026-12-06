"""Instanced GPU billboard particle systems: outdoor winter snowfall & rising hot tea steam."""

from __future__ import annotations
import ctypes
import numpy as np
from OpenGL.GL import (
    GL_ARRAY_BUFFER,
    GL_DYNAMIC_DRAW,
    GL_FALSE,
    GL_FLOAT,
    GL_STATIC_DRAW,
    GL_TRIANGLES,
    glBindBuffer,
    glBindVertexArray,
    glBufferData,
    glBufferSubData,
    glDrawArraysInstanced,
    glEnableVertexAttribArray,
    glGenBuffers,
    glGenVertexArrays,
    glVertexAttribDivisor,
    glVertexAttribPointer,
)


def _create_instanced_quad_vao(instance_data: np.ndarray) -> tuple[int, int, int]:
    """Create VAO with static unit quad (loc 0) + dynamic 5-float instance buffer (loc 1 & 2)."""
    quad = np.array(
        [
            -0.5, -0.5, 0.0,
             0.5, -0.5, 0.0,
             0.5,  0.5, 0.0,
            -0.5, -0.5, 0.0,
             0.5,  0.5, 0.0,
            -0.5,  0.5, 0.0,
        ],
        dtype=np.float32,
    )
    vao = glGenVertexArrays(1)
    quad_vbo = glGenBuffers(1)
    inst_vbo = glGenBuffers(1)

    glBindVertexArray(vao)

    glBindBuffer(GL_ARRAY_BUFFER, quad_vbo)
    glBufferData(GL_ARRAY_BUFFER, quad.nbytes, quad, GL_STATIC_DRAW)
    glEnableVertexAttribArray(0)
    glVertexAttribPointer(0, 3, GL_FLOAT, GL_FALSE, 12, ctypes.c_void_p(0))

    glBindBuffer(GL_ARRAY_BUFFER, inst_vbo)
    glBufferData(GL_ARRAY_BUFFER, instance_data.nbytes, instance_data, GL_DYNAMIC_DRAW)
    stride = 20  # 5 float32: (x, y, z, size, alpha)
    glEnableVertexAttribArray(1)
    glVertexAttribPointer(1, 4, GL_FLOAT, GL_FALSE, stride, ctypes.c_void_p(0))
    glVertexAttribDivisor(1, 1)

    glEnableVertexAttribArray(2)
    glVertexAttribPointer(2, 1, GL_FLOAT, GL_FALSE, stride, ctypes.c_void_p(16))
    glVertexAttribDivisor(2, 1)

    glBindVertexArray(0)
    return int(vao), int(quad_vbo), int(inst_vbo)


class SnowParticleSystem:
    """Simulates hundreds of 3D snowflakes swirling outside the room window (deltaTime-driven)."""

    def __init__(self, count: int = 900, seed: int = 42) -> None:
        self.count = count
        rng = np.random.default_rng(seed)

        self.x_min, self.x_max = 2.52, 20.5
        self.y_min, self.y_max = -0.25, 8.2
        self.z_min, self.z_max = -11.5, 11.5

        self.pos = np.empty((count, 3), dtype=np.float32)
        self.pos[:, 0] = rng.uniform(self.x_min, self.x_max, size=count)
        self.pos[:, 1] = rng.uniform(self.y_min, self.y_max, size=count)
        self.pos[:, 2] = rng.uniform(self.z_min, self.z_max, size=count)

        self.sizes = rng.uniform(0.032, 0.085, size=count).astype(np.float32)
        self.fall_speed = rng.uniform(0.55, 1.38, size=count).astype(np.float32)
        self.phase = rng.uniform(0.0, 6.28318, size=count).astype(np.float32)
        self.swirl_amp = rng.uniform(0.28, 0.85, size=count).astype(np.float32)
        self._time = 0.0

        self.instance_data = np.empty((count, 5), dtype=np.float32)
        self.instance_data[:, :3] = self.pos
        self.instance_data[:, 3] = self.sizes
        self.instance_data[:, 4] = 0.88

        self.vao, self.quad_vbo, self.inst_vbo = _create_instanced_quad_vao(self.instance_data)

    def update(self, dt: float) -> None:
        self._time += dt
        self.pos[:, 1] -= self.fall_speed * dt
        self.pos[:, 0] += np.sin(self._time * 1.45 + self.phase) * self.swirl_amp * dt * 0.60
        self.pos[:, 2] += np.cos(self._time * 1.15 + self.phase * 1.3) * self.swirl_amp * dt * 0.80

        below = self.pos[:, 1] < self.y_min
        if np.any(below):
            self.pos[below, 1] = self.y_max

        self.pos[:, 0] = self.x_min + np.mod(self.pos[:, 0] - self.x_min, self.x_max - self.x_min)
        self.pos[:, 2] = self.z_min + np.mod(self.pos[:, 2] - self.z_min, self.z_max - self.z_min)

        self.instance_data[:, :3] = self.pos
        glBindBuffer(GL_ARRAY_BUFFER, self.inst_vbo)
        glBufferSubData(GL_ARRAY_BUFFER, 0, self.instance_data.nbytes, self.instance_data)
        glBindBuffer(GL_ARRAY_BUFFER, 0)

    def draw(self) -> None:
        glBindVertexArray(self.vao)
        glDrawArraysInstanced(GL_TRIANGLES, 0, 6, self.count)
        glBindVertexArray(0)


class SteamParticleSystem:
    """Rising, curling, fading translucent steam plume above the hot teacup on the desk."""

    def __init__(self, origin: tuple[float, float, float], count: int = 85, seed: int = 77) -> None:
        self.origin = np.array(origin, dtype=np.float32)
        self.count = count
        self.rng = np.random.default_rng(seed)

        self.max_life = self.rng.uniform(1.6, 2.8, size=count).astype(np.float32)
        # Stagger initial ages so steam plume is already continuously formed at t=0
        self.age = (self.rng.random(count).astype(np.float32)) * self.max_life

        self.spawn_offset = np.zeros((count, 2), dtype=np.float32)
        self._respawn_indices(np.arange(count))

        self.rise_speed = self.rng.uniform(0.11, 0.19, size=count).astype(np.float32)
        self.phase = self.rng.uniform(0.0, 6.28318, size=count).astype(np.float32)
        self.curl_radius = self.rng.uniform(0.010, 0.028, size=count).astype(np.float32)
        self.base_size = self.rng.uniform(0.024, 0.040, size=count).astype(np.float32)
        self._time = 0.0

        self.instance_data = np.zeros((count, 5), dtype=np.float32)
        self.vao, self.quad_vbo, self.inst_vbo = _create_instanced_quad_vao(self.instance_data)
        self.update(0.01)

    def _respawn_indices(self, idxs: np.ndarray) -> None:
        n = len(idxs)
        r = 0.026 * np.sqrt(self.rng.random(n).astype(np.float32))
        ang = self.rng.uniform(0.0, 6.28318, size=n).astype(np.float32)
        self.spawn_offset[idxs, 0] = r * np.cos(ang)
        self.spawn_offset[idxs, 1] = r * np.sin(ang)

    def update(self, dt: float) -> None:
        self._time += dt
        self.age += dt
        expired = np.where(self.age >= self.max_life)[0]
        if len(expired) > 0:
            self.age[expired] = np.mod(self.age[expired], self.max_life[expired])
            self._respawn_indices(expired)

        life_t = np.clip(self.age / self.max_life, 0.0, 1.0)
        y = self.origin[1] + self.age * self.rise_speed
        # Helical curl + subtle indoor air draft from cracked-open right window (-X drift)
        curl_x = np.sin(self.age * 3.8 + self.phase) * self.curl_radius * (0.4 + 1.4 * life_t)
        curl_z = np.cos(self.age * 3.3 + self.phase * 1.2) * self.curl_radius * (0.4 + 1.4 * life_t)
        draft_x = -0.022 * (life_t ** 1.4)

        self.instance_data[:, 0] = self.origin[0] + self.spawn_offset[:, 0] + curl_x + draft_x
        self.instance_data[:, 1] = y
        self.instance_data[:, 2] = self.origin[2] + self.spawn_offset[:, 1] + curl_z
        # Puff expands as it rises and cools
        self.instance_data[:, 3] = self.base_size * (0.75 + 1.85 * life_t)
        # Smooth fade-in at liquid surface and smooth fade-out at top of plume
        fade_in = np.clip(life_t / 0.18, 0.0, 1.0)
        fade_out = (1.0 - life_t) ** 1.35
        self.instance_data[:, 4] = 0.28 * fade_in * fade_out

        glBindBuffer(GL_ARRAY_BUFFER, self.inst_vbo)
        glBufferSubData(GL_ARRAY_BUFFER, 0, self.instance_data.nbytes, self.instance_data)
        glBindBuffer(GL_ARRAY_BUFFER, 0)

    def draw(self) -> None:
        glBindVertexArray(self.vao)
        glDrawArraysInstanced(GL_TRIANGLES, 0, 6, self.count)
        glBindVertexArray(0)
