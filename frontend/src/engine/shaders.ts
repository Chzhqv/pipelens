/** The shaders. Colours are plain sRGB numbers in and out, so they match the CSS tokens exactly. */

const STATE = /* glsl */ `
  uniform sampler2D uState;
  vec4 stateOf(float index) {
    int width = textureSize(uState, 0).x;
    int i = int(index);
    return texelFetch(uState, ivec2(i % width, i / width), 0);
  }
`

/** Farther things are fainter: without it a 3D cloud looks flat. */
const DEPTH = /* glsl */ `
  uniform vec2 uDepth;
  float nearness(float distance) { return 1.0 - smoothstep(uDepth.x, uDepth.y, distance) * 0.62; }
`

/** State of a node: r = energy of a signal, g = visibility, b = 1 selected, 0.5 hovered. */
export const nodeVertex = /* glsl */ `
  attribute float aSize; attribute float aIndex; attribute vec3 aTint;
  uniform float uScale; uniform float uMargin;
  varying vec3 vTint; varying vec4 vState; varying float vNear; varying float vPixels;
  ${STATE} ${DEPTH}
  void main() {
    vState = stateOf(aIndex);
    vTint = aTint;
    vec4 view = modelViewMatrix * vec4(position, 1.0);
    // What is not looked at shrinks to a speck, so it never covers what is.
    float seen = max(vState.g, vState.r);
    float size = aSize * mix(0.3, 1.0, smoothstep(0.05, 0.6, seen)) * (1.0 + vState.r * 0.42 + vState.b * 0.18);
    vNear = nearness(-view.z);
    vPixels = max(size * uScale / -view.z, 0.9);
    gl_PointSize = vState.g < 0.004 ? 0.0 : 2.0 * uMargin * vPixels;
    gl_Position = projectionMatrix * view;
    // Faint points stand behind all bright ones: in front of them they would look like holes.
    float faint = 1.0 - smoothstep(0.2, 0.5, seen);
    gl_Position.z = gl_Position.w - (gl_Position.w - gl_Position.z) * mix(1.0, 0.05, faint);
  }
`

export const bodyFragment = /* glsl */ `
  uniform vec3 uSignal; uniform vec3 uGround;
  varying vec3 vTint; varying vec4 vState; varying float vNear; varying float vPixels;
  void main() {
    vec2 p = gl_PointCoord * 2.0 - 1.0;
    float r = length(p);
    float edge = 1.4 / max(vPixels, 1.4);
    float cover = 1.0 - smoothstep(1.0 - edge, 1.0, r);
    if (cover < 0.02) discard;
    float bulge = sqrt(max(0.0, 1.0 - r * r));
    float light = 0.5 + 0.5 * dot(normalize(vec3(p.x, -p.y, bulge)), normalize(vec3(-0.45, 0.65, 0.62)));
    vec3 calm = mix(vTint, vec3(dot(vTint, vec3(0.3, 0.59, 0.11))), 0.3);
    vec3 color = calm * (0.46 + 0.66 * light);
    color = mix(color, uSignal * (0.72 + 0.42 * light), smoothstep(0.0, 0.75, vState.r));
    color = mix(color, vec3(0.97), smoothstep(0.78, 1.0, vState.r) * 0.5);
    float seen = clamp(max(vState.g * vNear, 0.16) + vState.r, 0.0, 1.0);
    // Faint bodies mix into the ground, which keeps the depth order right; the faintest also let links shine through.
    gl_FragColor = vec4(mix(uGround, color, seen), cover * smoothstep(0.0, 0.5, seen));
  }
`

/** Around the body: a soft glow while a signal is there, and the selection ring. */
export const haloFragment = /* glsl */ `
  uniform vec3 uSignal; uniform float uMargin;
  varying vec3 vTint; varying vec4 vState; varying float vNear; varying float vPixels;
  void main() {
    float r = length(gl_PointCoord * 2.0 - 1.0) * uMargin;
    float fade = 1.0 - smoothstep(uMargin * 0.55, uMargin, r);
    float glow = exp(-max(r - 0.7, 0.0) * 1.35) * vState.r * 0.62 * fade;
    float thick = 0.85 / max(vPixels, 1.0);
    float ring = smoothstep(thick * 1.6, thick * 0.5, abs(r - 1.42)) * smoothstep(0.3, 0.6, vState.b) * (0.35 + 0.65 * step(0.9, vState.b));
    vec3 color = uSignal * glow + vec3(0.8) * ring;
    if (color.r < 0.004) discard;
    gl_FragColor = vec4(color, 1.0);
  }
`

