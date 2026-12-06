"""GLSL 330 Core shaders and ShadowMap FBO helper."""

from __future__ import annotations
import numpy as np
from OpenGL.GL import (
    GL_CLAMP_TO_BORDER,
    GL_COMPILE_STATUS,
    GL_DEPTH_ATTACHMENT,
    GL_DEPTH_COMPONENT,
    GL_DEPTH_COMPONENT24,
    GL_FALSE,
    GL_FLOAT,
    GL_FRAGMENT_SHADER,
    GL_FRAMEBUFFER,
    GL_FRAMEBUFFER_COMPLETE,
    GL_LINEAR,
    GL_LINK_STATUS,
    GL_NONE,
    GL_TEXTURE_2D,
    GL_TEXTURE_BORDER_COLOR,
    GL_TEXTURE_MAG_FILTER,
    GL_TEXTURE_MIN_FILTER,
    GL_TEXTURE_WRAP_S,
    GL_TEXTURE_WRAP_T,
    GL_TRUE,
    GL_VERTEX_SHADER,
    glAttachShader,
    glBindFramebuffer,
    glBindTexture,
    glCheckFramebufferStatus,
    glCompileShader,
    glCreateProgram,
    glCreateShader,
    glDeleteShader,
    glDrawBuffer,
    glFramebufferTexture2D,
    glGenFramebuffers,
    glGenTextures,
    glGetProgramInfoLog,
    glGetProgramiv,
    glGetShaderInfoLog,
    glGetShaderiv,
    glGetUniformLocation,
    glLinkProgram,
    glReadBuffer,
    glShaderSource,
    glTexImage2D,
    glTexParameterfv,
    glTexParameteri,
    glUniform1f,
    glUniform1i,
    glUniform2f,
    glUniform3f,
    glUniform4f,
    glUniformMatrix4fv,
    glUseProgram,
)


SHADOW_VERT = """
#version 330 core
layout(location = 0) in vec3 a_pos;

uniform mat4 u_model;
uniform mat4 u_lightSpaceMatrix;
uniform vec4 u_swayParams; // (amp, freq, minY, time)

void main() {
    vec4 worldPos = u_model * vec4(a_pos, 1.0);
    if (u_swayParams.x > 0.0001) {
        float hFactor = max(0.0, worldPos.y - u_swayParams.z);
        worldPos.x += sin(u_swayParams.w * u_swayParams.y + worldPos.z * 0.7) * u_swayParams.x * hFactor;
        worldPos.z += cos(u_swayParams.w * u_swayParams.y * 0.8 + worldPos.x * 0.5) * u_swayParams.x * 0.6 * hFactor;
    }
    gl_Position = u_lightSpaceMatrix * worldPos;
}
"""

SHADOW_FRAG = """
#version 330 core
void main() {
    // Hardware depth written automatically
}
"""


MAIN_VERT = """
#version 330 core
layout(location = 0) in vec3 a_pos;
layout(location = 1) in vec3 a_normal;
layout(location = 2) in vec2 a_uv;

uniform mat4 u_model;
uniform mat4 u_view;
uniform mat4 u_proj;
uniform mat4 u_lightSpaceMatrix;
uniform vec4 u_swayParams; // (amp, freq, minY, time)

out vec3 v_worldPos;
out vec3 v_normal;
out vec2 v_uv;
out vec4 v_lightSpacePos;

void main() {
    vec4 worldPos = u_model * vec4(a_pos, 1.0);
    if (u_swayParams.x > 0.0001) {
        float hFactor = max(0.0, worldPos.y - u_swayParams.z);
        worldPos.x += sin(u_swayParams.w * u_swayParams.y + worldPos.z * 0.7) * u_swayParams.x * hFactor;
        worldPos.z += cos(u_swayParams.w * u_swayParams.y * 0.8 + worldPos.x * 0.5) * u_swayParams.x * 0.6 * hFactor;
    }
    v_worldPos = worldPos.xyz;
    mat3 normalMatrix = transpose(inverse(mat3(u_model)));
    v_normal = normalize(normalMatrix * a_normal);
    v_uv = a_uv;
    v_lightSpacePos = u_lightSpaceMatrix * worldPos;
    gl_Position = u_proj * u_view * worldPos;
}
"""

