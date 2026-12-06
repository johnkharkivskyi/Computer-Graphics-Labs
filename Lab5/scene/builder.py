"""Hierarchical Scene Graph assembling the student's room interior and snowy winter exterior."""

from __future__ import annotations
from dataclasses import dataclass, field
import colorsys
import math
import os
import numpy as np

from engine.gltf_loader import GLTFPart, load_gltf_parts
from engine.math3d import identity, trs
from engine.primitives import (
    Mesh,
    create_box,
    create_cone,
    create_curtain,
    create_cylinder,
    create_quad_xy,
    create_rounded_panel,
    create_snow_terrain,
    create_sphere,
    create_torus,
)


@dataclass
class Material:
    color: tuple[float, float, float, float] = (1.0, 1.0, 1.0, 1.0)
    ambient: float = 0.85
    diffuse: float = 0.90
    specular: float = 0.25
    shininess: float = 32.0
    emissive: tuple[float, float, float] = (0.0, 0.0, 0.0)
    tex0: int | None = None
    tex1: int | None = None
    alpha_cutout: bool = False
    multi_tex_mode: int = 0
    uv_scale: tuple[float, float] = (1.0, 1.0)
    uv_offset: tuple[float, float] = (0.0, 0.0)
    transparent: bool = False
    casts_shadow: bool = True
    sway: tuple[float, float, float] = (0.0, 0.0, 0.0)  # (amp, freq, minY)


@dataclass
class RenderItem:
    world_matrix: np.ndarray
    mesh: Mesh
    material: Material
    world_center: np.ndarray


class SceneNode:
    """Hierarchical scene graph node: world_matrix = parent.world_matrix @ local_matrix."""

    def __init__(
        self,
        name: str = "node",
        pos: tuple[float, float, float] = (0.0, 0.0, 0.0),
        rot: tuple[float, float, float] = (0.0, 0.0, 0.0),
        scl: tuple[float, float, float] = (1.0, 1.0, 1.0),
        mesh: Mesh | None = None,
        material: Material | None = None,
    ) -> None:
        self.name = name
        self.pos = pos
        self.rot = rot
        self.scl = scl
        self.mesh = mesh
        self.material = material
        self.visible = True
        self.children: list[SceneNode] = []

    def add(self, child: SceneNode) -> SceneNode:
        self.children.append(child)
        return child

    def local_matrix(self) -> np.ndarray:
        return trs(self.pos, self.rot, self.scl)

    def collect(
        self,
        parent_mat: np.ndarray,
        opaque_out: list[RenderItem],
        transparent_out: list[RenderItem],
    ) -> None:
        if not self.visible:
            return
        world = parent_mat @ self.local_matrix()
        if self.mesh is not None and self.material is not None:
            center = world[:3, 3].copy()
            item = RenderItem(world, self.mesh, self.material, center)
            if self.material.transparent or self.material.color[3] < 0.995:
                transparent_out.append(item)
            else:
                opaque_out.append(item)
        for ch in self.children:
            ch.collect(world, opaque_out, transparent_out)


def outdoor_terrain_y(local_x: float, world_z: float) -> float:
    """Exact height formula matching create_snow_terrain (with exterior ground base at y=-0.12)."""
    wall_blend = min(max((local_x - 0.8) / 3.0, 0.0), 1.0)
    path_center = 5.6 + 0.9 * math.sin(world_z * 0.22)
    path_depress = -0.11 * math.exp(-((local_x - path_center) ** 2) / 1.1)
    hills = (
        0.22 * math.sin(local_x * 0.33 + 0.4) * math.cos(world_z * 0.27)
        + 0.14 * math.sin(local_x * 0.75 - world_z * 0.55)
        + 0.45 * max(0.0, (local_x - 13.0) / 15.0) ** 1.4 * (0.6 + 0.4 * math.cos(world_z * 0.21))
    )
    return -0.12 + wall_blend * (hills + path_depress)


