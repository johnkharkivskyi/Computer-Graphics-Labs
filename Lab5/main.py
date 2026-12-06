"""Lab 5: Interactive 3D OpenGL 3.3 Core Scene — Student Room Interior & Winter Landscape.

Author: Ivan Kharkivskyi (KN-1624), NTU "KhPI"
Stack: Python, PyOpenGL (Core Profile 3.3), GLFW, GLSL 330 Shaders, VAO/VBO/EBO, glTF 2.0, Spatial Audio.
"""

from __future__ import annotations
import argparse
import os
import sys
import time
import numpy as np
from PIL import Image
import glfw
from OpenGL.GL import (
    GL_BLEND,
    GL_COLOR_BUFFER_BIT,
    GL_DEPTH_BUFFER_BIT,
    GL_DEPTH_TEST,
    GL_FALSE,
    GL_FRAMEBUFFER,
    GL_MULTISAMPLE,
    GL_ONE_MINUS_SRC_ALPHA,
    GL_PACK_ALIGNMENT,
    GL_RGB,
    GL_SRC_ALPHA,
    GL_TEXTURE0,
    GL_TEXTURE1,
    GL_TEXTURE2,
    GL_TEXTURE_2D,
    GL_TRUE,
    GL_UNSIGNED_BYTE,
    glActiveTexture,
    glBindFramebuffer,
    glBindTexture,
    glBlendFunc,
    glClear,
    glClearColor,
    glDepthMask,
    glDisable,
    glEnable,
    glPixelStorei,
    glReadPixels,
    glViewport,
)

LAB5_DIR = os.path.dirname(os.path.abspath(__file__))
if LAB5_DIR not in sys.path:
    sys.path.insert(0, LAB5_DIR)

from engine.audio import WindAudioController
from engine.camera import Camera
from engine.math3d import look_at, normalize, ortho
from engine.particles import SnowParticleSystem, SteamParticleSystem
from engine.shaders import (
    MAIN_FRAG,
    MAIN_VERT,
    PARTICLE_FRAG,
    PARTICLE_VERT,
    SHADOW_FRAG,
    SHADOW_VERT,
    ShaderProgram,
    ShadowMapFBO,
)
from engine.textures import build_all_textures
from scene.builder import RenderItem, RoomWinterScene


CONTROLS_BANNER = """
================================================================================
  Лабораторна робота №5 — OpenGL 3.3 Core (Інтер'єр кімнати + Зимовий пейзаж)
================================================================================
  Керування камерою:
    W, A, S, D        — переміщення вперед / вліво / назад / вправо
    Space або E       — підйом вгору
    Left Shift або Q  — спуск вниз (Left Ctrl — прискорення)
    Миша або Стрілки  — плавний огляд навколо (Pitch / Yaw)
    Tab / ПКМ         — захопити або звільнити курсор миші
    C                 — автоматичний обліт складною траєкторією (Catmull-Rom)
    F1 .. F6          — швидкий перехід між ракурсами (стіл, вікно, коридор, двір)

  Освітлення, анімація, звук та спецефекти:
    1 — Спрямоване зимове світло з вікна (Directional Light)    [УВІМК/ВИМК]
    2 — Основна тепла стельова лампа кімнати й коридору         [УВІМК/ВИМК]
    3 — Настільне RGB-підсвічування мікрофона                   [УВІМК/ВИМК]
    4 — Світіння годинника 18:11 та ліхтаря за вікном           [УВІМК/ВИМК]
    O — Привідкрити / зачинити праву стулку вікна (змінює вітер!)
    V — Увімкнути / вимкнути FPV-дрон за вікном
    M — Увімкнути / вимкнути звук (вітер + FPV-дрон)
    B — Підняти / опустити горизонтальні жалюзі на вікні
    F — Атмосферний зимовий туман (Fog)                         [УВІМК/ВИМК]
    H — М'які карти тіней (PCF Shadow Mapping)                  [УВІМК/ВИМК]
    N — Системи частинок (снігопад за вікном + пара чаю)        [УВІМК/ВИМК]
    P — Зберегти скріншот у Lab5/screenshots/
    Esc — Вихід
================================================================================
"""


