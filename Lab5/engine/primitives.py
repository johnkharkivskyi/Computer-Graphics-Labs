"""Procedural 3D mesh primitives uploaded to OpenGL VAO/VBO/EBO."""

from __future__ import annotations
import ctypes
import math
import numpy as np
from OpenGL.GL import (
    GL_ARRAY_BUFFER,
    GL_ELEMENT_ARRAY_BUFFER,
    GL_FALSE,
    GL_FLOAT,
    GL_STATIC_DRAW,
    GL_TRIANGLES,
    GL_UNSIGNED_INT,
    glBindBuffer,
    glBindVertexArray,
    glBufferData,
    glDeleteBuffers,
    glDeleteVertexArrays,
    glDrawElements,
    glEnableVertexAttribArray,
    glGenBuffers,
    glGenVertexArrays,
    glVertexAttribPointer,
)


class Mesh:
    """OpenGL 3.3 Core VAO/VBO/EBO mesh with interleaved (pos3, norm3, uv2)."""

    def __init__(self, vertices: np.ndarray, indices: np.ndarray) -> None:
        verts = np.ascontiguousarray(vertices, dtype=np.float32)
        idxs = np.ascontiguousarray(indices, dtype=np.uint32)
        self.index_count = int(idxs.size)

        self.vao = glGenVertexArrays(1)
        self.vbo = glGenBuffers(1)
        self.ebo = glGenBuffers(1)

        glBindVertexArray(self.vao)

        glBindBuffer(GL_ARRAY_BUFFER, self.vbo)
        glBufferData(GL_ARRAY_BUFFER, verts.nbytes, verts, GL_STATIC_DRAW)

        glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, self.ebo)
        glBufferData(GL_ELEMENT_ARRAY_BUFFER, idxs.nbytes, idxs, GL_STATIC_DRAW)

        stride = 8 * 4  # 8 float32 values per vertex
        # layout(location = 0) in vec3 a_pos
        glEnableVertexAttribArray(0)
        glVertexAttribPointer(0, 3, GL_FLOAT, GL_FALSE, stride, ctypes.c_void_p(0))
        # layout(location = 1) in vec3 a_normal
        glEnableVertexAttribArray(1)
        glVertexAttribPointer(1, 3, GL_FLOAT, GL_FALSE, stride, ctypes.c_void_p(12))
        # layout(location = 2) in vec2 a_uv
        glEnableVertexAttribArray(2)
        glVertexAttribPointer(2, 2, GL_FLOAT, GL_FALSE, stride, ctypes.c_void_p(24))

        glBindVertexArray(0)

    def draw(self) -> None:
        glBindVertexArray(self.vao)
        glDrawElements(GL_TRIANGLES, self.index_count, GL_UNSIGNED_INT, ctypes.c_void_p(0))
        glBindVertexArray(0)

    def destroy(self) -> None:
        glDeleteBuffers(2, [self.vbo, self.ebo])
        glDeleteVertexArrays(1, [self.vao])


def create_box() -> Mesh:
    """Unit cube [-0.5, 0.5]^3 with outward normals and clean per-face UVs."""
    # Each face: 4 vertices (pos3, norm3, uv2)
    faces = [
        # +Z front
        (
            [(-0.5, -0.5, 0.5), (0.5, -0.5, 0.5), (0.5, 0.5, 0.5), (-0.5, 0.5, 0.5)],
            (0.0, 0.0, 1.0),
        ),
        # -Z back
        (
            [(0.5, -0.5, -0.5), (-0.5, -0.5, -0.5), (-0.5, 0.5, -0.5), (0.5, 0.5, -0.5)],
            (0.0, 0.0, -1.0),
        ),
        # +X right
        (
            [(0.5, -0.5, 0.5), (0.5, -0.5, -0.5), (0.5, 0.5, -0.5), (0.5, 0.5, 0.5)],
            (1.0, 0.0, 0.0),
        ),
        # -X left
        (
            [(-0.5, -0.5, -0.5), (-0.5, -0.5, 0.5), (-0.5, 0.5, 0.5), (-0.5, 0.5, -0.5)],
            (-1.0, 0.0, 0.0),
        ),
        # +Y top
        (
            [(-0.5, 0.5, 0.5), (0.5, 0.5, 0.5), (0.5, 0.5, -0.5), (-0.5, 0.5, -0.5)],
            (0.0, 1.0, 0.0),
        ),
        # -Y bottom
        (
            [(-0.5, -0.5, -0.5), (0.5, -0.5, -0.5), (0.5, -0.5, 0.5), (-0.5, -0.5, 0.5)],
            (0.0, -1.0, 0.0),
        ),
    ]
    uvs = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
    verts = []
    idxs = []
    for f_idx, (positions, normal) in enumerate(faces):
        base = f_idx * 4
        for p, uv in zip(positions, uvs):
            verts.extend([p[0], p[1], p[2], normal[0], normal[1], normal[2], uv[0], uv[1]])
        idxs.extend([base, base + 1, base + 2, base, base + 2, base + 3])
    return Mesh(np.array(verts, dtype=np.float32), np.array(idxs, dtype=np.uint32))