MAIN_FRAG = """
#version 330 core
in vec3 v_worldPos;
in vec3 v_normal;
in vec2 v_uv;
in vec4 v_lightSpacePos;

out vec4 FragColor;

uniform vec3 u_viewPos;

// Material
uniform vec4 u_baseColor;
uniform vec3 u_matParams;     // (ambientStrength, diffuseStrength, specularStrength)
uniform float u_shininess;
uniform vec3 u_emissive;

// Texturing & Multi-texturing
uniform int u_useTexture;
uniform int u_alphaCutout;    // 1=discard fragments with alpha < 0.45 (foliage cutouts)
uniform int u_multiTexMode;   // 0=single, 1=snow+path, 2=glass+frost
uniform vec2 u_uvScale;
uniform vec2 u_uvOffset;
uniform sampler2D u_tex0;
uniform sampler2D u_tex1;

// Shadow Mapping
uniform int u_shadowEnabled;
uniform sampler2D u_shadowMap;

// Directional Light (Key 1: Winter sky / moonlight through window)
uniform int u_dirLightEnabled;
uniform vec3 u_dirLightDir;   // direction FROM surface TO light (normalized)
uniform vec3 u_dirLightColor;

// 5 Point Lights (Ceiling, Desk RGB Mic, Corner Clock, Outdoor Streetlamp, Hallway Lamp)
#define NUM_POINT_LIGHTS 5
uniform int u_pointEnabled[NUM_POINT_LIGHTS];
uniform vec3 u_pointPos[NUM_POINT_LIGHTS];
uniform vec3 u_pointColor[NUM_POINT_LIGHTS];
uniform vec3 u_pointAtten[NUM_POINT_LIGHTS]; // (constant, linear, quadratic)

// Atmospheric Fog
uniform int u_fogEnabled;
uniform vec3 u_fogColor;
uniform float u_fogDensity;

float computeShadow(vec4 lightSpacePos, vec3 N, vec3 L) {
    if (u_shadowEnabled == 0) return 0.0;
    vec3 projCoords = lightSpacePos.xyz / lightSpacePos.w;
    projCoords = projCoords * 0.5 + 0.5;
    if (projCoords.z > 1.0 || projCoords.x < 0.0 || projCoords.x > 1.0 || projCoords.y < 0.0 || projCoords.y > 1.0) {
        return 0.0;
    }
    float bias = max(0.0035 * (1.0 - dot(N, L)), 0.0009);
    float shadow = 0.0;
    vec2 texelSize = 1.0 / vec2(textureSize(u_shadowMap, 0));
    for (int x = -1; x <= 1; ++x) {
        for (int y = -1; y <= 1; ++y) {
            float pcfDepth = texture(u_shadowMap, projCoords.xy + vec2(x, y) * texelSize).r;
            shadow += (projCoords.z - bias > pcfDepth) ? 1.0 : 0.0;
        }
    }
    return shadow / 9.0;
}

void main() {
    vec3 N = normalize(v_normal);
    vec3 V = normalize(u_viewPos - v_worldPos);

    vec2 uv = v_uv * u_uvScale + u_uvOffset;
    vec4 albedo = u_baseColor;

    if (u_useTexture == 1) {
        vec4 t0 = texture(u_tex0, uv);
        if (u_multiTexMode == 1) {
            // Outdoor terrain multi-texturing: blend fresh snow (tex0) with icy stone path (tex1)
            vec4 t1 = texture(u_tex1, uv * 1.6);
            float localX = v_worldPos.x - 2.32;
            float pathCenter = 5.6 + 0.9 * sin(v_worldPos.z * 0.22);
            float distToPath = abs(localX - pathCenter);
            float noiseMod = 0.18 * sin(v_worldPos.z * 3.1) * cos(v_worldPos.x * 2.7);
            float pathMask = 1.0 - smoothstep(0.42, 1.05, distToPath + noiseMod);
            albedo = mix(t0, t1, clamp(pathMask * 0.88, 0.0, 1.0)) * u_baseColor;
        } else if (u_multiTexMode == 2) {
            // Frosted window glass multi-texturing: blend clear blue glass (tex0) with frost crystals (tex1)
            vec4 frost = texture(u_tex1, v_uv * vec2(2.0, 3.0));
            float edgeDist = min(min(v_uv.x, 1.0 - v_uv.x), min(v_uv.y, 1.0 - v_uv.y));
            float frostMask = (1.0 - smoothstep(0.02, 0.24, edgeDist)) * frost.r;
            albedo.rgb = mix(t0.rgb * u_baseColor.rgb, vec3(0.88, 0.95, 1.0), clamp(frostMask * 1.15, 0.0, 0.85));
            albedo.a = clamp(u_baseColor.a + frostMask * 0.48, 0.0, 0.88);
        } else {
            albedo = t0 * u_baseColor;
        }
        if (u_alphaCutout == 1 && albedo.a < 0.45) {
            discard;
        }
    }

    float ambK = u_matParams.x;
    float diffK = u_matParams.y;
    float specK = u_matParams.z;

    // Gentle hemisphere base ambient (warmer indoors, cooler snowy twilight outdoors)
    bool isOutdoor = (v_worldPos.x > 2.32);
    vec3 skyAmb = isOutdoor ? vec3(0.20, 0.26, 0.38) : vec3(0.16, 0.15, 0.17);
    vec3 groundAmb = isOutdoor ? vec3(0.12, 0.15, 0.22) : vec3(0.09, 0.08, 0.09);
    vec3 hemiAmb = mix(groundAmb, skyAmb, N.y * 0.5 + 0.5);
    vec3 result = hemiAmb * ambK * albedo.rgb;

    // 1. Directional Light + PCF Shadow Mapping
    if (u_dirLightEnabled == 1) {
        vec3 L = normalize(u_dirLightDir);
        float diff = max(dot(N, L), 0.0);
        vec3 H = normalize(L + V);
        float spec = pow(max(dot(N, H), 0.0), max(u_shininess, 1.0));
        float shadow = computeShadow(v_lightSpacePos, N, L);

        vec3 dirAmb = 0.12 * u_dirLightColor * ambK * albedo.rgb;
        vec3 dirDiff = diff * diffK * u_dirLightColor * albedo.rgb;
        vec3 dirSpec = spec * specK * u_dirLightColor;
        result += dirAmb + (1.0 - shadow * 0.82) * (dirDiff + dirSpec);
    }

    // 2. Point Lights (Blinn-Phong + attenuation)
    for (int i = 0; i < NUM_POINT_LIGHTS; ++i) {
        if (u_pointEnabled[i] == 0) continue;
        // Prevent outdoor streetlamp (index 3) from bleeding through solid room walls,
        // and keep indoor lamps cozy inside/near window opening
        vec3 toLight = u_pointPos[i] - v_worldPos;
        float dist = length(toLight);
        vec3 L = toLight / max(dist, 0.0001);

        float atten = 1.0 / (
            u_pointAtten[i].x +
            u_pointAtten[i].y * dist +
            u_pointAtten[i].z * (dist * dist)
        );
        if (i == 3 && !isOutdoor) {
            // Outdoor streetlamp only softly tints near the window inside
            atten *= smoothstep(0.5, 2.2, v_worldPos.x) * 0.35;
        }

        float diff = max(dot(N, L), 0.0);
        vec3 H = normalize(L + V);
        float spec = pow(max(dot(N, H), 0.0), max(u_shininess, 1.0));

        vec3 pAmb = 0.07 * u_pointColor[i] * ambK * albedo.rgb;
        vec3 pDiff = diff * diffK * u_pointColor[i] * albedo.rgb;
        vec3 pSpec = spec * specK * u_pointColor[i];
        result += atten * (pAmb + pDiff + pSpec);
    }

    // Self-illumination (monitors, LED clock, RGB microphone, power station LEDs, distant windows)
    result += u_emissive * albedo.rgb;

    // Atmospheric Winter Fog
    if (u_fogEnabled == 1) {
        float camDist = length(u_viewPos - v_worldPos);
        // Stronger misty fog in the snowy exterior, very subtle air perspective indoors
        float effDist = isOutdoor ? max(0.0, camDist - 2.2) : max(0.0, camDist - 4.5) * 0.32;
        float fogFactor = exp(-pow(effDist * u_fogDensity, 2.0));
        fogFactor = clamp(fogFactor, 0.0, 1.0);
        result = mix(u_fogColor, result, fogFactor);
    }

    FragColor = vec4(result, albedo.a);
}
"""


