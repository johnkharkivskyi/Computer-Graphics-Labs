"""Lightweight glTF 2.0 (.gltf + .bin) 3D model loader for OpenGL 3.3 Core."""

from __future__ import annotations
from dataclasses import dataclass
import json
import os
import numpy as np
from PIL import Image

from engine.primitives import Mesh
from engine.textures import upload_pil_texture


# glTF componentType -> numpy dtype
_COMP_DTYPE = {
    5120: np.int8,
    5121: np.uint8,
    5122: np.int16,
    5123: np.uint16,
    5125: np.uint32,
    5126: np.float32,
}

# glTF accessor type -> number of components
_TYPE_COUNT = {
    "SCALAR": 1,
    "VEC2": 2,
    "VEC3": 3,
    "VEC4": 4,
}


@dataclass
class GLTFPart:
    name: str
    mesh: Mesh
    tex_id: int | None
    alpha_cutout: bool
    translation: tuple[float, float, float]


def _read_accessor(gltf: dict, blobs: list[bytes], acc_idx: int) -> np.ndarray:
    acc = gltf["accessors"][acc_idx]
    bv = gltf["bufferViews"][acc["bufferView"]]
    blob = blobs[bv.get("buffer", 0)]

    dtype = np.dtype(_COMP_DTYPE[acc["componentType"]])
    num_comp = _TYPE_COUNT[acc["type"]]
    count = acc["count"]
    byte_offset = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    byte_stride = bv.get("byteStride", 0)
    elem_bytes = dtype.itemsize * num_comp

    if byte_stride == 0 or byte_stride == elem_bytes:
        arr = np.frombuffer(blob, dtype=dtype, count=count * num_comp, offset=byte_offset)
        return arr.reshape((count, num_comp)) if num_comp > 1 else arr

    # Strided bufferView
    out = np.empty((count, num_comp), dtype=dtype)
    for i in range(count):
        off = byte_offset + i * byte_stride
        out[i] = np.frombuffer(blob, dtype=dtype, count=num_comp, offset=off)
    return out if num_comp > 1 else out[:, 0]


def load_gltf_parts(gltf_path: str) -> dict[str, GLTFPart]:
    """Load all mesh nodes from a glTF 2.0 file into OpenGL VAOs + diffuse textures."""
    base_dir = os.path.dirname(os.path.abspath(gltf_path))
    with open(gltf_path, "r", encoding="utf-8") as f:
        gltf = json.load(f)

    blobs: list[bytes] = []
    for buf in gltf.get("buffers", []):
        uri = buf["uri"]
        with open(os.path.join(base_dir, uri), "rb") as bf:
            blobs.append(bf.read())

    # Cache uploaded textures per glTF material index
    mat_tex_cache: dict[int, tuple[int | None, bool]] = {}
    images = gltf.get("images", [])
    textures = gltf.get("textures", [])
    materials = gltf.get("materials", [])

    for mat_idx, mat in enumerate(materials):
        alpha_cutout = mat.get("alphaMode", "OPAQUE") == "MASK"
        pbr = mat.get("pbrMetallicRoughness", {})
        bct = pbr.get("baseColorTexture")
        tex_id = None
        if bct is not None:
            tex_obj = textures[bct["index"]]
            img_uri = images[tex_obj["source"]]["uri"]
            img_full = os.path.join(base_dir, img_uri)
            if os.path.exists(img_full):
                rgb_img = Image.open(img_full).convert("RGBA")
                # Check if a companion *_alpha_1k.jpg exists (e.g. Poly Haven foliage leaves)
                alpha_candidate = img_full.replace("_diff_", "_alpha_")
                if alpha_cutout and os.path.exists(alpha_candidate):
                    a_img = Image.open(alpha_candidate).convert("L")
                    if a_img.size != rgb_img.size:
                        a_img = a_img.resize(rgb_img.size, Image.Resampling.BILINEAR)
                    rgb_img.putalpha(a_img)
                tex_id = upload_pil_texture(rgb_img, clamp=False)
        mat_tex_cache[mat_idx] = (tex_id, alpha_cutout)

    parts: dict[str, GLTFPart] = {}
    meshes_json = gltf.get("meshes", [])

    for node_idx, node in enumerate(gltf.get("nodes", [])):
        mesh_idx = node.get("mesh")
        if mesh_idx is None:
            continue
        node_name = node.get("name", f"node_{node_idx}")
        tr = node.get("translation", [0.0, 0.0, 0.0])
        translation = (float(tr[0]), float(tr[1]), float(tr[2]))

        m_json = meshes_json[mesh_idx]
        for prim_i, prim in enumerate(m_json.get("primitives", [])):
            attrs = prim["attributes"]
            pos = _read_accessor(gltf, blobs, attrs["POSITION"]).astype(np.float32)
            v_count = len(pos)

            if "NORMAL" in attrs:
                norm = _read_accessor(gltf, blobs, attrs["NORMAL"]).astype(np.float32)
            else:
                norm = np.tile(np.array([[0.0, 1.0, 0.0]], dtype=np.float32), (v_count, 1))

            if "TEXCOORD_0" in attrs:
                uv = _read_accessor(gltf, blobs, attrs["TEXCOORD_0"]).astype(np.float32).copy()
                # glTF UV origin is top-left; flip V to match OpenGL bottom-left upload_pil_texture
                uv[:, 1] = 1.0 - uv[:, 1]
            else:
                uv = np.zeros((v_count, 2), dtype=np.float32)

            if "indices" in prim:
                indices = _read_accessor(gltf, blobs, prim["indices"]).astype(np.uint32)
            else:
                indices = np.arange(v_count, dtype=np.uint32)

            interleaved = np.hstack([pos, norm, uv]).astype(np.float32)
            gl_mesh = Mesh(interleaved.ravel(), indices.ravel())

            mat_i = prim.get("material", 0)
            tex_id, alpha_cutout = mat_tex_cache.get(mat_i, (None, False))

            key = node_name if prim_i == 0 else f"{node_name}_{prim_i}"
            parts[key] = GLTFPart(
                name=key,
                mesh=gl_mesh,
                tex_id=tex_id,
                alpha_cutout=alpha_cutout,
                translation=translation,
            )

    return parts