def create_quad_xy() -> Mesh:
    """Single-sided quad in XY plane [-0.5, 0.5]^2 facing +Z."""
    verts = [
        -0.5, -0.5, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0,
         0.5, -0.5, 0.0, 0.0, 0.0, 1.0, 1.0, 0.0,
         0.5,  0.5, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0,
        -0.5,  0.5, 0.0, 0.0, 0.0, 1.0, 0.0, 1.0,
    ]
    idxs = [0, 1, 2, 0, 2, 3]
    return Mesh(np.array(verts, dtype=np.float32), np.array(idxs, dtype=np.uint32))


def create_sphere(sectors: int = 32, stacks: int = 20, radius: float = 0.5) -> Mesh:
    """UV sphere centered at origin with default diameter 1.0 (radius 0.5)."""
    verts = []
    idxs = []
    for i in range(stacks + 1):
        v = i / stacks
        phi = math.pi * (0.5 - v)
        y = radius * math.sin(phi)
        r_xz = radius * math.cos(phi)
        ny = math.sin(phi)
        n_xz = math.cos(phi)
        for j in range(sectors + 1):
            u = j / sectors
            theta = u * 2.0 * math.pi
            x = r_xz * math.cos(theta)
            z = r_xz * math.sin(theta)
            nx = n_xz * math.cos(theta)
            nz = n_xz * math.sin(theta)
            verts.extend([x, y, z, nx, ny, nz, u, 1.0 - v])

    row = sectors + 1
    for i in range(stacks):
        for j in range(sectors):
            k1 = i * row + j
            k2 = k1 + row
            idxs.extend([k1, k2, k1 + 1, k1 + 1, k2, k2 + 1])

    return Mesh(np.array(verts, dtype=np.float32), np.array(idxs, dtype=np.uint32))


def create_cylinder(
    sectors: int = 32,
    radius_top: float = 0.5,
    radius_bottom: float = 0.5,
    height: float = 1.0,
    caps: bool = True,
) -> Mesh:
    """Cylinder/frustum along Y in [-height/2, +height/2]."""
    verts = []
    idxs = []
    half_h = height * 0.5
    slope = (radius_bottom - radius_top) / max(height, 1e-6)

    # Side surface
    for i, (y, r, v) in enumerate([(-half_h, radius_bottom, 0.0), (half_h, radius_top, 1.0)]):
        for j in range(sectors + 1):
            u = j / sectors
            theta = u * 2.0 * math.pi
            ct, st = math.cos(theta), math.sin(theta)
            nx, ny, nz = ct, slope, st
            inv_len = 1.0 / math.sqrt(nx * nx + ny * ny + nz * nz)
            verts.extend([r * ct, y, r * st, nx * inv_len, ny * inv_len, nz * inv_len, 1.0 - u, v])

    row = sectors + 1
    for j in range(sectors):
        b0 = j
        b1 = j + 1
        t0 = row + j
        t1 = row + j + 1
        idxs.extend([b0, t0, b1, b1, t0, t1])

    if caps:
        # Top cap
        if radius_top > 1e-5:
            center_idx = len(verts) // 8
            verts.extend([0.0, half_h, 0.0, 0.0, 1.0, 0.0, 0.5, 0.5])
            for j in range(sectors + 1):
                theta = (j / sectors) * 2.0 * math.pi
                ct, st = math.cos(theta), math.sin(theta)
                verts.extend([
                    radius_top * ct, half_h, radius_top * st,
                    0.0, 1.0, 0.0,
                    0.5 + 0.5 * ct, 0.5 + 0.5 * st,
                ])
            for j in range(sectors):
                idxs.extend([center_idx, center_idx + 1 + j + 1, center_idx + 1 + j])

        # Bottom cap
        if radius_bottom > 1e-5:
            center_idx = len(verts) // 8
            verts.extend([0.0, -half_h, 0.0, 0.0, -1.0, 0.0, 0.5, 0.5])
            for j in range(sectors + 1):
                theta = (j / sectors) * 2.0 * math.pi
                ct, st = math.cos(theta), math.sin(theta)
                verts.extend([
                    radius_bottom * ct, -half_h, radius_bottom * st,
                    0.0, -1.0, 0.0,
                    0.5 + 0.5 * ct, 0.5 + 0.5 * st,
                ])
            for j in range(sectors):
                idxs.extend([center_idx, center_idx + 1 + j, center_idx + 1 + j + 1])

    return Mesh(np.array(verts, dtype=np.float32), np.array(idxs, dtype=np.uint32))