PARTICLE_VERT = """
#version 330 core
layout(location = 0) in vec3 a_quadPos;    // [-0.5..0.5] XY quad
layout(location = 1) in vec4 a_flakeData;  // (worldX, worldY, worldZ, size)
layout(location = 2) in float a_alpha;     // per-particle opacity [0..1]

uniform mat4 u_view;
uniform mat4 u_proj;

out vec2 v_uv;
out float v_alpha;

void main() {
    vec3 camRight = vec3(u_view[0][0], u_view[1][0], u_view[2][0]);
    vec3 camUp    = vec3(u_view[0][1], u_view[1][1], u_view[2][1]);
    float sz = a_flakeData.w;
    vec3 worldPos = a_flakeData.xyz
                  + camRight * (a_quadPos.x * sz)
                  + camUp    * (a_quadPos.y * sz);
    vec4 viewPos = u_view * vec4(worldPos, 1.0);
    v_uv = a_quadPos.xy + 0.5;
    float depthFade = clamp(1.15 - (-viewPos.z) / 28.0, 0.25, 1.0);
    v_alpha = a_alpha * depthFade;
    gl_Position = u_proj * viewPos;
}
"""

PARTICLE_FRAG = """
#version 330 core
in vec2 v_uv;
in float v_alpha;

uniform vec3 u_particleColor;
uniform float u_softness;

out vec4 FragColor;

void main() {
    vec2 d = v_uv - vec2(0.5);
    float r = length(d) * 2.0;
    if (r > 1.0) discard;
    float alpha = pow(1.0 - r, u_softness) * v_alpha;
    FragColor = vec4(u_particleColor, alpha);
}
"""