class RoomWinterScene:
    """Complete 3D scene of Ivan's room interior + snowy winter courtyard outside the window."""

    EXTERIOR_WALL_X = 2.32
    TEA_CUP_POS = (-0.49, 0.740, -1.27)
    TEA_STEAM_ORIGIN = (-0.49, 0.825, -1.27)

    def __init__(self, textures: dict[str, int]) -> None:
        self.tex = textures
        self.meshes: dict[str, Mesh] = {
            "box": create_box(),
            "quad": create_quad_xy(),
            "sphere": create_sphere(32, 20),
            "cyl": create_cylinder(32, 0.5, 0.5, 1.0),
            "frustum_cup": create_cylinder(28, 0.50, 0.36, 1.0),
            "frustum_bottle": create_cylinder(28, 0.22, 0.50, 1.0),
            "cone": create_cone(32, 0.5, 1.0),
            "torus": create_torus(0.36, 0.14, 36, 18, 1.0),
            "headband": create_torus(0.42, 0.065, 32, 14, 0.52),
            "curtain_pleat": create_curtain(folds=9, depth=0.05, gather_bottom=0.0),
            "curtain_lace": create_curtain(folds=6, depth=0.038, gather_bottom=0.22),
            "rounded_panel": create_rounded_panel(14),
            "terrain": create_snow_terrain(width_x=34.0, depth_z=38.0, segs_x=84, segs_z=84),
        }
        self.external_models: dict[str, dict[str, GLTFPart]] = self._load_external_models()

        self.root = SceneNode("root")
        self.time = 0.0

        # Dynamic animated references
        self.mic_glow_mat: Material | None = None
        self.mic_light_color = np.array([0.20, 0.92, 0.78], dtype=np.float32)
        self.router_led_mat: Material | None = None
        self.blinds_node: SceneNode | None = None
        self.blinds_open = False      # Toggle with 'B': raises/lowers left-sash Venetian blinds
        self.blinds_factor = 0.38
        self.right_sash_pivot: SceneNode | None = None
        self.lace_curtain_mat: Material | None = None
        self.window_ajar = True       # Cracked open by default for winter wind! Toggle with 'O'
        self.window_open_deg = 17.0
        self.chair_node: SceneNode | None = None
        self.drone_node: SceneNode | None = None
        self.drone_prop_nodes: list[tuple[SceneNode, float]] = []
        self.drone_prop_angle = 0.0
        self.drone_world_pos = np.array([3.55, 1.48, -0.12], dtype=np.float32)

        self._build_room_shell()
        self._build_left_doorway_and_hallway()
        self._build_desks_and_clothes()
        self._build_desk_electronics()
        self._build_external_desk_items()
        self._build_chair()
        self._build_wall_shelf()
        self._build_corner_rack()
        self._build_window_curtains_radiator()
        self._build_winter_exterior()
        self._build_fpv_drone()

    def _load_external_models(self) -> dict[str, dict[str, GLTFPart]]:
        models_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "assets",
            "models",
        )
        loaded: dict[str, dict[str, GLTFPart]] = {}
        for mid in ("tea_set_01", "potted_plant_02", "side_table_tall_01", "concrete_cat_statue"):
            gpath = os.path.join(models_dir, mid, f"{mid}_1k.gltf")
            if os.path.exists(gpath):
                loaded[mid] = load_gltf_parts(gpath)
        return loaded

    # ------------------------------------------------------------------
    # 1. Room Shell (Floor, Walls, Ceiling, Baseboards, Ceiling Lamp, Door)
    # ------------------------------------------------------------------
    def _build_room_shell(self) -> None:
        room = self.root.add(SceneNode("room_shell"))
        box = self.meshes["box"]
        cyl = self.meshes["cyl"]
        sphere = self.meshes["sphere"]

        wall_mat = Material(
            color=(1.0, 1.0, 1.0, 1.0),
            tex0=self.tex["wallpaper"],
            uv_scale=(3.0, 2.0),
            specular=0.08,
            shininess=12.0,
        )
        back_wall_mat = Material(
            color=(1.0, 1.0, 1.0, 1.0),
            tex0=self.tex["wallpaper_back"],
            uv_scale=(1.0, 1.0),
            specular=0.08,
            shininess=12.0,
        )
        ext_wall_mat = Material(
            color=(0.76, 0.78, 0.83, 1.0),
            tex0=self.tex["wallpaper"],
            uv_scale=(4.0, 3.0),
            specular=0.10,
            shininess=10.0,
            casts_shadow=False,
        )
        floor_mat = Material(
            color=(1.0, 1.0, 1.0, 1.0),
            tex0=self.tex["floor_linoleum"],
            uv_scale=(3.5, 3.0),
            specular=0.38,
            shininess=42.0,
        )
        ceil_mat = Material(
            color=(0.95, 0.95, 0.96, 1.0),
            specular=0.05,
            shininess=8.0,
            casts_shadow=True,
        )

        # Floor: x in [-2.25, 2.20], z in [-1.88, 1.92], top at y=0.0
        room.add(SceneNode("floor", pos=(-0.025, -0.05, 0.02), scl=(4.45, 0.10, 3.80), mesh=box, material=floor_mat))
        # Under-desk soft beige rug (visible under desk in Photo 1)
        rug_mat = Material(tex0=self.tex["carpet_beige"], uv_scale=(2.0, 2.0), specular=0.04, shininess=6.0)
        room.add(SceneNode("under_desk_rug", pos=(0.10, 0.003, -1.24), scl=(1.32, 0.006, 1.06), mesh=box, material=rug_mat))

        # Ceiling: bottom at y=2.72
        room.add(SceneNode("ceiling", pos=(-0.025, 2.77, 0.02), scl=(4.55, 0.10, 3.90), mesh=box, material=ceil_mat))

        # Back wall (-Z, inner face at z = -1.80)
        room.add(SceneNode("wall_back", pos=(-0.075, 1.36, -1.86), scl=(4.25, 2.72, 0.12), mesh=box, material=back_wall_mat))
        # Front wall (+Z, inner face at z = +1.85)
        room.add(SceneNode("wall_front", pos=(-0.075, 1.36, 1.91), scl=(4.25, 2.72, 0.12), mesh=box, material=wall_mat))

        # Left wall (-X, inner face at x = -2.20) WITH Open Doorway at z in [-0.30, +0.62], y in [0.0, 2.08]
        room.add(SceneNode("wall_left_north", pos=(-2.26, 1.36, -1.11), scl=(0.12, 2.72, 1.62), mesh=box, material=wall_mat))
        room.add(SceneNode("wall_left_south", pos=(-2.26, 1.36, 1.295), scl=(0.12, 2.72, 1.35), mesh=box, material=wall_mat))
        room.add(SceneNode("wall_left_lintel", pos=(-2.26, 2.40, 0.16), scl=(0.12, 0.64, 0.92), mesh=box, material=wall_mat))

        # Right wall (+X) with Window Opening: z in [-0.88, +0.52], y in [0.78, 2.22]
        # Inner room face x = 2.05, exterior face x = 2.32 (thickness 0.27)
        # 1) North right-wall segment: z in [-1.92, -0.88] (length 1.04, center -1.40)
        room.add(SceneNode("wall_right_north", pos=(2.185, 1.36, -1.40), scl=(0.27, 2.72, 1.04), mesh=box, material=wall_mat))
        # 2) South right-wall segment: z in [+0.52, +1.97] (length 1.45, center +1.245)
        room.add(SceneNode("wall_right_south", pos=(2.185, 1.36, 1.245), scl=(0.27, 2.72, 1.45), mesh=box, material=wall_mat))
        # 3) Upper window lintel: z in [-0.88, +0.52] (length 1.40, center -0.18), y in [2.22, 2.72]
        room.add(SceneNode("wall_right_top", pos=(2.185, 2.47, -0.18), scl=(0.27, 0.50, 1.40), mesh=box, material=wall_mat))
        # 4) Lower radiator niche wall: z in [-0.88, +0.52], y in [0.0, 0.78], recessed x in [2.16, 2.32]
        room.add(SceneNode("wall_right_bottom", pos=(2.24, 0.39, -0.18), scl=(0.16, 0.78, 1.40), mesh=box, material=wall_mat))

        # Exterior building facade continuation along x = 2.32 so looking from outside looks like a real building!
        room.add(SceneNode("facade_ext_north", pos=(2.26, 1.36, -4.42), scl=(0.12, 2.72, 5.00), mesh=box, material=ext_wall_mat))
        room.add(SceneNode("facade_ext_south", pos=(2.26, 1.36, 4.47), scl=(0.12, 2.72, 5.00), mesh=box, material=ext_wall_mat))
        room.add(SceneNode("facade_ext_upper", pos=(2.26, 3.52, 0.025), scl=(0.12, 1.60, 13.89), mesh=box, material=ext_wall_mat))
        room.add(
            SceneNode(
                "facade_roof_cornice",
                pos=(2.34, 4.36, 0.025),
                scl=(0.32, 0.12, 14.0),
                mesh=box,
                material=Material(tex0=self.tex["snow_fresh"], specular=0.3, casts_shadow=False),
            )
        )

        # Wooden baseboards along floor (split around left-wall doorway z in [-0.30, +0.62])
        bb_mat = Material(tex0=self.tex["shelf_wood"], specular=0.25, shininess=24.0)
        room.add(SceneNode("bb_back", pos=(-0.075, 0.03, -1.79), scl=(4.24, 0.06, 0.02), mesh=box, material=bb_mat))
        room.add(SceneNode("bb_left_north", pos=(-2.19, 0.03, -1.05), scl=(0.02, 0.06, 1.48), mesh=box, material=bb_mat))
        room.add(SceneNode("bb_left_south", pos=(-2.19, 0.03, 1.23), scl=(0.02, 0.06, 1.22), mesh=box, material=bb_mat))
        room.add(SceneNode("bb_front", pos=(-0.075, 0.03, 1.84), scl=(4.24, 0.06, 0.02), mesh=box, material=bb_mat))

        # Warm Ceiling Chandelier / Plafond at (0.0, 2.72, 0.05) (visual source for Light #2)
        lamp = room.add(SceneNode("ceiling_lamp", pos=(-0.05, 2.72, 0.05)))
        lamp.add(
            SceneNode(
                "mount",
                pos=(0.0, -0.025, 0.0),
                scl=(0.28, 0.05, 0.28),
                mesh=cyl,
                material=Material(color=(0.86, 0.86, 0.88, 1.0), specular=0.5, shininess=48.0, casts_shadow=False),
            )
        )
        lamp.add(
            SceneNode(
                "diffuser",
                pos=(0.0, -0.09, 0.0),
                scl=(0.42, 0.14, 0.42),
                mesh=sphere,
                material=Material(
                    color=(1.0, 0.95, 0.84, 1.0),
                    emissive=(0.95, 0.85, 0.65),
                    casts_shadow=False,
                ),
            )
        )

    # ------------------------------------------------------------------
    # 1b. Left-Wall Open Doorway + Adjacent Hallway Interior (+ glTF Models)
    # ------------------------------------------------------------------
    def _build_left_doorway_and_hallway(self) -> None:
        hall = self.root.add(SceneNode("left_doorway_and_hallway"))
        box = self.meshes["box"]
        quad = self.meshes["quad"]
        cyl = self.meshes["cyl"]
        sphere = self.meshes["sphere"]

        frame_mat = Material(tex0=self.tex["shelf_wood"], specular=0.35, shininess=32.0)
        door_wood = Material(tex0=self.tex["desk_wood"], specular=0.48, shininess=52.0)
        brass = Material(color=(0.86, 0.73, 0.36, 1.0), specular=0.88, shininess=96.0)

        # Doorway jambs & lintel around z in [-0.30, +0.62], y in [0.0, 2.08], x = -2.26
        hall.add(SceneNode("jamb_n", pos=(-2.26, 1.04, -0.285), scl=(0.15, 2.08, 0.035), mesh=box, material=frame_mat))
        hall.add(SceneNode("jamb_s", pos=(-2.26, 1.04, 0.605), scl=(0.15, 2.08, 0.035), mesh=box, material=frame_mat))
        hall.add(SceneNode("jamb_top", pos=(-2.26, 2.065, 0.16), scl=(0.15, 0.04, 0.94), mesh=box, material=frame_mat))
        hall.add(SceneNode("threshold", pos=(-2.26, 0.006, 0.16), scl=(0.14, 0.012, 0.88), mesh=box, material=frame_mat))

        # Open wooden door leaf pivoted at (-2.32, 0.0, -0.265) swung -78 deg into the hallway!
        door_pivot = hall.add(SceneNode("open_door_pivot", pos=(-2.32, 0.0, -0.265), rot=(0.0, -78.0, 0.0)))
        door_pivot.add(SceneNode("leaf", pos=(0.0, 1.02, 0.425), scl=(0.042, 2.02, 0.85), mesh=box, material=door_wood))
        # Decorative recessed panel trims & dual-sided brass handles
        door_pivot.add(SceneNode("trim_upper", pos=(0.0, 1.46, 0.425), scl=(0.048, 0.72, 0.62), mesh=box, material=frame_mat))
        door_pivot.add(SceneNode("trim_lower", pos=(0.0, 0.54, 0.425), scl=(0.048, 0.68, 0.62), mesh=box, material=frame_mat))
        door_pivot.add(SceneNode("handle_in", pos=(0.042, 0.98, 0.74), scl=(0.04, 0.022, 0.12), mesh=box, material=brass))
        door_pivot.add(SceneNode("handle_out", pos=(-0.042, 0.98, 0.74), scl=(0.04, 0.022, 0.12), mesh=box, material=brass))

        # --- Hallway Bounding Space: x in [-4.40, -2.32], z in [-1.85, +1.85], y in [0.0, 2.72] ---
        parquet_mat = Material(
            tex0=self.tex["hallway_parquet"],
            uv_scale=(2.2, 3.2),
            specular=0.45,
            shininess=48.0,
        )
        plaster_mat = Material(
            tex0=self.tex["hallway_plaster"],
            uv_scale=(2.5, 1.8),
            specular=0.08,
            shininess=12.0,
        )
        ceil_mat = Material(color=(0.95, 0.94, 0.92, 1.0), specular=0.05, casts_shadow=True)

        hall.add(SceneNode("hall_floor", pos=(-3.36, -0.05, 0.02), scl=(2.12, 0.10, 3.80), mesh=box, material=parquet_mat))
        hall.add(SceneNode("hall_ceiling", pos=(-3.36, 2.77, 0.02), scl=(2.16, 0.10, 3.86), mesh=box, material=ceil_mat))
        hall.add(SceneNode("hall_wall_far", pos=(-4.42, 1.36, 0.02), scl=(0.10, 2.72, 3.84), mesh=box, material=plaster_mat))
        hall.add(SceneNode("hall_wall_north", pos=(-3.36, 1.36, -1.86), scl=(2.12, 2.72, 0.12), mesh=box, material=plaster_mat))
        hall.add(SceneNode("hall_wall_south", pos=(-3.36, 1.36, 1.91), scl=(2.12, 2.72, 0.12), mesh=box, material=plaster_mat))
        hall.add(SceneNode("hall_bb_far", pos=(-4.36, 0.03, 0.02), scl=(0.02, 0.06, 3.68), mesh=box, material=frame_mat))

        # Warm Hallway Runner Rug
        runner_mat = Material(color=(0.56, 0.20, 0.22, 1.0), tex0=self.tex["carpet_beige"], uv_scale=(1.5, 3.0), specular=0.05)
        hall.add(SceneNode("hall_runner", pos=(-3.28, 0.004, 0.18), scl=(0.82, 0.007, 2.45), mesh=box, material=runner_mat))
        hall.add(SceneNode("hall_runner_border", pos=(-3.28, 0.003, 0.18), scl=(0.90, 0.005, 2.53), mesh=box, material=Material(color=(0.84, 0.76, 0.62, 1.0))))

        # Warm Hallway Ceiling Light Fixture at (-3.32, 2.72, 0.16)
        hlamp = hall.add(SceneNode("hall_lamp", pos=(-3.32, 2.72, 0.16)))
        hlamp.add(SceneNode("mount", pos=(0.0, -0.02, 0.0), scl=(0.22, 0.04, 0.22), mesh=cyl, material=frame_mat))
        hlamp.add(
            SceneNode(
                "globe",
                pos=(0.0, -0.08, 0.0),
                scl=(0.32, 0.13, 0.32),
                mesh=sphere,
                material=Material(color=(1.0, 0.92, 0.76, 1.0), emissive=(1.05, 0.88, 0.62), casts_shadow=False),
            )
        )

        # Framed Winter Mountain Artwork on the opposite hallway wall (directly visible through open doorway!)
        art = hall.add(SceneNode("hall_artwork", pos=(-4.36, 1.52, 0.22), rot=(0.0, 90.0, 0.0)))
        art.add(SceneNode("frame", pos=(0.0, 0.0, 0.0), scl=(0.86, 0.64, 0.03), mesh=box, material=frame_mat))
        art.add(
            SceneNode(
                "canvas",
                pos=(0.0, 0.0, 0.017),
                scl=(0.78, 0.56, 1.0),
                mesh=quad,
                material=Material(tex0=self.tex["hallway_painting"], specular=0.20, shininess=24.0),
            )
        )

        # --- Downloaded 3D Model #1 in Hallway: side_table_tall_01 (Wooden Console Table) ---
        table_y_top = 0.761
        if "side_table_tall_01" in self.external_models:
            st_part = next(iter(self.external_models["side_table_tall_01"].values()))
            hall.add(
                SceneNode(
                    "gltf_hall_side_table",
                    pos=(-4.02, 0.0, 0.22),
                    scl=(1.25, 1.0, 1.75),
                    mesh=st_part.mesh,
                    material=Material(tex0=st_part.tex_id, specular=0.38, shininess=36.0),
                )
            )
        else:
            hall.add(SceneNode("fallback_table", pos=(-4.02, 0.38, 0.22), scl=(0.42, 0.76, 0.68), mesh=box, material=frame_mat))

        # --- Downloaded 3D Model #2 in Hallway: tea_set_01 Teapot + Lid + Tray on Console Table ---
        if "tea_set_01" in self.external_models:
            tset = self.external_models["tea_set_01"]
            porcelain_mat = lambda p: Material(tex0=p.tex_id, specular=0.82, shininess=92.0)
            tray_grp = hall.add(SceneNode("gltf_hall_tea_service", pos=(-4.00, table_y_top, 0.22), rot=(0.0, 90.0, 0.0), scl=(1.35, 1.35, 1.35)))
            if "tea_set_01_plate_large_circular_03" in tset:
                p_plate = tset["tea_set_01_plate_large_circular_03"]
                tray_grp.add(SceneNode("plate", pos=(0.0, 0.001, 0.0), mesh=p_plate.mesh, material=porcelain_mat(p_plate)))
            if "tea_set_01_teapot_01" in tset:
                p_pot = tset["tea_set_01_teapot_01"]
                tray_grp.add(SceneNode("teapot", pos=(0.0, 0.014, 0.0), mesh=p_pot.mesh, material=porcelain_mat(p_pot)))
            if "tea_set_01_teapot_01_lid" in tset:
                p_lid = tset["tea_set_01_teapot_01_lid"]
                tray_grp.add(SceneNode("teapot_lid", pos=(0.0, 0.0155, 0.0), mesh=p_lid.mesh, material=porcelain_mat(p_lid)))

        # --- Downloaded 3D Model #3 in Hallway: potted_plant_02 (Leafy Houseplant with Alpha Cutouts) ---
        if "potted_plant_02" in self.external_models:
            plant_node = hall.add(SceneNode("gltf_hall_potted_plant", pos=(-3.92, 0.0, 0.74), rot=(0.0, 55.0, 0.0), scl=(1.10, 1.10, 1.10)))
            for pname, part in self.external_models["potted_plant_02"].items():
                plant_node.add(
                    SceneNode(
                        pname,
                        pos=part.translation,
                        mesh=part.mesh,
                        material=Material(
                            tex0=part.tex_id,
                            alpha_cutout=part.alpha_cutout,
                            specular=0.28,
                            shininess=26.0,
                            casts_shadow=not part.alpha_cutout,
                        ),
                    )
                )

        # Hallway Coat Stand & Shoe Bench on south side (z = +1.22)
        bench = hall.add(SceneNode("hall_shoe_bench", pos=(-3.98, 0.0, 1.22)))
        bench.add(SceneNode("seat", pos=(0.0, 0.42, 0.0), scl=(0.42, 0.04, 0.76), mesh=box, material=frame_mat))
        for lz in (-0.34, 0.34):
            bench.add(SceneNode(f"leg_{lz}", pos=(0.0, 0.20, lz), scl=(0.38, 0.40, 0.04), mesh=box, material=frame_mat))

    # ------------------------------------------------------------------
    # 2. Glossy Mahogany Two-Section Desk + Left Side Stool & Hoodie
    # ------------------------------------------------------------------
    def _build_desks_and_clothes(self) -> None:
        box = self.meshes["box"]
        sphere = self.meshes["sphere"]

        # High-gloss lacquered reddish-mahogany desk material (Photo 1 signature look!)
        desk_top_mat = Material(
            tex0=self.tex["desk_wood"],
            uv_scale=(1.6, 1.0),
            ambient=0.85,
            diffuse=0.92,
            specular=0.88,
            shininess=112.0,
        )
        desk_leg_mat = Material(
            tex0=self.tex["desk_wood"],
            uv_scale=(1.0, 1.2),
            specular=0.52,
            shininess=64.0,
        )

        # --- Composite 1: Main Wide Desk (x in [-0.62, +0.92], z in [-1.78, -0.92], top y=0.74) ---
        main_desk = self.root.add(SceneNode("main_desk", pos=(0.15, 0.0, -1.35)))
        main_desk.add(SceneNode("top", pos=(0.0, 0.724, 0.0), scl=(1.54, 0.032, 0.86), mesh=box, material=desk_top_mat))
        # Side slab legs & modesty back panel
        main_desk.add(SceneNode("leg_left", pos=(-0.74, 0.354, 0.0), scl=(0.035, 0.708, 0.80), mesh=box, material=desk_leg_mat))
        main_desk.add(SceneNode("leg_right", pos=(0.74, 0.354, 0.0), scl=(0.035, 0.708, 0.80), mesh=box, material=desk_leg_mat))
        main_desk.add(SceneNode("back_panel", pos=(0.0, 0.44, -0.39), scl=(1.46, 0.50, 0.022), mesh=box, material=desk_leg_mat))

        # --- Composite 2: Left Extension Desk/Cabinet (x in [-1.36, -0.626], z in [-1.78, -0.92], top y=0.74) ---
        left_desk = self.root.add(SceneNode("left_desk", pos=(-0.993, 0.0, -1.35)))
        left_desk.add(SceneNode("top", pos=(0.0, 0.724, 0.0), scl=(0.734, 0.032, 0.86), mesh=box, material=desk_top_mat))
        left_desk.add(SceneNode("leg_l", pos=(-0.34, 0.354, 0.0), scl=(0.032, 0.708, 0.80), mesh=box, material=desk_leg_mat))
        left_desk.add(SceneNode("leg_r", pos=(0.34, 0.354, 0.0), scl=(0.032, 0.708, 0.80), mesh=box, material=desk_leg_mat))
        left_desk.add(SceneNode("lower_shelf", pos=(0.0, 0.16, 0.0), scl=(0.66, 0.025, 0.76), mesh=box, material=desk_leg_mat))
        # Tool case / bag visible on lower shelf in Photo 1 bottom-left (black & yellow latch)
        case_mat = Material(color=(0.14, 0.15, 0.17, 1.0), specular=0.45, shininess=36.0)
        yel_mat = Material(color=(0.94, 0.78, 0.12, 1.0), specular=0.5, shininess=32.0)
        left_desk.add(SceneNode("tool_case", pos=(0.02, 0.235, 0.15), rot=(0.0, 14.0, 0.0), scl=(0.34, 0.12, 0.28), mesh=box, material=case_mat))
        left_desk.add(SceneNode("case_stripe", pos=(0.02, 0.298, 0.15), rot=(0.0, 14.0, 0.0), scl=(0.24, 0.012, 0.08), mesh=box, material=yel_mat))

        # Left stool with draped forest-green & heather-grey hoodie/sweater (left side of Photo 1)
        clothes = self.root.add(SceneNode("left_clothes_pile", pos=(-1.62, 0.0, -1.16)))
        clothes.add(SceneNode("stool_base", pos=(0.0, 0.24, 0.0), scl=(0.46, 0.48, 0.48), mesh=box, material=desk_leg_mat))
        green_fabric = Material(color=(0.11, 0.28, 0.20, 1.0), specular=0.06, shininess=8.0)
        grey_fabric = Material(color=(0.56, 0.58, 0.60, 1.0), specular=0.06, shininess=8.0)
        denim_fabric = Material(color=(0.22, 0.34, 0.52, 1.0), specular=0.08, shininess=10.0)
        clothes.add(SceneNode("hoodie_green", pos=(0.03, 0.56, -0.02), rot=(6.0, 18.0, -8.0), scl=(0.52, 0.26, 0.54), mesh=sphere, material=green_fabric))
        clothes.add(SceneNode("hoodie_grey", pos=(0.08, 0.65, 0.05), rot=(-5.0, -12.0, 6.0), scl=(0.44, 0.16, 0.42), mesh=sphere, material=grey_fabric))
        clothes.add(SceneNode("jeans_fold", pos=(0.16, 0.49, 0.22), rot=(15.0, 10.0, -14.0), scl=(0.24, 0.14, 0.26), mesh=sphere, material=denim_fabric))

    # ------------------------------------------------------------------
    # 3. Desk Electronics & Accessories (Monitors, Laptop, RGB Mic, Headphones, Power Strip, etc.)
    # ------------------------------------------------------------------
    def _build_desk_electronics(self) -> None:
        box = self.meshes["box"]
        quad = self.meshes["quad"]
        cyl = self.meshes["cyl"]
        sphere = self.meshes["sphere"]
        torus = self.meshes["torus"]
        headband = self.meshes["headband"]

        y_desk = 0.740
        dark_plastic = Material(color=(0.11, 0.12, 0.14, 1.0), specular=0.45, shininess=44.0)
        matte_black = Material(color=(0.08, 0.08, 0.10, 1.0), specular=0.25, shininess=22.0)

        # --- Composite 3: Left Monitor (Sunset Wallpaper, angled toward user) ---
        mon_l = self.root.add(SceneNode("monitor_left", pos=(-0.92, y_desk, -1.43), rot=(0.0, 26.0, 0.0)))
        mon_l.add(SceneNode("base", pos=(0.0, 0.008, 0.02), scl=(0.22, 0.016, 0.16), mesh=box, material=dark_plastic))
        mon_l.add(SceneNode("neck", pos=(0.0, 0.08, -0.02), rot=(-6.0, 0.0, 0.0), scl=(0.055, 0.15, 0.03), mesh=box, material=dark_plastic))
        panel_l = mon_l.add(SceneNode("panel_grp", pos=(0.0, 0.245, 0.0), rot=(-5.0, 0.0, 0.0)))
        panel_l.add(SceneNode("bezel", pos=(0.0, 0.0, 0.0), scl=(0.51, 0.31, 0.024), mesh=box, material=dark_plastic))
        panel_l.add(
            SceneNode(
                "screen",
                pos=(0.0, 0.0, 0.013),
                scl=(0.475, 0.272, 1.0),
                mesh=quad,
                material=Material(
                    tex0=self.tex["screen_sunset"],
                    ambient=0.25,
                    diffuse=0.25,
                    specular=0.35,
                    shininess=64.0,
                    emissive=(0.82, 0.76, 0.72),
                ),
            )
        )

        # --- Composite 4: Center Main Monitor ('18:11:22 / Good evening, John') ---
        mon_c = self.root.add(SceneNode("monitor_center", pos=(-0.08, y_desk, -1.56), rot=(0.0, 2.0, 0.0)))
        mon_c.add(SceneNode("base", pos=(0.0, 0.007, 0.02), scl=(0.25, 0.014, 0.19), mesh=box, material=dark_plastic))
        mon_c.add(SceneNode("neck", pos=(0.0, 0.11, -0.04), scl=(0.05, 0.21, 0.035), mesh=box, material=dark_plastic))
        panel_c = mon_c.add(SceneNode("panel_grp", pos=(0.0, 0.295, 0.01), rot=(-3.0, 0.0, 0.0)))
        panel_c.add(SceneNode("bezel", pos=(0.0, 0.0, 0.0), scl=(0.63, 0.37, 0.022), mesh=box, material= matte_black))
        panel_c.add(
            SceneNode(
                "screen",
                pos=(0.0, 0.004, 0.012),
                scl=(0.608, 0.344, 1.0),
                mesh=quad,
                material=Material(
                    tex0=self.tex["screen_center"],
                    ambient=0.2,
                    diffuse=0.2,
                    specular=0.30,
                    shininess=64.0,
                    emissive=(0.88, 0.88, 0.92),
                ),
            )
        )

        # --- Composite 5: White Power Strip / Surge Protector under Center Monitor ---
        pstrip = self.root.add(SceneNode("power_strip", pos=(-0.21, y_desk, -1.46), rot=(0.0, 11.0, 0.0)))
        cream_mat = Material(color=(0.88, 0.87, 0.81, 1.0), specular=0.35, shininess=28.0)
        pstrip.add(SceneNode("body", pos=(0.0, 0.018, 0.0), scl=(0.30, 0.036, 0.062), mesh=box, material=cream_mat))
        pstrip.add(
            SceneNode(
                "switch_led",
                pos=(0.118, 0.038, 0.0),
                scl=(0.022, 0.008, 0.016),
                mesh=box,
                material=Material(color=(0.95, 0.22, 0.15, 1.0), emissive=(0.8, 0.15, 0.1)),
            )
        )
        for si, sx in enumerate((-0.105, -0.055, -0.005, 0.045)):
            pstrip.add(SceneNode(f"sock_{si}", pos=(sx, 0.037, 0.0), scl=(0.032, 0.004, 0.032), mesh=cyl, material=matte_black))
        for px in (-0.105, -0.055):
            pstrip.add(SceneNode(f"plug_{px}", pos=(px, 0.052, 0.0), scl=(0.028, 0.030, 0.032), mesh=box, material=dark_plastic))

        # --- Composite 6: Gaming Laptop (Lenovo LOQ/Legion RTX on right side of desk) ---
        laptop = self.root.add(SceneNode("gaming_laptop", pos=(0.54, y_desk, -1.39), rot=(0.0, -15.0, 0.0)))
        alu_grey = Material(color=(0.45, 0.47, 0.50, 1.0), specular=0.58, shininess=56.0)
        laptop.add(SceneNode("chassis_bottom", pos=(0.0, 0.009, 0.0), scl=(0.36, 0.018, 0.26), mesh=box, material=alu_grey))
        laptop.add(
            SceneNode(
                "deck_top",
                pos=(0.0, 0.0185, 0.0),
                rot=(-90.0, 0.0, 0.0),
                scl=(0.356, 0.256, 1.0),
                mesh=quad,
                material=Material(tex0=self.tex["laptop_deck"], specular=0.45, shininess=42.0),
            )
        )
        # Hinged lid tilted back 108 deg from horizontal (-18 deg from vertical)
        lid = laptop.add(SceneNode("lid_hinge", pos=(0.0, 0.018, -0.122), rot=(-18.0, 0.0, 0.0)))
        lid.add(SceneNode("lid_back", pos=(0.0, 0.118, 0.0), scl=(0.36, 0.236, 0.009), mesh=box, material=dark_plastic))
        lid.add(
            SceneNode(
                "lid_screen",
                pos=(0.0, 0.122, 0.0055),
                scl=(0.342, 0.204, 1.0),
                mesh=quad,
                material=Material(
                    tex0=self.tex["screen_sunset"],
                    ambient=0.25,
                    diffuse=0.25,
                    specular=0.35,
                    shininess=64.0,
                    emissive=(0.82, 0.76, 0.72),
                ),
            )
        )

        # --- Composite 7: Full-Size Keyboard ---
        kb = self.root.add(SceneNode("keyboard", pos=(-0.15, y_desk, -1.26), rot=(3.0, 4.0, 0.0)))
        kb.add(SceneNode("frame", pos=(0.0, 0.009, 0.0), scl=(0.44, 0.018, 0.145), mesh=box, material=dark_plastic))
        kb.add(
            SceneNode(
                "keys_face",
                pos=(0.0, 0.0185, 0.0),
                rot=(-90.0, 0.0, 0.0),
                scl=(0.432, 0.138, 1.0),
                mesh=quad,
                material=Material(tex0=self.tex["keyboard_tex"], specular=0.35, shininess=32.0),
            )
        )

        # --- Composite 8: Animated RGB Studio Condenser Microphone on Tripod ---
        mic = self.root.add(SceneNode("rgb_microphone", pos=(0.11, y_desk, -1.09), rot=(0.0, -12.0, 0.0)))
        # 3 splayed tripod legs touching y_desk cleanly
        for leg_i in range(3):
            ang = leg_i * 120.0 + 30.0
            rad = math.radians(ang)
            lx = math.sin(rad) * 0.052
            lz = math.cos(rad) * 0.052
            leg_pivot = mic.add(SceneNode(f"leg_{leg_i}", pos=(lx, 0.036, lz), rot=(0.0, ang, 0.0)))
            leg_pivot.add(
                SceneNode("strut", pos=(0.0, 0.0, 0.0), rot=(-52.0, 0.0, 0.0), scl=(0.010, 0.115, 0.010), mesh=cyl, material=dark_plastic)
            )
        mic.add(SceneNode("hub", pos=(0.0, 0.068, 0.0), scl=(0.036, 0.022, 0.036), mesh=cyl, material=dark_plastic))
        mic.add(SceneNode("base_cap", pos=(0.0, 0.095, 0.0), scl=(0.050, 0.028, 0.050), mesh=cyl, material=matte_black))
        # Animated RGB glowing inner core
        self.mic_glow_mat = Material(
            color=(0.30, 0.96, 0.82, 1.0),
            ambient=0.4,
            diffuse=0.5,
            specular=0.4,
            emissive=(0.55, 0.95, 0.80),
        )
        mic.add(SceneNode("rgb_core", pos=(0.0, 0.148, 0.0), scl=(0.044, 0.082, 0.044), mesh=cyl, material=self.mic_glow_mat))
        # Semi-transparent acoustic grille sleeve around RGB core
        mic.add(
            SceneNode(
                "grille_glass",
                pos=(0.0, 0.148, 0.0),
                scl=(0.050, 0.084, 0.050),
                mesh=cyl,
                material=Material(
                    color=(0.14, 0.16, 0.20, 0.34),
                    specular=0.75,
                    shininess=72.0,
                    transparent=True,
                    casts_shadow=False,
                ),
            )
        )
        mic.add(SceneNode("top_cap", pos=(0.0, 0.195, 0.0), scl=(0.050, 0.016, 0.050), mesh=cyl, material=matte_black))

        # --- Composite 9: Mousepad & Wireless Mouse ---
        mpad = self.root.add(SceneNode("mouse_setup", pos=(0.35, y_desk, -1.11), rot=(0.0, -8.0, 0.0)))
        pad_mat = Material(color=(0.19, 0.20, 0.16, 1.0), specular=0.10, shininess=10.0)
        mpad.add(SceneNode("pad", pos=(0.0, 0.0025, 0.0), scl=(0.23, 0.005, 0.20), mesh=box, material=pad_mat))
        mouse = mpad.add(SceneNode("mouse", pos=(-0.02, 0.005, 0.01), rot=(0.0, 14.0, 0.0)))
        mouse.add(SceneNode("shell", pos=(0.0, 0.016, 0.0), scl=(0.064, 0.036, 0.112), mesh=sphere, material=dark_plastic))
        mouse.add(SceneNode("wheel", pos=(0.0, 0.033, -0.026), rot=(0.0, 0.0, 90.0), scl=(0.016, 0.006, 0.016), mesh=cyl, material=alu_grey))

        # --- Composite 10: Wireless Over-Ear Headphones (lying flat on desk) ---
        hp = self.root.add(SceneNode("headphones", pos=(-0.38, y_desk, -1.06), rot=(0.0, -18.0, 0.0)))
        cushion_mat = Material(color=(0.13, 0.13, 0.15, 1.0), specular=0.22, shininess=18.0)
        # Left & right earcups lying flat on desk
        for side_s, x_off in (("l", -0.078), ("r", 0.078)):
            cup = hp.add(SceneNode(f"cup_{side_s}", pos=(x_off, 0.024, 0.02)))
            cup.add(SceneNode("pad", pos=(0.0, -0.008, 0.0), scl=(0.088, 0.055, 0.098), mesh=torus, material=cushion_mat))
            cup.add(SceneNode("shell", pos=(0.0, 0.008, 0.0), scl=(0.082, 0.024, 0.092), mesh=cyl, material=dark_plastic))
        # Curved headband arc lying flat across (-Z)
        hp.add(
            SceneNode(
                "band",
                pos=(0.0, 0.018, 0.01),
                rot=(0.0, 180.0, 0.0),
                scl=(0.21, 0.18, 0.23),
                mesh=headband,
                material=dark_plastic,
            )
        )

        # --- Composite 11: Tablet in Black Tri-Fold Folio Cover (front-left desk) ---
        tab = self.root.add(SceneNode("tablet_folio", pos=(-1.02, y_desk, -1.07), rot=(0.0, 7.0, 0.0)))
        folio_mat = Material(color=(0.10, 0.10, 0.12, 1.0), specular=0.28, shininess=24.0)
        tab.add(SceneNode("base_slab", pos=(0.0, 0.006, 0.0), scl=(0.24, 0.012, 0.34), mesh=box, material=folio_mat))
        for fx in (-0.075, 0.0, 0.075):
            tab.add(SceneNode(f"panel_{fx}", pos=(fx, 0.013, 0.0), scl=(0.071, 0.003, 0.336), mesh=box, material=dark_plastic))

    # ------------------------------------------------------------------
    # 3b. External glTF 3D Models on Desk (Hot Teacup + Saucer + Cat Figurine)
    # ------------------------------------------------------------------
    def _build_external_desk_items(self) -> None:
        cyl = self.meshes["cyl"]
        box = self.meshes["box"]
        cx, cy, cz = self.TEA_CUP_POS

        tea_grp = self.root.add(SceneNode("gltf_desk_teacup", pos=(cx, cy, cz), rot=(0.0, -38.0, 0.0)))
        if "tea_set_01" in self.external_models:
            tset = self.external_models["tea_set_01"]
            if "tea_set_01_saucer_circular_03" in tset:
                p_saucer = tset["tea_set_01_saucer_circular_03"]
                tea_grp.add(
                    SceneNode(
                        "saucer",
                        pos=(0.0, 0.001, 0.0),
                        scl=(1.15, 1.15, 1.15),
                        mesh=p_saucer.mesh,
                        material=Material(tex0=p_saucer.tex_id, specular=0.85, shininess=96.0),
                    )
                )
            if "tea_set_01_cup_small_01" in tset:
                p_cup = tset["tea_set_01_cup_small_01"]
                tea_grp.add(
                    SceneNode(
                        "cup",
                        pos=(0.0, 0.004, 0.0),
                        scl=(1.22, 1.22, 1.22),
                        mesh=p_cup.mesh,
                        material=Material(tex0=p_cup.tex_id, specular=0.85, shininess=96.0),
                    )
                )

        # Hot amber-mahogany tea liquid surface inside the porcelain teacup (GL_BLEND)
        tea_grp.add(
            SceneNode(
                "hot_tea_liquid",
                pos=(0.0, 0.075, 0.0),
                scl=(0.094, 0.004, 0.094),
                mesh=cyl,
                material=Material(
                    color=(0.48, 0.16, 0.03, 0.86),
                    specular=0.95,
                    shininess=120.0,
                    emissive=(0.16, 0.05, 0.01),
                    transparent=True,
                    casts_shadow=False,
                ),
            )
        )
        # Tea-bag string & yellow paper tag draped over the cup rim
        tea_grp.add(
            SceneNode(
                "teabag_string",
                pos=(0.048, 0.078, 0.022),
                rot=(0.0, 0.0, -35.0),
                scl=(0.003, 0.032, 0.003),
                mesh=cyl,
                material=Material(color=(0.94, 0.94, 0.92, 1.0)),
            )
        )
        tea_grp.add(
            SceneNode(
                "teabag_tag",
                pos=(0.060, 0.056, 0.025),
                rot=(0.0, 22.0, -12.0),
                scl=(0.003, 0.024, 0.020),
                mesh=box,
                material=Material(color=(0.95, 0.78, 0.12, 1.0), specular=0.25),
            )
        )

        # Downloaded 3D Model #4: concrete_cat_statue sitting on left desk extension next to monitor
        if "concrete_cat_statue" in self.external_models:
            cat_part = next(iter(self.external_models["concrete_cat_statue"].values()))
            self.root.add(
                SceneNode(
                    "gltf_desk_cat_statue",
                    pos=(-1.24, cy, -1.32),
                    rot=(0.0, 38.0, 0.0),
                    scl=(0.60, 0.60, 0.60),
                    mesh=cat_part.mesh,
                    material=Material(tex0=cat_part.tex_id, specular=0.28, shininess=28.0),
                )
            )

    # ------------------------------------------------------------------
    # 4. Gaming / Office Swivel Chair (with realistic worn top edge!)
    # ------------------------------------------------------------------
    def _build_chair(self) -> None:
        box = self.meshes["box"]
        cyl = self.meshes["cyl"]
        sphere = self.meshes["sphere"]

        chair = self.root.add(SceneNode("gaming_chair", pos=(0.14, 0.0, -0.56), rot=(0.0, 162.0, 0.0)))
        self.chair_node = chair

        base_black = Material(color=(0.09, 0.09, 0.11, 1.0), specular=0.45, shininess=38.0)
        leather_worn = Material(
            tex0=self.tex["chair_leather"],
            specular=0.48,
            shininess=36.0,
        )
        seat_leather = Material(color=(0.11, 0.11, 0.13, 1.0), specular=0.35, shininess=28.0)

        # 5-star caster base + wheels touching y=0.0
        chair.add(SceneNode("gas_lift", pos=(0.0, 0.23, 0.0), scl=(0.055, 0.36, 0.055), mesh=cyl, material=base_black))
        for i in range(5):
            ang = i * 72.0
            arm = chair.add(SceneNode(f"star_arm_{i}", pos=(0.0, 0.065, 0.0), rot=(0.0, ang, 0.0)))
            arm.add(SceneNode("bar", pos=(0.0, 0.0, 0.15), rot=(8.0, 0.0, 0.0), scl=(0.042, 0.032, 0.30), mesh=box, material=base_black))
            arm.add(SceneNode("wheel", pos=(0.0, -0.040, 0.28), rot=(0.0, 0.0, 90.0), scl=(0.050, 0.036, 0.050), mesh=cyl, material=base_black))

        # Seat cushion & side bolsters
        chair.add(SceneNode("seat", pos=(0.0, 0.44, 0.02), scl=(0.50, 0.085, 0.48), mesh=box, material=seat_leather))
        for sx in (-0.24, 0.24):
            chair.add(SceneNode(f"bolster_{sx}", pos=(sx, 0.47, 0.02), rot=(0.0, 0.0, -14.0 if sx < 0 else 14.0), scl=(0.07, 0.08, 0.46), mesh=box, material=seat_leather))
            # Armrests
            chair.add(SceneNode(f"arm_post_{sx}", pos=(sx * 1.08, 0.54, 0.02), scl=(0.035, 0.20, 0.05), mesh=box, material=base_black))
            chair.add(SceneNode(f"arm_pad_{sx}", pos=(sx * 1.08, 0.64, 0.04), scl=(0.075, 0.032, 0.25), mesh=box, material=seat_leather))

        # Bucket backrest (facing +Z in local chair space; since chair is rotated 162 deg, its back faces viewer!)
        back = chair.add(SceneNode("backrest", pos=(0.0, 0.46, -0.20), rot=(-10.0, 0.0, 0.0)))
        back.add(SceneNode("core", pos=(0.0, 0.34, 0.0), scl=(0.44, 0.68, 0.075), mesh=box, material=leather_worn))
        back.add(SceneNode("head_crest", pos=(0.0, 0.68, 0.0), scl=(0.36, 0.16, 0.082), mesh=sphere, material=leather_worn))
        for wx in (-0.21, 0.21):
            back.add(
                SceneNode(
                    f"wing_{wx}",
                    pos=(wx, 0.32, 0.03),
                    rot=(0.0, -18.0 if wx < 0 else 18.0, 0.0),
                    scl=(0.10, 0.56, 0.065),
                    mesh=box,
                    material=leather_worn,
                )
            )
        # Rear harness straps visible on the back of the chair in Photo 1
        strap_mat = Material(color=(0.18, 0.20, 0.22, 1.0), specular=0.15, shininess=12.0)
        for sx in (-0.09, 0.09):
            back.add(SceneNode(f"strap_{sx}", pos=(sx, 0.28, -0.042), scl=(0.038, 0.48, 0.012), mesh=box, material=strap_mat))

    # ------------------------------------------------------------------
    # 5. Wall Shelf Above Center Monitor + Wicker Basket, Books, Organizer
    # ------------------------------------------------------------------
    def _build_wall_shelf(self) -> None:
        box = self.meshes["box"]
        rpanel = self.meshes["rounded_panel"]
        frustum_cup = self.meshes["frustum_cup"]
        frustum_bottle = self.meshes["frustum_bottle"]
        cyl = self.meshes["cyl"]
        torus = self.meshes["torus"]

        shelf_mat = Material(tex0=self.tex["shelf_wood"], specular=0.42, shininess=44.0)
        # Mounted flush on back wall z = -1.80
        shelf = self.root.add(SceneNode("wall_shelf", pos=(-0.08, 1.32, -1.66)))
        # Bottom & Top horizontal boards (width 0.94, depth 0.28 -> z in [-1.80, -1.52])
        shelf.add(SceneNode("bottom_board", pos=(0.0, 0.012, 0.0), scl=(0.94, 0.024, 0.28), mesh=box, material=shelf_mat))
        shelf.add(SceneNode("top_board", pos=(0.0, 0.412, 0.0), scl=(0.94, 0.024, 0.28), mesh=box, material=shelf_mat))
        shelf.add(SceneNode("back_board", pos=(0.0, 0.212, -0.13), scl=(0.92, 0.40, 0.016), mesh=box, material=shelf_mat))
        # Rounded wooden side walls
        shelf.add(SceneNode("side_left", pos=(-0.46, 0.212, 0.0), scl=(0.024, 0.424, 0.28), mesh=rpanel, material=shelf_mat))
        shelf.add(SceneNode("side_right", pos=(0.46, 0.212, 0.0), scl=(0.024, 0.424, 0.28), mesh=rpanel, material=shelf_mat))

        # Black cable going vertically up the wall above shelf right side (Photo 1 detail!)
        cable_mat = Material(color=(0.10, 0.10, 0.12, 1.0), specular=0.3, shininess=20.0)
        self.root.add(SceneNode("wall_cable_up", pos=(0.24, 2.22, -1.792), rot=(0.0, 0.0, 2.5), scl=(0.012, 1.02, 0.012), mesh=cyl, material=cable_mat))

        # --- Inside Shelf Items (resting at y_local = 0.024) ---
        # White openwork wicker bowl with cables
        bowl = shelf.add(SceneNode("wicker_bowl", pos=(-0.09, 0.024, 0.02)))
        wicker_mat = Material(tex0=self.tex["wicker_white"], uv_scale=(3.0, 1.5), specular=0.25, shininess=20.0)
        bowl.add(SceneNode("base_foot", pos=(0.0, 0.015, 0.0), scl=(0.13, 0.03, 0.13), mesh=cyl, material=wicker_mat))
        bowl.add(SceneNode("flared_body", pos=(0.0, 0.085, 0.0), scl=(0.25, 0.12, 0.25), mesh=frustum_cup, material=wicker_mat))
        bowl.add(SceneNode("rim_torus", pos=(0.0, 0.145, 0.0), scl=(0.28, 0.08, 0.28), mesh=torus, material=wicker_mat))
        bowl.add(SceneNode("cable_coil", pos=(0.0, 0.14, 0.0), rot=(12.0, 25.0, 8.0), scl=(0.18, 0.12, 0.18), mesh=torus, material=cable_mat))
        bowl.add(SceneNode("blue_item", pos=(0.04, 0.145, 0.02), scl=(0.06, 0.04, 0.06), mesh=self.meshes["sphere"], material=Material(color=(0.14, 0.35, 0.85, 1.0))))

        # Horizontal stack of books + beige pouch + white tissues on right
        books_mat = Material(tex0=self.tex["book_spines"], specular=0.20, shininess=18.0)
        shelf.add(SceneNode("book_stack", pos=(0.21, 0.074, 0.01), rot=(0.0, -3.0, 0.0), scl=(0.24, 0.10, 0.18), mesh=box, material=books_mat))
        pouch_mat = Material(color=(0.76, 0.72, 0.62, 1.0), specular=0.08, shininess=8.0)
        shelf.add(SceneNode("beige_pouch", pos=(0.19, 0.154, 0.0), scl=(0.18, 0.06, 0.12), mesh=box, material=pouch_mat))
        white_tissue = Material(color=(0.95, 0.95, 0.96, 1.0), specular=0.05, shininess=6.0)
        shelf.add(SceneNode("tissues", pos=(0.38, 0.094, 0.03), rot=(0.0, 12.0, 8.0), scl=(0.08, 0.14, 0.14), mesh=box, material=white_tissue))
        green_bag = Material(color=(0.25, 0.68, 0.36, 1.0), specular=0.35, shininess=24.0)
        shelf.add(SceneNode("green_pack", pos=(-0.36, 0.084, 0.03), rot=(0.0, 10.0, -6.0), scl=(0.11, 0.12, 0.12), mesh=box, material=green_bag))

        # --- Top of Shelf Items (resting at y_local = 0.424) ---
        # Striped bamboo stationery organizer + scissors + pens
        org = shelf.add(SceneNode("bamboo_organizer", pos=(-0.12, 0.424, 0.0)))
        bamboo_mat = Material(tex0=self.tex["bamboo_stripes"], specular=0.38, shininess=32.0)
        org.add(SceneNode("lower_tier", pos=(0.0, 0.04, 0.01), scl=(0.26, 0.08, 0.14), mesh=box, material=bamboo_mat))
        org.add(SceneNode("upper_cups", pos=(0.0, 0.11, -0.01), scl=(0.25, 0.10, 0.11), mesh=box, material=bamboo_mat))
        # Pens & pencils sticking up
        pen_cols = [
            (-0.08, (0.12, 0.12, 0.15, 1.0), 8.0),
            (-0.02, (0.15, 0.35, 0.88, 1.0), -5.0),
            (0.03, (0.18, 0.42, 0.92, 1.0), 6.0),
            (0.06, (0.85, 0.72, 0.22, 1.0), -7.0),
            (0.09, (0.82, 0.84, 0.86, 1.0), 4.0),
        ]
        for px, pcol, tilt in pen_cols:
            org.add(SceneNode(f"pen_{px}", pos=(px, 0.19, -0.01), rot=(tilt, 0.0, -tilt), scl=(0.009, 0.12, 0.009), mesh=cyl, material=Material(color=pcol)))
        # Scissors handles on left of organizer
        org.add(SceneNode("scissor_ring1", pos=(-0.09, 0.19, 0.01), rot=(90.0, 0.0, 15.0), scl=(0.042, 0.042, 0.042), mesh=torus, material=cable_mat))
        org.add(SceneNode("scissor_ring2", pos=(-0.055, 0.185, 0.01), rot=(90.0, 0.0, -15.0), scl=(0.042, 0.042, 0.042), mesh=torus, material=cable_mat))

        # White conical bottle on right of organizer
        white_gloss = Material(color=(0.94, 0.94, 0.92, 1.0), specular=0.65, shininess=64.0)
        shelf.add(SceneNode("white_bottle", pos=(0.11, 0.534, 0.0), scl=(0.075, 0.22, 0.075), mesh=frustum_bottle, material=white_gloss))
        # Semi-transparent plastic tub on left of organizer
        shelf.add(
            SceneNode(
                "plastic_tub",
                pos=(-0.34, 0.504, 0.01),
                scl=(0.15, 0.16, 0.15),
                mesh=frustum_cup,
                material=Material(
                    color=(0.92, 0.94, 0.95, 0.62),
                    specular=0.65,
                    shininess=56.0,
                    transparent=True,
                    casts_shadow=False,
                ),
            )
        )

    # ------------------------------------------------------------------
    # 6. Corner 3-Tier Wooden Rack + Power Station + Router + Clock 18:11 + White Samsung Monitor
    # ------------------------------------------------------------------
    def _build_corner_rack(self) -> None:
        box = self.meshes["box"]
        quad = self.meshes["quad"]
        rpanel = self.meshes["rounded_panel"]
        cyl = self.meshes["cyl"]
        cone = self.meshes["cone"]

        rack_mat = Material(tex0=self.tex["shelf_wood"], specular=0.40, shininess=42.0)
        rack = self.root.add(SceneNode("corner_rack", pos=(1.32, 0.0, -1.36), rot=(0.0, -28.0, 0.0)))

        # Left & right tall curved side walls (height 1.22m, width 0.54m, depth 0.44m)
        rack.add(SceneNode("side_l", pos=(-0.26, 0.61, 0.0), scl=(0.026, 1.22, 0.44), mesh=rpanel, material=rack_mat))
        rack.add(SceneNode("side_r", pos=(0.26, 0.61, 0.0), scl=(0.026, 1.22, 0.44), mesh=rpanel, material=rack_mat))
        rack.add(SceneNode("back_p", pos=(0.0, 0.60, -0.205), scl=(0.50, 1.18, 0.02), mesh=box, material=rack_mat))

        # Three decorative stickers on outer left side of corner rack (Photos 1 & 2!)
        for sz, sc, scol in ((-0.08, (0.07, 0.09, 1.0), (0.78, 0.86, 0.92, 1.0)), (0.03, (0.085, 0.105, 1.0), (0.72, 0.82, 0.76, 1.0)), (0.13, (0.055, 0.065, 1.0), (0.90, 0.88, 0.92, 1.0))):
            rack.add(
                SceneNode(
                    f"sticker_{sz}",
                    pos=(-0.275, 0.98, sz),
                    rot=(0.0, -90.0, 0.0),
                    scl=sc,
                    mesh=quad,
                    material=Material(color=scol, specular=0.35, shininess=28.0),
                )
            )

        # Horizontal shelves: bottom y=0.22, mid1 y=0.72, mid2 y=0.96, top y=1.18
        for sy in (0.22, 0.72, 0.96, 1.18):
            rack.add(SceneNode(f"shelf_{sy}", pos=(0.0, sy, -0.01), scl=(0.50, 0.024, 0.40), mesh=box, material=rack_mat))

        # --- Portable Power Station on Bottom Shelf (y=0.232) ---
        ps = rack.add(SceneNode("power_station", pos=(0.02, 0.232, 0.02), rot=(0.0, 12.0, 0.0)))
        ps_body_mat = Material(color=(0.30, 0.34, 0.37, 1.0), specular=0.38, shininess=32.0)
        ps_lime_mat = Material(color=(0.62, 0.86, 0.14, 1.0), specular=0.48, shininess=40.0)
        ps.add(SceneNode("body", pos=(0.0, 0.115, 0.0), scl=(0.24, 0.23, 0.30), mesh=box, material=ps_body_mat))
        ps.add(SceneNode("lime_top", pos=(0.0, 0.242, 0.0), scl=(0.246, 0.032, 0.306), mesh=box, material=ps_lime_mat))
        ps.add(SceneNode("top_recess", pos=(0.0, 0.260, 0.0), scl=(0.15, 0.008, 0.20), mesh=box, material=ps_body_mat))
        ps.add(
            SceneNode(
                "front_panel",
                pos=(0.0, 0.115, 0.152),
                scl=(0.22, 0.21, 1.0),
                mesh=quad,
                material=Material(tex0=self.tex["power_front"], emissive=(0.18, 0.24, 0.20)),
            )
        )

        # Closed dark laptop on middle shelf (y=0.732) + white coiled cable on upper-mid shelf (y=0.972)
        dark_dev = Material(color=(0.14, 0.15, 0.18, 1.0), specular=0.45, shininess=40.0)
        rack.add(SceneNode("stored_laptop", pos=(0.0, 0.748, 0.02), scl=(0.34, 0.028, 0.25), mesh=box, material=dark_dev))
        rack.add(SceneNode("white_hub", pos=(-0.05, 0.985, 0.03), scl=(0.12, 0.024, 0.08), mesh=box, material=Material(color=(0.90, 0.92, 0.95, 1.0))))

        # --- Top of Rack (y=1.192): Wi-Fi Router + Wooden Clock '18:11 19°' + Kombucha Can + Star ---
        router = rack.add(SceneNode("wifi_router", pos=(-0.10, 1.192, 0.04), rot=(0.0, 14.0, 0.0)))
        router_mat = Material(color=(0.09, 0.10, 0.12, 1.0), specular=0.50, shininess=44.0)
        router.add(SceneNode("body", pos=(0.0, 0.016, 0.0), scl=(0.20, 0.032, 0.14), mesh=box, material=router_mat))
        self.router_led_mat = Material(color=(0.2, 0.95, 0.55, 1.0), emissive=(0.3, 0.95, 0.55))
        router.add(SceneNode("leds", pos=(0.0, 0.033, 0.05), scl=(0.08, 0.004, 0.008), mesh=box, material=self.router_led_mat))
        for ax, az, tilt_z in ((-0.085, -0.055, 6.0), (-0.03, -0.065, 2.0), (0.03, -0.065, -2.0), (0.085, -0.055, -6.0)):
            router.add(SceneNode(f"ant_{ax}", pos=(ax, 0.115, az), rot=(-6.0, 0.0, tilt_z), scl=(0.010, 0.19, 0.010), mesh=cyl, material=router_mat))

        # Wooden Digital Clock '18:11 19°'
        clock = rack.add(SceneNode("wooden_clock", pos=(0.14, 1.192, 0.07), rot=(0.0, -8.0, 0.0)))
        clock.add(
            SceneNode(
                "block",
                pos=(0.0, 0.034, 0.0),
                scl=(0.155, 0.068, 0.068),
                mesh=box,
                material=Material(tex0=self.tex["clock_wood"], specular=0.25, shininess=22.0),
            )
        )
        clock.add(
            SceneNode(
                "led_face",
                pos=(0.0, 0.034, 0.035),
                scl=(0.153, 0.066, 1.0),
                mesh=quad,
                material=Material(
                    tex0=self.tex["clock_face"],
                    ambient=0.35,
                    diffuse=0.35,
                    emissive=(0.95, 0.72, 0.38),
                ),
            )
        )

        # Tall white SOLID KOMBUCHA beverage can + golden star behind clock
        rack.add(
            SceneNode(
                "kombucha_can",
                pos=(0.09, 1.272, -0.04),
                rot=(0.0, -75.0, 0.0),
                scl=(0.058, 0.16, 0.058),
                mesh=cyl,
                material=Material(tex0=self.tex["kombucha_can"], specular=0.65, shininess=64.0),
            )
        )
        gold_mat = Material(color=(0.86, 0.72, 0.34, 1.0), specular=0.55, shininess=48.0)
        star = rack.add(SceneNode("gold_star", pos=(0.18, 1.275, -0.02), rot=(0.0, -15.0, 0.0)))
        for si in range(5):
            star.add(SceneNode(f"ray_{si}", pos=(0.0, 0.0, 0.0), rot=(0.0, 0.0, si * 72.0), scl=(0.028, 0.09, 0.014), mesh=cone, material=gold_mat))

        # --- White-Bezel Square Samsung Monitor mounted above Corner Rack ---
        sam = rack.add(SceneNode("samsung_monitor", pos=(-0.04, 1.49, -0.06), rot=(8.0, 6.0, 0.0)))
        white_bezel = Material(color=(0.87, 0.88, 0.84, 1.0), specular=0.40, shininess=36.0)
        off_screen = Material(color=(0.06, 0.07, 0.09, 1.0), specular=0.75, shininess=88.0)
        sam.add(SceneNode("bezel", pos=(0.0, 0.0, 0.0), scl=(0.46, 0.39, 0.036), mesh=box, material=white_bezel))
        sam.add(SceneNode("panel_dark", pos=(0.0, 0.008, 0.019), scl=(0.37, 0.295, 1.0), mesh=quad, material=off_screen))
        sam.add(SceneNode("stand_arm", pos=(0.0, -0.22, -0.04), scl=(0.06, 0.16, 0.04), mesh=box, material=dark_dev))

    # ------------------------------------------------------------------
    # 7. Window, Curtains, Animated Blinds, Radiator & Couch Corner
    # ------------------------------------------------------------------
    def _build_window_curtains_radiator(self) -> None:
        box = self.meshes["box"]
        cyl = self.meshes["cyl"]
        quad = self.meshes["quad"]
        curtain_pleat = self.meshes["curtain_pleat"]
        curtain_lace = self.meshes["curtain_lace"]

        pvc_white = Material(color=(0.94, 0.95, 0.97, 1.0), specular=0.55, shininess=56.0)

        # Window Sill & PVC Double-Sash Frame (opening z in [-0.88, +0.52], y in [0.78, 2.22], x ~ 2.18)
        win = self.root.add(SceneNode("window_assembly"))
        win.add(SceneNode("sill", pos=(2.12, 0.775, -0.18), scl=(0.30, 0.032, 1.50), mesh=box, material=pvc_white))
        # Outer perimeter PVC frame
        win.add(SceneNode("frame_top", pos=(2.20, 2.19, -0.18), scl=(0.08, 0.06, 1.40), mesh=box, material=pvc_white))
        win.add(SceneNode("frame_bot", pos=(2.20, 0.81, -0.18), scl=(0.08, 0.06, 1.40), mesh=box, material=pvc_white))
        win.add(SceneNode("frame_n", pos=(2.20, 1.50, -0.85), scl=(0.08, 1.38, 0.06), mesh=box, material=pvc_white))
        win.add(SceneNode("frame_s", pos=(2.20, 1.50, 0.49), scl=(0.08, 1.38, 0.06), mesh=box, material=pvc_white))
        # Center vertical mullion at z = -0.18
        win.add(SceneNode("mullion", pos=(2.20, 1.50, -0.18), scl=(0.085, 1.38, 0.065), mesh=box, material=pvc_white))

        # Multi-Textured Semi-Transparent Frosted Glass Panes (Left & Right Sashes)
        glass_mat = Material(
            color=(0.78, 0.89, 0.98, 0.22),
            tex0=self.tex["glass_tint"],
            tex1=self.tex["frost_pattern"],
            multi_tex_mode=2,
            specular=0.90,
            shininess=110.0,
            transparent=True,
            casts_shadow=False,
        )
        # Left fixed sash pane: z in [-0.82, -0.21] (width 0.61, center -0.515), y in [0.84, 2.16]
        win.add(SceneNode("glass_left", pos=(2.20, 1.50, -0.515), rot=(0.0, -90.0, 0.0), scl=(0.61, 1.32, 1.0), mesh=quad, material=glass_mat))

        # Right Hinged Sash (cracked open inward into the room for winter wind! Toggle with 'O')
        # Hinge along right vertical stile at (x=2.20, y=1.50, z=+0.46)
        sash_r = win.add(SceneNode("right_sash_pivot", pos=(2.20, 1.50, 0.46), rot=(0.0, 17.0, 0.0)))
        self.right_sash_pivot = sash_r
        # Sash inner PVC frame bars (spanning local z in [-0.61, 0.0], y in [-0.66, +0.66])
        sash_r.add(SceneNode("sash_stile_hinge", pos=(0.0, 0.0, -0.02), scl=(0.055, 1.32, 0.045), mesh=box, material=pvc_white))
        sash_r.add(SceneNode("sash_stile_lock", pos=(0.0, 0.0, -0.59), scl=(0.055, 1.32, 0.048), mesh=box, material=pvc_white))
        sash_r.add(SceneNode("sash_rail_top", pos=(0.0, 0.64, -0.305), scl=(0.055, 0.045, 0.61), mesh=box, material=pvc_white))
        sash_r.add(SceneNode("sash_rail_bot", pos=(0.0, -0.64, -0.305), scl=(0.055, 0.045, 0.61), mesh=box, material=pvc_white))
        # Handle turned horizontally (90 deg = open position!) on the lock stile
        sash_r.add(SceneNode("handle_base", pos=(-0.035, -0.05, -0.59), scl=(0.022, 0.068, 0.028), mesh=box, material=pvc_white))
        sash_r.add(SceneNode("handle_lever", pos=(-0.050, -0.05, -0.54), scl=(0.020, 0.020, 0.11), mesh=box, material=pvc_white))
        # Glass pane mounted inside the swinging right sash
        sash_r.add(SceneNode("glass_right", pos=(0.0, 0.0, -0.305), rot=(0.0, -90.0, 0.0), scl=(0.54, 1.24, 1.0), mesh=quad, material=glass_mat))

        # Horizontal White Venetian Blinds on Left Sash (Animated with 'B'!)
        win.add(SceneNode("blinds_header", pos=(2.15, 2.14, -0.515), scl=(0.035, 0.035, 0.60), mesh=box, material=pvc_white))
        blinds_mat = Material(
            tex0=self.tex["blinds_white"],
            uv_scale=(1.0, 1.2),
            specular=0.25,
            shininess=24.0,
            casts_shadow=True,
        )
        self.blinds_node = win.add(
            SceneNode(
                "venetian_blinds",
                pos=(2.155, 1.74, -0.515),
                rot=(0.0, -90.0, 0.0),
                scl=(0.59, 0.78, 1.0),
                mesh=quad,
                material=blinds_mat,
            )
        )

        # Ceiling Curtain Rail + Left/Right Blue Damask Curtains + Floral Lace Curtain (Photo 2!)
        rail_mat = Material(color=(0.88, 0.85, 0.76, 1.0), specular=0.5, shininess=44.0, casts_shadow=False)
        win.add(SceneNode("curtain_rail", pos=(1.94, 2.64, 0.02), scl=(0.05, 0.04, 3.60), mesh=box, material=rail_mat))

        blue_curt_mat = Material(
            tex0=self.tex["curtain_blue"],
            uv_scale=(1.6, 2.4),
            specular=0.12,
            shininess=12.0,
            casts_shadow=False,
        )
        # Left blue curtain: z in [-1.74, -0.82] (width 0.92, center -1.28)
        win.add(
            SceneNode(
                "curtain_blue_left",
                pos=(1.94, 1.31, -1.28),
                rot=(0.0, -90.0, 0.0),
                scl=(0.92, 2.60, 1.0),
                mesh=curtain_pleat,
                material=blue_curt_mat,
            )
        )
        # Right blue curtain: z in [+0.50, +1.78] (width 1.28, center +1.14)
        win.add(
            SceneNode(
                "curtain_blue_right",
                pos=(1.94, 1.31, 1.14),
                rot=(0.0, -90.0, 0.0),
                scl=(1.28, 2.60, 1.0),
                mesh=curtain_pleat,
                material=blue_curt_mat,
            )
        )
        # Inner cream floral lace curtain draped on right half of window above radiator (sways with wind from cracked window!)
        lace_mat = Material(
            tex0=self.tex["curtain_lace"],
            uv_scale=(1.0, 1.8),
            specular=0.08,
            shininess=10.0,
            casts_shadow=False,
            sway=(0.016, 2.2, 0.55),
        )
        self.lace_curtain_mat = lace_mat
        win.add(
            SceneNode(
                "curtain_floral_lace",
                pos=(1.945, 1.56, 0.30),
                rot=(0.0, -90.0, 0.0),
                scl=(0.44, 2.08, 1.0),
                mesh=curtain_lace,
                material=lace_mat,
            )
        )

        # --- Sectional White Heating Radiator under Window (Photo 2!) ---
        rad = self.root.add(SceneNode("heating_radiator", pos=(2.09, 0.0, -0.18)))
        rad_mat = Material(color=(0.91, 0.92, 0.93, 1.0), specular=0.52, shininess=48.0)
        # Top & bottom horizontal manifold pipes
        rad.add(SceneNode("pipe_top", pos=(0.0, 0.60, 0.0), rot=(90.0, 0.0, 0.0), scl=(0.042, 0.86, 0.042), mesh=cyl, material=rad_mat))
        rad.add(SceneNode("pipe_bot", pos=(0.0, 0.14, 0.0), rot=(90.0, 0.0, 0.0), scl=(0.042, 0.86, 0.042), mesh=cyl, material=rad_mat))
        # Feed pipes to left wall
        rad.add(SceneNode("feed_pipe_b", pos=(0.02, 0.08, -0.46), rot=(90.0, 0.0, 0.0), scl=(0.032, 0.16, 0.032), mesh=cyl, material=rad_mat))
        # 10 vertical radiator fins
        for fi in range(10):
            fz = -0.38 + fi * 0.084
            rad.add(SceneNode(f"fin_{fi}", pos=(0.0, 0.37, fz), scl=(0.095, 0.52, 0.056), mesh=box, material=rad_mat))
        # Dark navy glove/cloth hanging on top of radiator (Photo 2 detail!)
        rad.add(
            SceneNode(
                "navy_glove",
                pos=(-0.03, 0.58, -0.24),
                rot=(0.0, 0.0, 12.0),
                scl=(0.07, 0.18, 0.08),
                mesh=box,
                material=Material(color=(0.12, 0.14, 0.26, 1.0), specular=0.08),
            )
        )

        # Full-size Simple Wooden Bed in rear-right of room (x in [-0.14, +1.86], z in [+0.84, +1.80])
        bed = self.root.add(SceneNode("full_bed", pos=(0.86, 0.0, 1.32)))
        bed_wood = Material(tex0=self.tex["shelf_wood"], specular=0.36, shininess=34.0)
        mattress_mat = Material(color=(0.94, 0.94, 0.96, 1.0), specular=0.08, shininess=10.0)
        duvet_mat = Material(
            color=(0.30, 0.38, 0.52, 1.0),
            tex0=self.tex["carpet_beige"],
            uv_scale=(2.0, 1.5),
            specular=0.06,
            shininess=8.0,
        )
        sheet_mat = Material(color=(0.96, 0.96, 0.98, 1.0), specular=0.08, shininess=10.0)
        pillow_mat = Material(color=(0.97, 0.97, 0.99, 1.0), specular=0.10, shininess=12.0)

        # 4 corner bed legs touching y=0.0 + wooden bed frame + headboard & footboard
        for lx in (-0.95, 0.95):
            for lz in (-0.43, 0.43):
                bed.add(SceneNode(f"leg_{lx}_{lz}", pos=(lx, 0.14, lz), scl=(0.06, 0.28, 0.06), mesh=box, material=bed_wood))
        bed.add(SceneNode("frame_box", pos=(0.0, 0.23, 0.0), scl=(1.98, 0.12, 0.94), mesh=box, material=bed_wood))
        bed.add(SceneNode("headboard", pos=(0.97, 0.44, 0.0), scl=(0.05, 0.88, 0.96), mesh=box, material=bed_wood))
        bed.add(SceneNode("footboard", pos=(-0.97, 0.26, 0.0), scl=(0.05, 0.52, 0.96), mesh=box, material=bed_wood))

        # Mattress, warm blanket/duvet, folded top sheet edge & two pillows
        bed.add(SceneNode("mattress", pos=(0.0, 0.36, 0.0), scl=(1.90, 0.16, 0.88), mesh=box, material=mattress_mat))
        bed.add(SceneNode("duvet", pos=(-0.22, 0.405, 0.0), scl=(1.42, 0.10, 0.90), mesh=box, material=duvet_mat))
        bed.add(SceneNode("sheet_fold", pos=(0.44, 0.450, 0.0), scl=(0.14, 0.025, 0.89), mesh=box, material=sheet_mat))
        for pz in (-0.21, 0.21):
            bed.add(
                SceneNode(
                    f"pillow_{pz}",
                    pos=(0.73, 0.49, pz),
                    rot=(0.0, 0.0, -14.0),
                    scl=(0.34, 0.13, 0.38),
                    mesh=self.meshes["sphere"],
                    material=pillow_mat,
                )
            )

    # ------------------------------------------------------------------
    # 8. Snowy Winter Landscape Beyond the Window (Terrain, Pines, Snowman, Streetlamp, Icicles, Houses)
    # ------------------------------------------------------------------
    def _build_winter_exterior(self) -> None:
        ext = self.root.add(SceneNode("winter_exterior"))
        box = self.meshes["box"]
        cyl = self.meshes["cyl"]
        cone = self.meshes["cone"]
        sphere = self.meshes["sphere"]
        torus = self.meshes["torus"]
        quad = self.meshes["quad"]

        x0 = self.EXTERIOR_WALL_X

        # Panoramic Winter Twilight Sky Dome surrounding the outdoor courtyard
        sky_mat = Material(
            tex0=self.tex["winter_sky"],
            ambient=0.15,
            diffuse=0.05,
            specular=0.0,
            emissive=(0.88, 0.92, 1.0),
            casts_shadow=False,
        )
        ext.add(SceneNode("sky_dome", pos=(14.0, 6.0, 0.0), rot=(0.0, 180.0, 0.0), scl=(56.0, 32.0, 56.0), mesh=sphere, material=sky_mat))

        # Multi-Textured Rolling Snow Terrain (blending snow_fresh + ice_path along curved footpath!)
        terrain_mat = Material(
            tex0=self.tex["snow_fresh"],
            tex1=self.tex["ice_path"],
            multi_tex_mode=1,
            uv_scale=(14.0, 14.0),
            ambient=0.95,
            diffuse=0.95,
            specular=0.45,
            shininess=48.0,
            casts_shadow=False,
        )
        ext.add(SceneNode("snow_terrain", pos=(x0, -0.12, 0.0), mesh=self.meshes["terrain"], material=terrain_mat))

        # Exterior Window Sill + Glistening Semi-Transparent Icicles hanging along top window edge!
        ext.add(SceneNode("ext_sill", pos=(x0 + 0.06, 0.77, -0.18), scl=(0.14, 0.03, 1.46), mesh=box, material=Material(color=(0.90, 0.93, 0.98, 1.0))))
        ext.add(SceneNode("sill_snow", pos=(x0 + 0.07, 0.80, -0.18), scl=(0.13, 0.035, 1.42), mesh=sphere, material=Material(tex0=self.tex["snow_fresh"])))

        icicle_mat = Material(
            color=(0.82, 0.93, 1.0, 0.56),
            specular=0.95,
            shininess=128.0,
            transparent=True,
            casts_shadow=False,
        )
        icicle_lengths = [0.16, 0.25, 0.14, 0.29, 0.19, 0.12, 0.24, 0.17, 0.27, 0.15]
        for idx, ilen in enumerate(icicle_lengths):
            iz = -0.78 + idx * 0.135
            ext.add(
                SceneNode(
                    f"icicle_{idx}",
                    pos=(x0 + 0.04, 2.22 - ilen * 0.5, iz),
                    rot=(180.0, 0.0, 0.0),
                    scl=(0.028, ilen, 0.028),
                    mesh=cone,
                    material=icicle_mat,
                )
            )

        # Semi-Transparent Frozen Ice Patch beside footpath (GL_BLEND)
        ice_y = outdoor_terrain_y(4.3, -1.6) + 0.025
        ext.add(
            SceneNode(
                "frozen_pond_patch",
                pos=(x0 + 4.3, ice_y, -1.6),
                rot=(-90.0, 12.0, 0.0),
                scl=(2.1, 1.5, 1.0),
                mesh=quad,
                material=Material(
                    color=(0.68, 0.86, 0.98, 0.52),
                    tex0=self.tex["glass_tint"],
                    specular=0.96,
                    shininess=128.0,
                    transparent=True,
                    casts_shadow=False,
                ),
            )
        )

        # --- Snowy Pine Trees Grove (Composite + Vertex-Shader Wind Sway!) ---
        bark_mat = Material(tex0=self.tex["tree_bark"], specular=0.10, shininess=10.0)
        tree_specs = [
            (3.4, -2.6, 1.05),
            (4.8,  2.3, 1.18),
            (7.8, -3.8, 1.35),
            (9.2,  0.4, 1.25),
            (11.4, -1.9, 1.50),
            (12.2,  3.6, 1.42),
            (15.5, -5.2, 1.65),
            (16.2,  1.8, 1.55),
        ]
        for ti, (lx, wz, sc) in enumerate(tree_specs):
            ty = outdoor_terrain_y(lx, wz)
            wx = x0 + lx
            pine_mat = Material(
                tex0=self.tex["pine_snow"],
                uv_scale=(2.0, 1.0),
                specular=0.22,
                shininess=24.0,
                sway=(0.022, 1.35 + (ti % 3) * 0.25, ty + 0.35),
            )
            tree = ext.add(SceneNode(f"pine_tree_{ti}", pos=(wx, ty, wz), scl=(sc, sc, sc)))
            tree.add(SceneNode("trunk", pos=(0.0, 0.45, 0.0), scl=(0.24, 0.95, 0.24), mesh=cyl, material=bark_mat))
            tiers = [
                (0.95, 1.45, 1.15),
                (1.62, 1.18, 1.05),
                (2.22, 0.90, 0.92),
                (2.74, 0.60, 0.78),
            ]
            for tier_i, (cy_off, rad_w, h_cone) in enumerate(tiers):
                tree.add(SceneNode(f"bough_{tier_i}", pos=(0.0, cy_off, 0.0), scl=(rad_w, h_cone, rad_w), mesh=cone, material=pine_mat))

        # --- Classic 3-Tier Snowman right in view of the Window! ---
        sm_lx, sm_z = 3.65, 0.35
        sm_y = outdoor_terrain_y(sm_lx, sm_z)
        sm = ext.add(SceneNode("snowman", pos=(x0 + sm_lx, sm_y, sm_z), rot=(0.0, -108.0, 0.0)))
        snow_ball_mat = Material(tex0=self.tex["snow_fresh"], specular=0.35, shininess=32.0)
        coal_mat = Material(color=(0.08, 0.08, 0.10, 1.0), specular=0.4, shininess=28.0)
        carrot_mat = Material(color=(0.96, 0.44, 0.08, 1.0), specular=0.3, shininess=20.0)
        scarf_mat = Material(color=(0.82, 0.14, 0.18, 1.0), specular=0.15, shininess=12.0)
        bucket_mat = Material(color=(0.24, 0.32, 0.44, 1.0), specular=0.65, shininess=56.0)

        sm.add(SceneNode("ball_bot", pos=(0.0, 0.32, 0.0), scl=(0.72, 0.66, 0.72), mesh=sphere, material=snow_ball_mat))
        sm.add(SceneNode("ball_mid", pos=(0.0, 0.80, 0.0), scl=(0.52, 0.48, 0.52), mesh=sphere, material=snow_ball_mat))
        sm.add(SceneNode("ball_head", pos=(0.0, 1.16, 0.0), scl=(0.36, 0.35, 0.36), mesh=sphere, material=snow_ball_mat))
        sm.add(SceneNode("scarf_ring", pos=(0.0, 1.00, 0.0), scl=(0.44, 0.30, 0.44), mesh=torus, material=scarf_mat))
        sm.add(SceneNode("scarf_tail", pos=(0.10, 0.86, 0.21), rot=(12.0, 0.0, -14.0), scl=(0.08, 0.26, 0.03), mesh=box, material=scarf_mat))
        sm.add(SceneNode("carrot_nose", pos=(0.0, 1.16, 0.23), rot=(90.0, 0.0, 0.0), scl=(0.055, 0.18, 0.055), mesh=cone, material=carrot_mat))
        for ex in (-0.065, 0.065):
            sm.add(SceneNode(f"eye_{ex}", pos=(ex, 1.21, 0.16), scl=(0.036, 0.036, 0.036), mesh=sphere, material=coal_mat))
        for by, bz in ((0.88, 0.24), (0.78, 0.255), (0.68, 0.24)):
            sm.add(SceneNode(f"btn_{by}", pos=(0.0, by, bz), scl=(0.038, 0.038, 0.038), mesh=sphere, material=coal_mat))
        sm.add(SceneNode("bucket_hat", pos=(0.02, 1.40, -0.01), rot=(6.0, 0.0, -8.0), scl=(0.30, 0.26, 0.30), mesh=self.meshes["frustum_cup"], material=bucket_mat))
        for sx in (-1.0, 1.0):
            sm.add(SceneNode(f"twig_arm_{sx}", pos=(sx * 0.36, 0.88, 0.0), rot=(0.0, 0.0, sx * -52.0), scl=(0.022, 0.42, 0.022), mesh=cyl, material=bark_mat))

        # --- Vintage Outdoor Streetlamp beside the Curved Snowy Footpath ---
        lamp_lx, lamp_z = 4.65, -0.95
        lamp_y = outdoor_terrain_y(lamp_lx, lamp_z)
        slamp = ext.add(SceneNode("streetlamp", pos=(x0 + lamp_lx, lamp_y, lamp_z)))
        iron_mat = Material(color=(0.14, 0.16, 0.19, 1.0), specular=0.65, shininess=64.0)
        slamp.add(SceneNode("plinth", pos=(0.0, 0.20, 0.0), scl=(0.24, 0.42, 0.24), mesh=cyl, material=iron_mat))
        slamp.add(SceneNode("pole", pos=(0.0, 1.52, 0.0), scl=(0.09, 2.45, 0.09), mesh=cyl, material=iron_mat))
        slamp.add(SceneNode("lantern_cap", pos=(0.0, 2.98, 0.0), scl=(0.42, 0.18, 0.42), mesh=cone, material=iron_mat))
        slamp.add(SceneNode("snow_cap", pos=(0.0, 3.04, 0.0), scl=(0.36, 0.12, 0.36), mesh=cone, material=snow_ball_mat))
        slamp.add(
            SceneNode(
                "bulb_core",
                pos=(0.0, 2.80, 0.0),
                scl=(0.18, 0.22, 0.18),
                mesh=sphere,
                material=Material(
                    color=(1.0, 0.88, 0.58, 1.0),
                    emissive=(1.25, 0.95, 0.48),
                    casts_shadow=False,
                ),
            )
        )
        slamp.add(
            SceneNode(
                "lantern_glass",
                pos=(0.0, 2.80, 0.0),
                scl=(0.28, 0.28, 0.28),
                mesh=self.meshes["frustum_cup"],
                material=Material(
                    color=(1.0, 0.93, 0.76, 0.34),
                    specular=0.85,
                    shininess=96.0,
                    transparent=True,
                    casts_shadow=False,
                ),
            )
        )

        # Wooden Snow-Capped Courtyard Fence along z = -4.8
        fence_mat = Material(tex0=self.tex["shelf_wood"], specular=0.15, shininess=16.0)
        for fi in range(9):
            flx = 1.6 + fi * 1.35
            fz = -4.6
            fy = outdoor_terrain_y(flx, fz)
            ext.add(SceneNode(f"fpost_{fi}", pos=(x0 + flx, fy + 0.45, fz), scl=(0.09, 0.95, 0.09), mesh=box, material=fence_mat))
            if fi < 8:
                ext.add(SceneNode(f"frail1_{fi}", pos=(x0 + flx + 0.675, fy + 0.68, fz), scl=(1.35, 0.07, 0.04), mesh=box, material=fence_mat))
                ext.add(SceneNode(f"frail2_{fi}", pos=(x0 + flx + 0.675, fy + 0.36, fz), scl=(1.35, 0.07, 0.04), mesh=box, material=fence_mat))
                ext.add(SceneNode(f"fsnow_{fi}", pos=(x0 + flx + 0.675, fy + 0.73, fz), scl=(1.34, 0.035, 0.05), mesh=box, material=snow_ball_mat))

        # Distant Cozy Winter Cottages with Snow-Covered Roofs & Glowing Warm Windows
        wall_cottage = Material(color=(0.68, 0.64, 0.60, 1.0), specular=0.10)
        warm_win = Material(color=(1.0, 0.82, 0.45, 1.0), emissive=(1.1, 0.78, 0.32), casts_shadow=False)
        for ci, (clx, cz, cw, ch, cd, rot_y) in enumerate([
            (18.5, -2.4, 3.8, 2.8, 4.6, 12.0),
            (20.5,  3.8, 4.2, 3.2, 5.0, -16.0),
        ]):
            cy = outdoor_terrain_y(clx, cz)
            cot = ext.add(SceneNode(f"cottage_{ci}", pos=(x0 + clx, cy, cz), rot=(0.0, rot_y, 0.0)))
            cot.add(SceneNode("body", pos=(0.0, ch * 0.5, 0.0), scl=(cw, ch, cd), mesh=box, material=wall_cottage))
            cot.add(SceneNode("roof_snow", pos=(0.0, ch + 0.85, 0.0), rot=(0.0, 45.0, 0.0), scl=(cw * 0.92, 1.75, cd * 0.92), mesh=cone, material=snow_ball_mat))
            cot.add(SceneNode("chimney", pos=(0.4, ch + 1.25, -0.6), scl=(0.45, 1.1, 0.45), mesh=box, material=fence_mat))
            for wz_off in (-1.1, 1.1):
                cot.add(SceneNode(f"win_{wz_off}", pos=(-cw * 0.5 - 0.02, ch * 0.52, wz_off), rot=(0.0, -90.0, 0.0), scl=(0.75, 0.92, 1.0), mesh=quad, material=warm_win))

    # ------------------------------------------------------------------
    # 9. Flying FPV Quadcopter Drone right outside the Window
    # ------------------------------------------------------------------
    def _build_fpv_drone(self) -> None:
        box = self.meshes["box"]
        cyl = self.meshes["cyl"]
        sphere = self.meshes["sphere"]

        drone = self.root.add(SceneNode("fpv_drone", pos=(3.35, 1.52, -0.48), scl=(1.42, 1.42, 1.42)))
        self.drone_node = drone

        carbon_mat = Material(color=(0.12, 0.13, 0.15, 1.0), specular=0.55, shininess=52.0)
        battery_mat = Material(color=(0.16, 0.38, 0.78, 1.0), specular=0.45, shininess=38.0)
        strap_mat = Material(color=(0.08, 0.08, 0.09, 1.0), specular=0.15)
        xt60_mat = Material(color=(0.96, 0.78, 0.10, 1.0), specular=0.40)
        copper_mat = Material(color=(0.82, 0.46, 0.18, 1.0), specular=0.80, shininess=72.0)
        lens_mat = Material(color=(0.05, 0.08, 0.14, 1.0), specular=0.95, shininess=120.0)
        vtx_red = Material(color=(0.86, 0.16, 0.18, 1.0), specular=0.50, shininess=40.0)
        led_front = Material(color=(0.18, 1.0, 0.52, 1.0), emissive=(0.45, 1.45, 0.75), casts_shadow=False)
        led_rear = Material(color=(1.0, 0.18, 0.16, 1.0), emissive=(1.50, 0.25, 0.20), casts_shadow=False)
        prop_blade_mat = Material(color=(0.18, 0.20, 0.24, 0.86), specular=0.5, transparent=True, casts_shadow=False)
        prop_blur_mat = Material(color=(0.70, 0.78, 0.88, 0.24), specular=0.6, transparent=True, casts_shadow=False)

        # Carbon-fiber X-frame central body (local -X is nose/camera direction)
        drone.add(SceneNode("frame_bot", pos=(0.0, -0.012, 0.0), scl=(0.23, 0.008, 0.088), mesh=box, material=carbon_mat))
        drone.add(SceneNode("frame_top", pos=(0.0, 0.016, 0.0), scl=(0.20, 0.007, 0.078), mesh=box, material=carbon_mat))
        for sx in (-0.075, 0.0, 0.075):
            for sz in (-0.032, 0.032):
                drone.add(SceneNode(f"standoff_{sx}_{sz}", pos=(sx, 0.002, sz), scl=(0.008, 0.026, 0.008), mesh=cyl, material=vtx_red))

        # Top-mounted 6S LiPo battery + strap + XT60 connector
        drone.add(SceneNode("lipo_pack", pos=(0.01, 0.042, 0.0), scl=(0.115, 0.042, 0.052), mesh=box, material=battery_mat))
        drone.add(SceneNode("lipo_strap", pos=(0.01, 0.043, 0.0), scl=(0.026, 0.046, 0.056), mesh=box, material=strap_mat))
        drone.add(SceneNode("xt60_plug", pos=(0.074, 0.046, 0.018), scl=(0.020, 0.014, 0.016), mesh=box, material=xt60_mat))

        # Nose FPV camera tilted upward 22 deg for forward flight + glossy lens
        cam_fpv = drone.add(SceneNode("fpv_cam", pos=(-0.102, 0.004, 0.0), rot=(0.0, 0.0, -22.0)))
        cam_fpv.add(SceneNode("housing", pos=(0.0, 0.0, 0.0), scl=(0.028, 0.028, 0.028), mesh=box, material=carbon_mat))
        cam_fpv.add(SceneNode("barrel", pos=(-0.016, 0.0, 0.0), rot=(0.0, 0.0, 90.0), scl=(0.022, 0.016, 0.022), mesh=cyl, material=lens_mat))

        # Rear 5.8GHz VTX Lollipop antenna
        vtx = drone.add(SceneNode("vtx_antenna", pos=(0.108, 0.025, 0.0), rot=(0.0, 0.0, -32.0)))
        vtx.add(SceneNode("stalk", pos=(0.0, 0.04, 0.0), scl=(0.007, 0.08, 0.007), mesh=cyl, material=carbon_mat))
        vtx.add(SceneNode("pod", pos=(0.0, 0.085, 0.0), scl=(0.026, 0.028, 0.026), mesh=cyl, material=vtx_red))

        # 4 Diagonal Arms + Brushless Motors + Nav LEDs + Spinning 3-Blade Propellers
        arm_specs = [
            ("fl", -1.0, -1.0,  42.0,  1.0, led_front),
            ("fr", -1.0,  1.0, -42.0, -1.0, led_front),
            ("rl",  1.0, -1.0, -42.0, -1.0, led_rear),
            ("rr",  1.0,  1.0,  42.0,  1.0, led_rear),
        ]
        for tag, sx, sz, yaw_arm, spin_dir, led_mat in arm_specs:
            mx, mz = sx * 0.145, sz * 0.135
            drone.add(
                SceneNode(
                    f"arm_{tag}",
                    pos=(mx * 0.5, -0.008, mz * 0.5),
                    rot=(0.0, yaw_arm, 0.0),
                    scl=(0.20, 0.009, 0.022),
                    mesh=box,
                    material=carbon_mat,
                )
            )
            # LED beacon strip under motor mount
            drone.add(SceneNode(f"led_{tag}", pos=(mx * 0.85, -0.016, mz * 0.85), scl=(0.032, 0.008, 0.016), mesh=box, material=led_mat))
            # Brushless motor stator & bell
            drone.add(SceneNode(f"stator_{tag}", pos=(mx, 0.004, mz), scl=(0.034, 0.014, 0.034), mesh=cyl, material=copper_mat))
            drone.add(SceneNode(f"bell_{tag}", pos=(mx, 0.012, mz), scl=(0.038, 0.014, 0.038), mesh=cyl, material=carbon_mat))
            # Motion-blurred translucent rotor disc
            drone.add(SceneNode(f"blur_{tag}", pos=(mx, 0.023, mz), scl=(0.175, 0.002, 0.175), mesh=cyl, material=prop_blur_mat))
            # Spinning 3-blade hub
            hub = drone.add(SceneNode(f"prop_hub_{tag}", pos=(mx, 0.024, mz)))
            hub.add(SceneNode("nut", pos=(0.0, 0.005, 0.0), scl=(0.012, 0.012, 0.012), mesh=sphere, material=vtx_red))
            for bi in range(3):
                b_piv = hub.add(SceneNode(f"b_{bi}", rot=(0.0, bi * 120.0, 0.0)))
                b_piv.add(SceneNode("blade", pos=(0.044, 0.0, 0.0), rot=(14.0, 0.0, 0.0), scl=(0.084, 0.003, 0.016), mesh=box, material=prop_blade_mat))
            self.drone_prop_nodes.append((hub, spin_dir))

    # ------------------------------------------------------------------
    # Dynamic Time-Based Animation Update (deltaTime independent of FPS)
    # ------------------------------------------------------------------
    def update(self, dt: float) -> None:
        self.time += dt

        # 1) Smooth RGB studio microphone color wave (cyan -> emerald -> warm gold -> cyan)
        hue = (0.46 + 0.16 * math.sin(self.time * 0.85)) % 1.0
        r, g, b = colorsys.hsv_to_rgb(hue, 0.76, 1.0)
        if self.mic_glow_mat is not None:
            self.mic_glow_mat.color = (r, g, b, 1.0)
            self.mic_glow_mat.emissive = (r * 0.95, g * 0.95, b * 0.95)
        self.mic_light_color = np.array([r * 0.55, g * 0.55, b * 0.55], dtype=np.float32)

        # 2) Subtle Wi-Fi router activity LED pulse
        if self.router_led_mat is not None:
            pulse = 0.45 + 0.55 * abs(math.sin(self.time * 5.2))
            self.router_led_mat.emissive = (0.15 * pulse, 0.95 * pulse, 0.55 * pulse)

        # 3) Smooth Venetian blinds raise/lower animation when toggled with 'B'
        target_blinds = 0.08 if self.blinds_open else 0.58
        diff = target_blinds - self.blinds_factor
        self.blinds_factor += diff * min(1.0, dt * 4.5)
        if self.blinds_node is not None:
            full_h = 1.28
            cur_h = max(0.06, full_h * self.blinds_factor)
            top_y = 2.13
            self.blinds_node.pos = (2.155, top_y - cur_h * 0.5, -0.515)
            self.blinds_node.scl = (0.59, cur_h, 1.0)
            self.blinds_node.material.uv_scale = (1.0, max(0.15, 1.5 * self.blinds_factor))

        # 4) Smooth right window sash open/close animation ('O' key) & wind breeze on lace curtain
        target_deg = 17.0 if self.window_ajar else 0.0
        self.window_open_deg += (target_deg - self.window_open_deg) * min(1.0, dt * 5.0)
        if self.right_sash_pivot is not None:
            self.right_sash_pivot.rot = (0.0, self.window_open_deg, 0.0)
        if self.lace_curtain_mat is not None:
            breeze = 0.016 if self.window_ajar else 0.005
            self.lace_curtain_mat.sway = (breeze, 2.3 if self.window_ajar else 1.5, 0.55)

        # 5) Subtle ergonomic chair idle swivel breathing (gentle 2.5 degree sway)
        if self.chair_node is not None:
            self.chair_node.rot = (0.0, 162.0 + 2.8 * math.sin(self.time * 0.65), 0.0)

        # 6) Agile FPV quadcopter flight right outside the window + spinning propellers
        if self.drone_node is not None and self.drone_node.visible:
            t = self.time
            # Smooth figure-8 hover & strafe maneuver clearly visible through both window sashes
            dx = 3.35 + 0.40 * math.sin(t * 0.95) + 0.12 * math.cos(t * 1.90)
            dy = 1.30 + 0.18 * math.sin(t * 1.50 + 0.4) + 0.04 * math.sin(t * 3.8)
            dz = -0.20 + 0.36 * math.sin(t * 0.62 + 0.85)

            vx = 0.42 * 0.95 * math.cos(t * 0.95) - 0.12 * 1.90 * math.sin(t * 1.90)
            vz = 0.42 * 0.62 * math.cos(t * 0.62 + 0.85)

            # Orient drone nose (-X local) generally toward the room window with dynamic yaw/pitch/roll banking
            yaw_deg = 24.0 * math.sin(t * 0.75) - 14.0 * vz
            pitch_deg = -16.0 * vx
            roll_deg = -26.0 * vz

            self.drone_node.pos = (dx, dy, dz)
            self.drone_node.rot = (roll_deg, yaw_deg, pitch_deg)
            self.drone_world_pos = np.array([dx, dy, dz], dtype=np.float32)

            self.drone_prop_angle = (self.drone_prop_angle + 2800.0 * dt) % 360.0
            for hub, sdir in self.drone_prop_nodes:
                hub.rot = (0.0, sdir * self.drone_prop_angle, 0.0)

    def collect_render_lists(self) -> tuple[list[RenderItem], list[RenderItem]]:
        opaque: list[RenderItem] = []
        transparent: list[RenderItem] = []
        self.root.collect(identity(), opaque, transparent)
        return opaque, transparent