def create_cone(sectors: int = 32, radius: float = 0.5, height: float = 1.0) -> Mesh:
    """Cone along Y in [-height/2, +height/2] with apex at +height/2."""
    return create_cylinder(sectors=sectors, radius_top=0.0, radius_bottom=radius, height=height, caps=True)


def create_torus(
    major_r: float = 0.36,
    minor_r: float = 0.14,
    major_seg: int = 36,
    minor_seg: int = 18,
    arc_fraction: float = 1.0,
) -> Mesh:
    """Torus (or partial torus arc for headband/handles) in XZ plane."""
    verts = []
    idxs = []
    max_angle = 2.0 * math.pi * arc_fraction
    for i in range(major_seg + 1):
        u = i / major_seg
        theta = u * max_angle
        ct, st = math.cos(theta), math.sin(theta)
        for j in range(minor_seg + 1):
            v = j / minor_seg
            phi = v * 2.0 * math.pi
            cp, sp = math.cos(phi), math.sin(phi)
            r = major_r + minor_r * cp
            x = r * ct
            y = minor_r * sp
            z = r * st
            nx = cp * ct
            ny = sp
            nz = cp * st
            verts.extend([x, y, z, nx, ny, nz, u, v])

    row = minor_seg + 1
    for i in range(major_seg):
        for j in range(minor_seg):
            k1 = i * row + j
            k2 = k1 + row
            idxs.extend([k1, k2, k1 + 1, k1 + 1, k2, k2 + 1])

    return Mesh(np.array(verts, dtype=np.float32), np.array(idxs, dtype=np.uint32))


def create_curtain(
    folds: int = 8,
    depth: float = 0.055,
    segs_u: int = 64,
    segs_v: int = 28,
    gather_bottom: float = 0.0,
) -> Mesh:
    """Pleated two-sided curtain surface in XY [-0.5, 0.5]^2 with smooth wave normals."""
    verts = []
    idxs = []

    for side in (1.0, -1.0):
        base_idx = len(verts) // 8
        for iv in range(segs_v + 1):
            v = iv / segs_v  # 0 = bottom, 1 = top
            y = -0.5 + v
            # Optional gentle drape curve near bottom (like lace curtain over radiator)
            drape_shift = gather_bottom * math.sin((1.0 - v) * math.pi * 0.85) ** 2
            amp = depth * (0.65 + 0.35 * (1.0 - v))
            freq = folds * 2.0 * math.pi
            for iu in range(segs_u + 1):
                u = iu / segs_u
                x = -0.5 + u + drape_shift * (0.5 - u) * 0.35
                wave = math.sin(u * freq)
                dwave_du = freq * math.cos(u * freq) * amp
                z = amp * wave + side * 0.0015 + drape_shift * 0.06
                nx = -dwave_du * side
                ny = 0.0
                nz = 1.0 * side
                inv_l = 1.0 / math.sqrt(nx * nx + ny * ny + nz * nz)
                verts.extend([x, y, z, nx * inv_l, ny * inv_l, nz * inv_l, u, v])

        row = segs_u + 1
        for iv in range(segs_v):
            for iu in range(segs_u):
                k1 = base_idx + iv * row + iu
                k2 = k1 + row
                if side > 0:
                    idxs.extend([k1, k1 + 1, k2, k1 + 1, k2 + 1, k2])
                else:
                    idxs.extend([k1, k2, k1 + 1, k1 + 1, k2, k2 + 1])

    return Mesh(np.array(verts, dtype=np.float32), np.array(idxs, dtype=np.uint32))