class Lab5Application:
    def __init__(self, width: int = 1440, height: int = 860, visible: bool = True) -> None:
        if not glfw.init():
            raise RuntimeError("Не вдалося ініціалізувати GLFW.")

        glfw.window_hint(glfw.CONTEXT_VERSION_MAJOR, 3)
        glfw.window_hint(glfw.CONTEXT_VERSION_MINOR, 3)
        glfw.window_hint(glfw.OPENGL_PROFILE, glfw.OPENGL_CORE_PROFILE)
        glfw.window_hint(glfw.SAMPLES, 4)
        glfw.window_hint(glfw.VISIBLE, glfw.TRUE if visible else glfw.FALSE)

        self.window = glfw.create_window(
            width,
            height,
            "Lab 5 OpenGL 3.3 — Інтер'єр кімнати та зимовий пейзаж (Іван Харківський, КН-1624)",
            None,
            None,
        )
        if not self.window:
            glfw.terminate()
            raise RuntimeError("Не вдалося створити вікно OpenGL 3.3 Core.")

        glfw.make_context_current(self.window)
        if visible:
            glfw.swap_interval(1)

        self.fb_width, self.fb_height = glfw.get_framebuffer_size(self.window)
        glEnable(GL_DEPTH_TEST)
        glEnable(GL_MULTISAMPLE)

        # Shaders & Shadow FBO
        self.shadow_shader = ShaderProgram(SHADOW_VERT, SHADOW_FRAG)
        self.main_shader = ShaderProgram(MAIN_VERT, MAIN_FRAG)
        self.particle_shader = ShaderProgram(PARTICLE_VERT, PARTICLE_FRAG)
        self.shadow_fbo = ShadowMapFBO(2048, 2048)

        # Textures, Scene Graph (with glTF models), Particle Systems, Camera & Spatial Wind Audio
        self.textures = build_all_textures()
        self.scene = RoomWinterScene(self.textures)
        self.snow = SnowParticleSystem(count=900)
        self.steam = SteamParticleSystem(origin=RoomWinterScene.TEA_STEAM_ORIGIN, count=90)
        self.camera = Camera()

        wind_wav = os.path.join(LAB5_DIR, "assets", "audio", "winter_wind.wav")
        drone_wav = os.path.join(LAB5_DIR, "assets", "audio", "fpv_drone.wav")
        self.wind_audio = WindAudioController(wind_wav, drone_wav, enabled=visible)

        # Feature & Light Toggles
        self.light_dir_on = True      # Key 1
        self.light_ceil_on = True     # Key 2 (Room + Hallway ceiling lamps)
        self.light_desk_on = True     # Key 3
        self.light_accent_on = True   # Key 4 (Corner clock + outdoor streetlamp)
        self.fog_enabled = True       # Key F
        self.shadows_enabled = True   # Key H
        self.particles_enabled = True # Key N

        # Input tracking
        self.cursor_captured = False
        self.rmb_held = False
        self.last_mouse_x = width * 0.5
        self.last_mouse_y = height * 0.5
        self.first_mouse = True

        glfw.set_framebuffer_size_callback(self.window, self._on_framebuffer_resize)
        glfw.set_key_callback(self.window, self._on_key)
        glfw.set_cursor_pos_callback(self.window, self._on_mouse_move)
        glfw.set_mouse_button_callback(self.window, self._on_mouse_button)

    def _on_framebuffer_resize(self, _win, width: int, height: int) -> None:
        self.fb_width = max(1, width)
        self.fb_height = max(1, height)
        glViewport(0, 0, self.fb_width, self.fb_height)

    def _set_cursor_capture(self, captured: bool) -> None:
        self.cursor_captured = captured
        self.first_mouse = True
        mode = glfw.CURSOR_DISABLED if captured else glfw.CURSOR_NORMAL
        glfw.set_input_mode(self.window, glfw.CURSOR, mode)

    def _on_mouse_button(self, _win, button: int, action: int, _mods: int) -> None:
        if button == glfw.MOUSE_BUTTON_RIGHT:
            self.rmb_held = action == glfw.PRESS
            self.first_mouse = True
        elif button == glfw.MOUSE_BUTTON_LEFT and action == glfw.PRESS and not self.cursor_captured:
            self._set_cursor_capture(True)

    def _on_mouse_move(self, _win, xpos: float, ypos: float) -> None:
        if not (self.cursor_captured or self.rmb_held):
            self.last_mouse_x, self.last_mouse_y = xpos, ypos
            return
        if self.first_mouse:
            self.last_mouse_x, self.last_mouse_y = xpos, ypos
            self.first_mouse = False
            return
        dx = xpos - self.last_mouse_x
        dy = self.last_mouse_y - ypos
        self.last_mouse_x, self.last_mouse_y = xpos, ypos
        self.camera.process_mouse(dx, dy)

    def _on_key(self, win, key: int, _scancode: int, action: int, _mods: int) -> None:
        if action != glfw.PRESS:
            return
        if key == glfw.KEY_ESCAPE:
            glfw.set_window_should_close(win, True)
        elif key == glfw.KEY_TAB:
            self._set_cursor_capture(not self.cursor_captured)
        elif key == glfw.KEY_C:
            self.camera.auto_orbit = not self.camera.auto_orbit
        elif key == glfw.KEY_1:
            self.light_dir_on = not self.light_dir_on
        elif key == glfw.KEY_2:
            self.light_ceil_on = not self.light_ceil_on
        elif key == glfw.KEY_3:
            self.light_desk_on = not self.light_desk_on
        elif key == glfw.KEY_4:
            self.light_accent_on = not self.light_accent_on
        elif key == glfw.KEY_O:
            self.scene.window_ajar = not self.scene.window_ajar
        elif key == glfw.KEY_V:
            if self.scene.drone_node is not None:
                self.scene.drone_node.visible = not self.scene.drone_node.visible
        elif key == glfw.KEY_M:
            self.wind_audio.toggle_mute()
        elif key == glfw.KEY_B:
            self.scene.blinds_open = not self.scene.blinds_open
        elif key == glfw.KEY_F:
            self.fog_enabled = not self.fog_enabled
        elif key == glfw.KEY_H:
            self.shadows_enabled = not self.shadows_enabled
        elif key == glfw.KEY_N:
            self.particles_enabled = not self.particles_enabled
        elif key == glfw.KEY_P:
            out_dir = os.path.join(LAB5_DIR, "screenshots")
            os.makedirs(out_dir, exist_ok=True)
            fname = os.path.join(out_dir, f"capture_{int(time.time())}.png")
            self.save_screenshot(fname)
            print(f"[Lab 5] Скріншот збережено: {fname}")
        elif glfw.KEY_F1 <= key <= glfw.KEY_F6:
            self.camera.set_preset(key - glfw.KEY_F1)

    def _poll_movement_keys(self) -> dict[str, bool]:
        w = self.window
        pressed = lambda k: glfw.get_key(w, k) == glfw.PRESS
        return {
            "W": pressed(glfw.KEY_W),
            "S": pressed(glfw.KEY_S),
            "A": pressed(glfw.KEY_A),
            "D": pressed(glfw.KEY_D),
            "SPACE": pressed(glfw.KEY_SPACE),
            "E": pressed(glfw.KEY_E),
            "SHIFT": pressed(glfw.KEY_LEFT_SHIFT) or pressed(glfw.KEY_RIGHT_SHIFT),
            "Q": pressed(glfw.KEY_Q),
            "CTRL": pressed(glfw.KEY_LEFT_CONTROL) or pressed(glfw.KEY_RIGHT_CONTROL),
            "UP": pressed(glfw.KEY_UP),
            "DOWN": pressed(glfw.KEY_DOWN),
            "LEFT": pressed(glfw.KEY_LEFT),
            "RIGHT": pressed(glfw.KEY_RIGHT),
        }

    def _compute_light_space_matrix(self) -> tuple[np.ndarray, np.ndarray]:
        dir_to_light = normalize(np.array([0.82, 0.46, -0.24], dtype=np.float32))
        focus = np.array([2.8, 1.1, -0.4], dtype=np.float32)
        light_pos = focus + dir_to_light * 18.0
        light_view = look_at(light_pos, focus, np.array([0.0, 1.0, 0.0], dtype=np.float32))
        light_proj = ortho(-9.5, 9.5, -5.5, 7.5, 1.5, 34.0)
        return light_proj @ light_view, dir_to_light

    def _draw_item(self, shader: ShaderProgram, item: RenderItem) -> None:
        mat = item.material
        shader.set_mat4("u_model", item.world_matrix)
        shader.set_vec4("u_swayParams", (mat.sway[0], mat.sway[1], mat.sway[2], self.scene.time))
        shader.set_vec4("u_baseColor", mat.color)
        shader.set_vec3("u_matParams", (mat.ambient, mat.diffuse, mat.specular))
        shader.set_float("u_shininess", mat.shininess)
        shader.set_vec3("u_emissive", mat.emissive)
        shader.set_vec2("u_uvScale", mat.uv_scale[0], mat.uv_scale[1])
        shader.set_vec2("u_uvOffset", mat.uv_offset[0], mat.uv_offset[1])

        if mat.tex0 is not None:
            shader.set_int("u_useTexture", 1)
            shader.set_int("u_alphaCutout", 1 if mat.alpha_cutout else 0)
            shader.set_int("u_multiTexMode", mat.multi_tex_mode)
            glActiveTexture(GL_TEXTURE0)
            glBindTexture(GL_TEXTURE_2D, mat.tex0)
            if mat.tex1 is not None:
                glActiveTexture(GL_TEXTURE1)
                glBindTexture(GL_TEXTURE_2D, mat.tex1)
        else:
            shader.set_int("u_useTexture", 0)
            shader.set_int("u_alphaCutout", 0)
            shader.set_int("u_multiTexMode", 0)

        item.mesh.draw()

    def render_frame(self) -> None:
        opaque_items, transparent_items = self.scene.collect_render_lists()
        light_space_mat, dir_to_light = self._compute_light_space_matrix()

        # ------------------------------------------------------------------
        # Pass 1: Directional Shadow Map Depth Pass (2048x2048 FBO)
        # ------------------------------------------------------------------
        if self.shadows_enabled and self.light_dir_on:
            glViewport(0, 0, self.shadow_fbo.width, self.shadow_fbo.height)
            glBindFramebuffer(GL_FRAMEBUFFER, self.shadow_fbo.fbo)
            glDepthMask(GL_TRUE)
            glDisable(GL_BLEND)
            glClear(GL_DEPTH_BUFFER_BIT)

            self.shadow_shader.use()
            self.shadow_shader.set_mat4("u_lightSpaceMatrix", light_space_mat)
            for item in opaque_items:
                if not item.material.casts_shadow:
                    continue
                self.shadow_shader.set_mat4("u_model", item.world_matrix)
                sw = item.material.sway
                self.shadow_shader.set_vec4("u_swayParams", (sw[0], sw[1], sw[2], self.scene.time))
                item.mesh.draw()
            glBindFramebuffer(GL_FRAMEBUFFER, 0)

        # ------------------------------------------------------------------
        # Pass 2: Main Opaque Geometry Pass (Blinn-Phong + Shadows + MultiTex + Fog)
        # ------------------------------------------------------------------
        glViewport(0, 0, self.fb_width, self.fb_height)
        glClearColor(0.08, 0.12, 0.22, 1.0)
        glDepthMask(GL_TRUE)
        glEnable(GL_DEPTH_TEST)
        glDisable(GL_BLEND)
        glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)

        aspect = self.fb_width / max(self.fb_height, 1)
        view_mat = self.camera.get_view_matrix()
        proj_mat = self.camera.get_proj_matrix(aspect)

        sh = self.main_shader
        sh.use()
        sh.set_mat4("u_view", view_mat)
        sh.set_mat4("u_proj", proj_mat)
        sh.set_mat4("u_lightSpaceMatrix", light_space_mat)
        sh.set_vec3("u_viewPos", self.camera.position)

        sh.set_int("u_tex0", 0)
        sh.set_int("u_tex1", 1)
        sh.set_int("u_shadowMap", 2)
        glActiveTexture(GL_TEXTURE2)
        glBindTexture(GL_TEXTURE_2D, self.shadow_fbo.depth_tex)
        sh.set_int("u_shadowEnabled", 1 if (self.shadows_enabled and self.light_dir_on) else 0)

        # 1) Directional Light (Winter skylight / moonlight through window)
        sh.set_int("u_dirLightEnabled", 1 if self.light_dir_on else 0)
        sh.set_vec3("u_dirLightDir", dir_to_light)
        sh.set_vec3("u_dirLightColor", (0.52, 0.64, 0.88))

        # 2) Point Light 0 (Warm indoor ceiling lamp) + Point Light 4 (Warm hallway lamp)
        sh.set_int("u_pointEnabled[0]", 1 if self.light_ceil_on else 0)
        sh.set_vec3("u_pointPos[0]", (-0.05, 2.52, 0.05))
        sh.set_vec3("u_pointColor[0]", (1.02, 0.94, 0.84))
        sh.set_vec3("u_pointAtten[0]", (1.0, 0.14, 0.05))

        sh.set_int("u_pointEnabled[4]", 1 if self.light_ceil_on else 0)
        sh.set_vec3("u_pointPos[4]", (-3.32, 2.50, 0.16))
        sh.set_vec3("u_pointColor[4]", (0.98, 0.86, 0.66))
        sh.set_vec3("u_pointAtten[4]", (1.0, 0.22, 0.12))

        # 3) Point Light 1 (Desk RGB studio microphone & monitor glow)
        sh.set_int("u_pointEnabled[1]", 1 if self.light_desk_on else 0)
        sh.set_vec3("u_pointPos[1]", (0.06, 0.96, -1.16))
        sh.set_vec3("u_pointColor[1]", self.scene.mic_light_color)
        sh.set_vec3("u_pointAtten[1]", (1.0, 0.70, 1.40))

        # 4) Point Light 2 (Corner wooden LED clock warm amber glow) + Point Light 3 (Outdoor streetlamp)
        sh.set_int("u_pointEnabled[2]", 1 if self.light_accent_on else 0)
        sh.set_vec3("u_pointPos[2]", (1.42, 1.32, -1.25))
        sh.set_vec3("u_pointColor[2]", (0.72, 0.42, 0.14))
        sh.set_vec3("u_pointAtten[2]", (1.0, 0.90, 1.80))

        sh.set_int("u_pointEnabled[3]", 1 if self.light_accent_on else 0)
        sh.set_vec3("u_pointPos[3]", (2.32 + 4.65, 2.68, -0.95))
        sh.set_vec3("u_pointColor[3]", (1.15, 0.86, 0.46))
        sh.set_vec3("u_pointAtten[3]", (1.0, 0.11, 0.028))

        # Atmospheric Winter Fog
        sh.set_int("u_fogEnabled", 1 if self.fog_enabled else 0)
        sh.set_vec3("u_fogColor", (0.16, 0.23, 0.36))
        sh.set_float("u_fogDensity", 0.042)

        for item in opaque_items:
            self._draw_item(sh, item)

        # ------------------------------------------------------------------
        # Pass 3: Sorted Translucent Surfaces & Particle Systems (Snow + Tea Steam)
        # ------------------------------------------------------------------
        glEnable(GL_BLEND)
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        glDepthMask(GL_FALSE)

        if self.particles_enabled:
            self.particle_shader.use()
            self.particle_shader.set_mat4("u_view", view_mat)
            self.particle_shader.set_mat4("u_proj", proj_mat)
            # Outdoor snowfall
            self.particle_shader.set_vec3("u_particleColor", (0.93, 0.97, 1.0))
            self.particle_shader.set_float("u_softness", 1.7)
            self.snow.draw()

        if transparent_items:
            cam_pos = self.camera.position
            transparent_items.sort(
                key=lambda it: float(np.sum((it.world_center - cam_pos) ** 2)),
                reverse=True,
            )
            sh.use()
            for item in transparent_items:
                self._draw_item(sh, item)

        if self.particles_enabled:
            # Draw rising hot tea steam after tea liquid surface for smooth compositing
            self.particle_shader.use()
            self.particle_shader.set_mat4("u_view", view_mat)
            self.particle_shader.set_mat4("u_proj", proj_mat)
            self.particle_shader.set_vec3("u_particleColor", (0.96, 0.97, 0.99))
            self.particle_shader.set_float("u_softness", 2.3)
            self.steam.draw()

        glDepthMask(GL_TRUE)
        glDisable(GL_BLEND)

    def save_screenshot(self, filepath: str) -> None:
        glPixelStorei(GL_PACK_ALIGNMENT, 1)
        raw = glReadPixels(0, 0, self.fb_width, self.fb_height, GL_RGB, GL_UNSIGNED_BYTE)
        img = Image.frombytes("RGB", (self.fb_width, self.fb_height), raw)
        img = img.transpose(Image.FLIP_TOP_BOTTOM)
        img.save(filepath)

    def _update_window_title(self, fps: float) -> None:
        mode = "АВТООБЛІТ" if self.camera.auto_orbit else "ВІЛЬНА КАМЕРА"
        win_state = "ВІДКР" if self.scene.window_ajar else "ЗАЧИН"
        snd_state = "MUTE" if self.wind_audio.muted else "ON"
        title = (
            f"Lab 5 OpenGL 3.3 | FPS: {fps:5.1f} | [{mode}] | "
            f"Вікно(O):{win_state} Вітер(M):{snd_state} | "
            f"Тіні(H):{'ON' if self.shadows_enabled else 'OFF'} "
            f"Туман(F):{'ON' if self.fog_enabled else 'OFF'} "
            f"Частинки(N):{'ON' if self.particles_enabled else 'OFF'}"
        )
        glfw.set_window_title(self.window, title)

    def cleanup(self) -> None:
        self.wind_audio.stop()
        glfw.terminate()

    def run(self) -> None:
        print(CONTROLS_BANNER)
        prev_time = glfw.get_time()
        fps_accum = 0.0
        fps_frames = 0

        try:
            while not glfw.window_should_close(self.window):
                now = glfw.get_time()
                dt = min(max(now - prev_time, 1e-5), 0.1)
                prev_time = now

                glfw.poll_events()
                keys = self._poll_movement_keys()
                self.camera.update(dt, keys)
                self.scene.update(dt)
                if self.particles_enabled:
                    self.snow.update(dt)
                    self.steam.update(dt)
                self.wind_audio.update_spatial(
                    self.camera.position,
                    self.scene.window_ajar,
                    self.scene.drone_world_pos,
                    bool(self.scene.drone_node and self.scene.drone_node.visible),
                )

                self.render_frame()
                glfw.swap_buffers(self.window)

                fps_accum += dt
                fps_frames += 1
                if fps_accum >= 0.4:
                    self._update_window_title(fps_frames / fps_accum)
                    fps_accum = 0.0
                    fps_frames = 0
        finally:
            self.cleanup()