/** State of a link: r = visibility, g = heat left by a signal. aAlong runs from 0 at the caller to 1 at the callee. */
export const linkVertex = /* glsl */ `
  attribute float aAlong; attribute float aIndex; attribute vec3 aTint;
  varying vec3 vTint; varying float vAlong; varying vec2 vLink; varying float vNear;
  ${STATE} ${DEPTH}
  void main() {
    vec4 state = stateOf(aIndex);
    vLink = state.rg; vTint = aTint; vAlong = aAlong;
    vec4 view = modelViewMatrix * vec4(position, 1.0);
    vNear = nearness(-view.z);
    gl_Position = projectionMatrix * view;
  }
`

export const linkFragment = /* glsl */ `
  uniform vec3 uSignal;
  varying vec3 vTint; varying float vAlong; varying vec2 vLink; varying float vNear;
  void main() {
    // Brighter at the caller, fading to the callee: the direction shows without an arrow head.
    float run = 0.34 + 0.66 * pow(1.0 - vAlong, 1.4);
    float alpha = vLink.r * run * vNear + vLink.g * 0.55;
    if (alpha < 0.004) discard;
    gl_FragColor = vec4(mix(vTint, uSignal, clamp(vLink.g * 1.6, 0.0, 1.0)), alpha);
  }
`

export const pulseVertex = /* glsl */ `
  attribute float aSize; attribute float aAlpha; attribute vec3 aTint;
  uniform float uScale;
  varying float vAlpha; varying vec3 vTint;
  void main() {
    vec4 view = modelViewMatrix * vec4(position, 1.0);
    vAlpha = aAlpha; vTint = aTint;
    gl_PointSize = max(2.0 * aSize * uScale / -view.z, aAlpha > 0.5 ? 5.0 : 2.0);
    gl_Position = projectionMatrix * view;
  }
`

export const pulseFragment = /* glsl */ `
  varying float vAlpha; varying vec3 vTint;
  void main() {
    float r = length(gl_PointCoord * 2.0 - 1.0);
    if (r > 1.0) discard;
    float core = smoothstep(0.42, 0.0, r);
    float glow = pow(1.0 - r, 2.2);
    gl_FragColor = vec4((vTint * glow * 0.7 + vec3(1.0, 0.96, 0.88) * core * 0.85) * vAlpha, 1.0);
  }
`

/** The see-through shell of a part: clear in the middle, a thin rim, warmer while signals are inside. */
export const shellVertex = /* glsl */ `
  attribute vec3 aTint; attribute vec2 aShell;
  varying vec3 vTint; varying vec2 vShell; varying vec3 vNormal; varying vec3 vView; varying float vNear;
  ${DEPTH}
  void main() {
    // One that cannot be seen has no size, and costs nothing.
    vec4 view = modelViewMatrix * instanceMatrix * vec4(position * step(0.001, aShell.x + aShell.y), 1.0);
    vTint = aTint; vShell = aShell;
    vNormal = normalize(mat3(modelViewMatrix) * mat3(instanceMatrix) * normal);
    vView = normalize(-view.xyz);
    vNear = nearness(-view.z);
    gl_Position = projectionMatrix * view;
  }
`

export const shellFragment = /* glsl */ `
  uniform vec3 uSignal;
  varying vec3 vTint; varying vec2 vShell; varying vec3 vNormal; varying vec3 vView; varying float vNear;
  void main() {
    float facing = abs(dot(normalize(vNormal), normalize(vView)));
    float rim = pow(1.0 - facing, 3.2);
    float alpha = (0.018 + rim * 0.3) * vShell.x * vNear + (0.02 + rim * 0.34) * vShell.y;
    gl_FragColor = vec4(mix(vTint, uSignal, clamp(vShell.y * 1.2, 0.0, 0.8)), alpha);
  }
`