def _compile_shader(source: str, shader_type: int) -> int:
    shader = glCreateShader(shader_type)
    glShaderSource(shader, source)
    glCompileShader(shader)
    if not glGetShaderiv(shader, GL_COMPILE_STATUS):
        log = glGetShaderInfoLog(shader).decode("utf-8", errors="replace")
        raise RuntimeError(f"Shader compilation failed:\n{log}")
    return shader


class ShaderProgram:
    """Compiled GLSL program with cached uniform locations."""

    def __init__(self, vert_src: str, frag_src: str) -> None:
        vs = _compile_shader(vert_src, GL_VERTEX_SHADER)
        fs = _compile_shader(frag_src, GL_FRAGMENT_SHADER)
        self.program = glCreateProgram()
        glAttachShader(self.program, vs)
        glAttachShader(self.program, fs)
        glLinkProgram(self.program)
        if not glGetProgramiv(self.program, GL_LINK_STATUS):
            log = glGetProgramInfoLog(self.program).decode("utf-8", errors="replace")
            raise RuntimeError(f"Program link failed:\n{log}")
        glDeleteShader(vs)
        glDeleteShader(fs)
        self._locs: dict[str, int] = {}

    def use(self) -> None:
        glUseProgram(self.program)

    def loc(self, name: str) -> int:
        if name not in self._locs:
            self._locs[name] = glGetUniformLocation(self.program, name)
        return self._locs[name]

    def set_int(self, name: str, val: int) -> None:
        l = self.loc(name)
        if l != -1:
            glUniform1i(l, int(val))

    def set_float(self, name: str, val: float) -> None:
        l = self.loc(name)
        if l != -1:
            glUniform1f(l, float(val))

    def set_vec2(self, name: str, x: float, y: float) -> None:
        l = self.loc(name)
        if l != -1:
            glUniform2f(l, float(x), float(y))

    def set_vec3(self, name: str, v: tuple[float, float, float] | np.ndarray) -> None:
        l = self.loc(name)
        if l != -1:
            glUniform3f(l, float(v[0]), float(v[1]), float(v[2]))

    def set_vec4(self, name: str, v: tuple[float, float, float, float] | np.ndarray) -> None:
        l = self.loc(name)
        if l != -1:
            glUniform4f(l, float(v[0]), float(v[1]), float(v[2]), float(v[3]))

    def set_mat4(self, name: str, mat: np.ndarray) -> None:
        l = self.loc(name)
        if l != -1:
            # GL_TRUE transposes NumPy row-major matrix into OpenGL column-major
            glUniformMatrix4fv(l, 1, GL_TRUE, mat)


class ShadowMapFBO:
    """Depth framebuffer object (2048x2048) for real-time Shadow Mapping."""

    def __init__(self, width: int = 2048, height: int = 2048) -> None:
        self.width = width
        self.height = height
        self.fbo = glGenFramebuffers(1)
        self.depth_tex = glGenTextures(1)

        glBindTexture(GL_TEXTURE_2D, self.depth_tex)
        glTexImage2D(
            GL_TEXTURE_2D,
            0,
            GL_DEPTH_COMPONENT24,
            width,
            height,
            0,
            GL_DEPTH_COMPONENT,
            GL_FLOAT,
            None,
        )
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_BORDER)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_BORDER)
        border = np.array([1.0, 1.0, 1.0, 1.0], dtype=np.float32)
        glTexParameterfv(GL_TEXTURE_2D, GL_TEXTURE_BORDER_COLOR, border)

        glBindFramebuffer(GL_FRAMEBUFFER, self.fbo)
        glFramebufferTexture2D(
            GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_TEXTURE_2D, self.depth_tex, 0
        )
        glDrawBuffer(GL_NONE)
        glReadBuffer(GL_NONE)

        status = glCheckFramebufferStatus(GL_FRAMEBUFFER)
        glBindFramebuffer(GL_FRAMEBUFFER, 0)
        if status != GL_FRAMEBUFFER_COMPLETE:
            raise RuntimeError(f"ShadowMap FBO incomplete: {status}")