def capture_automated_screenshots() -> None:
    """Render high-resolution views of the scene for verification and Lab 5 report."""
    out_dir = os.path.join(LAB5_DIR, "screenshots")
    os.makedirs(out_dir, exist_ok=True)

    app = Lab5Application(width=1600, height=960, visible=False)
    # Keep FPV drone out of official PDF report screenshots as requested
    if app.scene.drone_node is not None:
        app.scene.drone_node.visible = False
    for _ in range(30):
        app.scene.update(0.05)
        app.snow.update(0.05)
        app.steam.update(0.05)

    shots = [
        # 1. Main desk & room overview (with teacup + steam, cat statue, real rosewood texture)
        ("01_desk_overview.png", 0, False, True, True, True, True, True),
        # 2. Ajar window sash, curtains, radiator, corner rack & snowy view
        ("02_window_and_curtains.png", 1, False, True, True, True, True, True),
        # 3. Close-up of teacup with rising steam, cat statue, RGB mic, monitors & laptop
        ("03_desk_closeup.png", 2, False, True, True, True, True, True),
        # 4. Looking through cracked-open window at snowfall, snowman & pines
        ("04_winter_landscape_through_window.png", 3, True, True, True, True, True, True),
        # 5. Exterior winter courtyard view (real snow_02 + asphalt_snow textures)
        ("05_exterior_winter_courtyard.png", 4, True, True, True, True, True, True),
        # 6. Left-wall open doorway & cozy hallway interior (parquet, console table, teapot, potted plant, painting)
        ("06_left_doorway_and_hallway.png", 5, False, True, True, True, True, True),
    ]

    for fname, preset_idx, blinds_open, win_ajar, l1, l2, l3, l4 in shots:
        app.camera.set_preset(preset_idx)
        app.scene.blinds_open = blinds_open
        app.scene.window_ajar = win_ajar
        for _ in range(40):
            app.scene.update(0.05)
            app.steam.update(0.03)
        app.light_dir_on = l1
        app.light_ceil_on = l2
        app.light_desk_on = l3
        app.light_accent_on = l4
        app.render_frame()
        path = os.path.join(out_dir, fname)
        app.save_screenshot(path)
        print(f"[Captured] {path}")

    app.cleanup()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Lab 5 OpenGL 3.3 3D Scene")
    parser.add_argument(
        "--capture-screenshots",
        action="store_true",
        help="Render high-resolution scene screenshots to Lab5/screenshots/ and exit.",
    )
    args = parser.parse_args()
    if args.capture_screenshots:
        capture_automated_screenshots()
    else:
        Lab5Application().run()