def create_rounded_panel(segs_curve: int = 16) -> Mesh:
    """Thick furniture side panel in YZ [-0.5, 0.5] with rounded front-top corner (+Z, +Y)."""
    # Extruded profile along X in [-0.5, 0.5], profile in (y, z) within [-0.5, 0.5]^2
    r = 0.28
    pts_yz: list[tuple[float, float]] = [
        (-0.5, -0.5),
        (-0.5, 0.5),
        (0.5 - r, 0.5),
    ]
    cy, cz = 0.5 - r, 0.5 - r
    for i in range(1, segs_curve):
        ang = (i / segs_curve) * (math.pi * 0.5)
        pts_yz.append((cy + r * math.sin(ang), cz + r * math.cos(ang)))
    pts_yz.extend([
        (0.5, 0.5 - r),
        (0.5, -0.5),
    ])

    verts = []
    idxs = []
    n = len(pts_yz)

    # Right (+X) and Left (-X) caps using fan from centroid (convex polygon!)
    for x_side, nx in ((0.5, 1.0), (-0.5, -1.0)):
        c_idx = len(verts) // 8
        verts.extend([x_side, 0.0, 0.0, nx, 0.0, 0.0, 0.5, 0.5])
        for y, z in pts_yz:
            verts.extend([x_side, y, z, nx, 0.0, 0.0, z + 0.5, y + 0.5])
        for i in range(n):
            i_next = (i + 1) % n
            if nx > 0:
                idxs.extend([c_idx, c_idx + 1 + i_next, c_idx + 1 + i])
            else:
                idxs.extend([c_idx, c_idx + 1 + i, c_idx + 1 + i_next])

    # Perimeter rim
    for i in range(n):
        y0, z0 = pts_yz[i]
        y1, z1 = pts_yz[(i + 1) % n]
        dy, dz = y1 - y0, z1 - z0
        # Outward normal in YZ
        ny, nz = dz, -dy
        # Verify direction away from origin
        if ny * ((y0 + y1) * 0.5) + nz * ((z0 + z1) * 0.5) < 0:
            ny, nz = -ny, -nz
        inv_l = 1.0 / max(math.sqrt(ny * ny + nz * nz), 1e-6)
        ny, nz = ny * inv_l, nz * inv_l
        base = len(verts) // 8
        verts.extend([
            -0.5, y0, z0, 0.0, ny, nz, 0.0, i / n,
             0.5, y0, z0, 0.0, ny, nz, 1.0, i / n,
             0.5, y1, z1, 0.0, ny, nz, 1.0, (i + 1) / n,
            -0.5, y1, z1, 0.0, ny, nz, 0.0, (i + 1) / n,
        ])
        idxs.extend([base, base + 1, base + 2, base, base + 2, base + 3])

    return Mesh(np.array(verts, dtype=np.float32), np.array(idxs, dtype=np.uint32))


def create_snow_terrain(
    width_x: float = 34.0,
    depth_z: float = 38.0,
    segs_x: int = 80,
    segs_z: int = 80,
) -> Mesh:
    """Rolling snowy outdoor terrain mesh with analytical finite-difference normals.

    Local X spans [0, width_x] (extending away from the house exterior wall at x=0),
    Local Z spans [-depth_z/2, +depth_z/2].
    """

    def height_fn(x: float, z: float) -> float:
        # Smoothly blend from flat near the building wall (x=0..1.2) to rolling snowdrifts
        wall_blend = min(max((x - 0.8) / 3.0, 0.0), 1.0)
        # Carve a slightly packed snowy footpath curving across x ~ 4.8..6.8
        path_center = 5.6 + 0.9 * math.sin(z * 0.22)
        path_depress = -0.11 * math.exp(-((x - path_center) ** 2) / 1.1)
        hills = (
            0.22 * math.sin(x * 0.33 + 0.4) * math.cos(z * 0.27)
            + 0.14 * math.sin(x * 0.75 - z * 0.55)
            + 0.45 * max(0.0, (x - 13.0) / 15.0) ** 1.4 * (0.6 + 0.4 * math.cos(z * 0.21))
        )
        return wall_blend * (hills + path_depress)

    verts = []
    idxs = []
    eps = 0.15
    for iz in range(segs_z + 1):
        vz = iz / segs_z
        z = -depth_z * 0.5 + vz * depth_z
        for ix in range(segs_x + 1):
            ux = ix / segs_x
            x = ux * width_x
            y = height_fn(x, z)
            dh_dx = (height_fn(x + eps, z) - height_fn(max(0.0, x - eps), z)) / (2.0 * eps)
            dh_dz = (height_fn(x, z + eps) - height_fn(x, z - eps)) / (2.0 * eps)
            nx, ny, nz = -dh_dx, 1.0, -dh_dz
            inv_l = 1.0 / math.sqrt(nx * nx + ny * ny + nz * nz)
            # Store normalized [0..1] terrain coords in UV; shader scales for tiling & path mask
            verts.extend([x, y, z, nx * inv_l, ny * inv_l, nz * inv_l, ux, vz])

    row = segs_x + 1
    for iz in range(segs_z):
        for ix in range(segs_x):
            k1 = iz * row + ix
            k2 = k1 + row
            idxs.extend([k1, k2, k1 + 1, k1 + 1, k2, k2 + 1])

    return Mesh(np.array(verts, dtype=np.float32), np.array(idxs, dtype=np.uint32))
