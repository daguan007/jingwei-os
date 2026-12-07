/**
 * 登录页「信息经纬」三维场景。
 *
 * 移植自 `素材/校史经纬 · 登录v1.html`：经纬粒子双层网格、锚点脉动、
 * 横纵连线、RK4 流线 + 流动光带/颗粒、指针视差、拖拽旋转与弹簧回弹、
 * 呼吸动画、WebGL 回退与 reduced-motion。配色按阅读主题切换。
 */

import * as THREE from 'three'
import type { ThemeName } from '../theme'

export interface ScenePalette {
  background: number
  palette: number[]
  highlight: number
  linkWarm: number
  linkCool: number
  flowLine: number
  flowParticle: number[]
  /** 浅色主题用普通混合，深色主题用加色混合 */
  additive: boolean
  /** 普通混合下提高线条不透明度，避免浅底上看不见 */
  opacityScale: number
}

export const SCENE_PALETTES: Record<ThemeName, ScenePalette> = {
  dark: {
    background: 0x0a0e16,
    palette: [0xe8dcc8, 0xd4a853, 0x7fa6c9, 0x8a9a8b],
    highlight: 0xf0c674,
    linkWarm: 0xc9a96a,
    linkCool: 0x5b7fa6,
    flowLine: 0xd4b585,
    flowParticle: [0xf0e4cc, 0xe6b96e, 0x8fb8d8],
    additive: true,
    opacityScale: 1,
  },
  light: {
    background: 0xf5f6f9,
    palette: [0x8b95a5, 0x4356d8, 0x0d9488, 0xb6bcc8],
    highlight: 0x4356d8,
    linkWarm: 0x8a94a8,
    linkCool: 0x4356d8,
    flowLine: 0x9aa6b8,
    flowParticle: [0x4356d8, 0x0d9488, 0x8b95a5],
    additive: false,
    opacityScale: 2.2,
  },
  eyeCare: {
    background: 0xe8efe4,
    palette: [0x5f7363, 0x3b7d5a, 0xb07d2a, 0x8fa88f],
    highlight: 0x3b7d5a,
    linkWarm: 0xb07d2a,
    linkCool: 0x3b7d5a,
    flowLine: 0x7f9c84,
    flowParticle: [0x3b7d5a, 0xb07d2a, 0x5f7363],
    additive: false,
    opacityScale: 2.0,
  },
  paper: {
    background: 0xf0e9da,
    palette: [0x8a6a3a, 0x8a5a2b, 0x4f7a68, 0x7a6c56],
    highlight: 0x8a5a2b,
    linkWarm: 0x8a5a2b,
    linkCool: 0x4f7a68,
    flowLine: 0x9c8055,
    flowParticle: [0x8a5a2b, 0x4f7a68, 0x7a6c56],
    additive: false,
    opacityScale: 2.1,
  },
}

const BREATHING = {
  sceneScaleAmp: 0.018,
  sceneScaleSpeed: 0.55,
  lineAlphaAmp: 0.16,
  lineAlphaSpeed: 0.75,
  particleSizeAmp: 0.1,
  particleSizeSpeed: 0.65,
}

type Config = {
  near: { cols: number; rows: number; depthBands: number; depthKeep: number[]; dropRate: number; jitter: number }
  far: { cols: number; rows: number; depthBands: number; depthKeep: number[]; dropRate: number; jitter: number }
  zRange: [number, number]
  farZRange: [number, number]
  linkDist: number
  linkOpacity: number
  maxLinks: number
  maxAnchors: number
  anchorMinDist: number
  flow: {
    lineCount: number
    stepsPerLine: number
    dt: number
    particlesPerLine: number
    zLayers: number[]
    omega: number
    gammaBase: number
    gammaStep: number
    softening: number
    ringRadius: number
    ringK: number
    lineMaxAlpha: number
    flowSpeed: number
    particleSpeedMin: number
    particleSpeedMax: number
  }
}

function makeConfig(isMobile: boolean): Config {
  return isMobile
    ? {
        near: { cols: 12, rows: 8, depthBands: 3, depthKeep: [1, 0.45, 0.3], dropRate: 0.5, jitter: 3.5 },
        far: { cols: 9, rows: 6, depthBands: 2, depthKeep: [1, 0.5], dropRate: 0.55, jitter: 4 },
        zRange: [-15, 10],
        farZRange: [-60, -25],
        linkDist: 30, linkOpacity: 0.48, maxLinks: 600,
        maxAnchors: 6, anchorMinDist: 24,
        flow: {
          lineCount: 18, stepsPerLine: 140, dt: 0.028, particlesPerLine: 5,
          zLayers: [-8, -3, 2, 7], omega: 0.02, gammaBase: 1500, gammaStep: 120,
          softening: 9, ringRadius: 32, ringK: 0.003, lineMaxAlpha: 0.4,
          flowSpeed: 0.22, particleSpeedMin: 0.18, particleSpeedMax: 0.32,
        },
      }
    : {
        near: { cols: 18, rows: 11, depthBands: 4, depthKeep: [1, 0.5, 0.35, 0.25], dropRate: 0.4, jitter: 4 },
        far: { cols: 14, rows: 9, depthBands: 2, depthKeep: [1, 0.45], dropRate: 0.5, jitter: 5 },
        zRange: [-15, 10],
        farZRange: [-60, -25],
        linkDist: 26, linkOpacity: 0.4, maxLinks: 1200,
        maxAnchors: 10, anchorMinDist: 28,
        flow: {
          lineCount: 32, stepsPerLine: 200, dt: 0.03, particlesPerLine: 8,
          zLayers: [-8, -3, 2, 7], omega: 0.02, gammaBase: 1800, gammaStep: 140,
          softening: 9, ringRadius: 32, ringK: 0.003, lineMaxAlpha: 0.42,
          flowSpeed: 0.25, particleSpeedMin: 0.2, particleSpeedMax: 0.42,
        },
      }
}

export interface SceneHandle {
  dispose(): void
  supported: boolean
}

function webglAvailable(): boolean {
  try {
    const canvas = document.createElement('canvas')
    return !!(
      window.WebGLRenderingContext &&
      (canvas.getContext('webgl2') || canvas.getContext('webgl'))
    )
  } catch {
    return false
  }
}

function hash(n: number): number {
  n = (n ^ 61) ^ (n >>> 16)
  n = n + (n << 3)
  n = n ^ (n >>> 4)
  n = n * 0x27d4eb2d
  n = n ^ (n >>> 15)
  return (n >>> 0) / 4294967296
}

export function createLoginScene(
  canvas: HTMLCanvasElement,
  themeName: ThemeName,
): SceneHandle {
  const theme = SCENE_PALETTES[themeName]
  const blending = theme.additive ? THREE.AdditiveBlending : THREE.NormalBlending

  if (!webglAvailable()) {
    return { supported: false, dispose: () => undefined }
  }

  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  const isMobile = window.matchMedia('(max-width: 768px)').matches
  const cfg = makeConfig(isMobile)
  const dpr = () => Math.min(window.devicePixelRatio || 1, 2)

  const renderer = new THREE.WebGLRenderer({
    canvas, antialias: true, alpha: false, powerPreference: 'high-performance',
  })
  renderer.setPixelRatio(dpr())
  renderer.setSize(window.innerWidth, window.innerHeight, false)
  renderer.setClearColor(theme.background, 1)

  const scene = new THREE.Scene()
  const camera = new THREE.PerspectiveCamera(60, window.innerWidth / window.innerHeight, 0.1, 500)
  camera.position.set(0, 0, 60)

  const nearGroup = new THREE.Group()
  const farGroup = new THREE.Group()
  scene.add(nearGroup, farGroup)

  const clock = new THREE.Clock()
  let elapsed = 0

  const rand = (a: number, b: number) => a + Math.random() * (b - a)

  /* ---------- 经纬网格 ---------- */
  function makeLoomGeometry(
    grid: Config['near'], zRange: [number, number], lightOffset: number,
    sizeMin: number, sizeMax: number,
  ): THREE.BufferGeometry {
    const positions: number[] = []
    const colors: number[] = []
    const sizes: number[] = []
    const color = new THREE.Color()
    const X = 160
    const Y = 100
    const stepX = X / Math.max(1, grid.cols - 1)
    const stepY = Y / Math.max(1, grid.rows - 1)
    const depthSpan = zRange[1] - zRange[0]

    for (let c = 0; c < grid.cols; c += 1) {
      for (let r = 0; r < grid.rows; r += 1) {
        if (Math.random() < grid.dropRate) continue
        for (let d = 0; d < grid.depthBands; d += 1) {
          if (d > 0 && Math.random() > (grid.depthKeep[d] ?? 0.5)) continue
          const x = -X / 2 + stepX * c + (Math.random() - 0.5) * grid.jitter
          const y = -Y / 2 + stepY * r + (Math.random() - 0.5) * grid.jitter
          const z = zRange[0] + depthSpan * (d / Math.max(1, grid.depthBands - 1))
            + (Math.random() - 0.5) * grid.jitter
          positions.push(x, y, z)
          color.setHex(theme.palette[(Math.random() * theme.palette.length) | 0])
          color.offsetHSL(0, 0, rand(-0.04, 0.04) + lightOffset)
          colors.push(color.r, color.g, color.b)
          sizes.push(rand(sizeMin, sizeMax))
        }
      }
    }
    const geo = new THREE.BufferGeometry()
    geo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3))
    geo.setAttribute('aColor', new THREE.Float32BufferAttribute(colors, 3))
    geo.setAttribute('aSize', new THREE.Float32BufferAttribute(sizes, 1))
    return geo
  }

  function pickAnchors(positions: Float32Array, count: number): number[] {
    const anchors: number[] = []
    const minD2 = cfg.anchorMinDist * cfg.anchorMinDist
    const candidates = Math.max(0.12, Math.min(0.2, cfg.maxAnchors * 3 / Math.max(1, count)))
    for (let i = 0; i < count && anchors.length < cfg.maxAnchors; i += 1) {
      if (hash(i * 7 + 13) > candidates) continue
      const x = positions[i * 3]
      const y = positions[i * 3 + 1]
      const z = positions[i * 3 + 2]
      let ok = true
      for (let k = 0; k < anchors.length; k += 1) {
        const a = anchors[k]
        const dx = x - positions[a * 3]
        const dy = y - positions[a * 3 + 1]
        const dz = z - positions[a * 3 + 2]
        if (dx * dx + dy * dy + dz * dz < minD2) { ok = false; break }
      }
      if (ok) anchors.push(i)
    }
    return anchors
  }

  const particleMat = new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    blending,
    uniforms: {
      uPixelRatio: { value: dpr() },
      uTime: { value: 0 },
      uHighlightColor: { value: new THREE.Color(theme.highlight) },
      uGlobalPulse: { value: 1 },
    },
    vertexShader: /* glsl */ `
      attribute vec3 aColor;
      attribute float aSize;
      attribute float aHighlight;
      uniform float uPixelRatio;
      uniform float uTime;
      uniform vec3 uHighlightColor;
      uniform float uGlobalPulse;
      varying vec3 vColor;
      varying float vAlpha;
      void main() {
        float localPulse = 1.0 + aHighlight * 0.25 * sin(uTime * 0.9 + position.x * 0.08 + position.y * 0.05)
                         + (1.0 - aHighlight) * 0.04 * sin(uTime * 0.7 + position.x * 0.3);
        vColor = mix(aColor, uHighlightColor, aHighlight * 0.78);
        vAlpha = 0.85 + aHighlight * 0.15;
        vec4 mvPosition = modelViewMatrix * vec4(position, 1.0);
        gl_PointSize = aSize * (1.0 + aHighlight * 1.1) * localPulse * uGlobalPulse * uPixelRatio * (300.0 / -mvPosition.z);
        gl_Position = projectionMatrix * mvPosition;
      }
    `,
    fragmentShader: /* glsl */ `
      varying vec3 vColor;
      varying float vAlpha;
      void main() {
        float d = length(gl_PointCoord - vec2(0.5));
        float alpha = smoothstep(0.5, 0.0, d);
        alpha *= alpha;
        gl_FragColor = vec4(vColor, alpha * vAlpha);
      }
    `,
  })

  const nearGeo = makeLoomGeometry(cfg.near, cfg.zRange, 0, 0.7, 2.1)
  const nearCount = nearGeo.attributes.position.count
  const nearPos = nearGeo.attributes.position.array as Float32Array
  const anchorIndices = pickAnchors(nearPos, nearCount)
  const highlightAttr = new Float32Array(nearCount)
  const anchorFlag = new Uint8Array(nearCount)
  for (const idx of anchorIndices) { highlightAttr[idx] = 1; anchorFlag[idx] = 1 }
  nearGeo.setAttribute('aHighlight', new THREE.BufferAttribute(highlightAttr, 1))
  nearGroup.add(new THREE.Points(nearGeo, particleMat))

  const farGeo = makeLoomGeometry(cfg.far, cfg.farZRange, -0.08, 0.5, 1.4)
  const farCount = farGeo.attributes.position.count
  farGeo.setAttribute('aHighlight', new THREE.BufferAttribute(new Float32Array(farCount), 1))
  farGroup.add(new THREE.Points(farGeo, particleMat))

  /* ---------- 经纬连线 ---------- */
  const linkPositions = new Float32Array(cfg.maxLinks * 6)
  const linkAlphas = new Float32Array(cfg.maxLinks * 2)
  const linkTints = new Float32Array(cfg.maxLinks * 2)
  const linkGeo = new THREE.BufferGeometry()
  linkGeo.setAttribute('position', new THREE.BufferAttribute(linkPositions, 3).setUsage(THREE.DynamicDrawUsage))
  linkGeo.setAttribute('aAlpha', new THREE.BufferAttribute(linkAlphas, 1).setUsage(THREE.DynamicDrawUsage))
  linkGeo.setAttribute('aTint', new THREE.BufferAttribute(linkTints, 1).setUsage(THREE.DynamicDrawUsage))
  linkGeo.setDrawRange(0, 0)

  const linkMat = new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    blending,
    uniforms: {
      uCool: { value: new THREE.Color(theme.linkCool) },
      uWarm: { value: new THREE.Color(theme.linkWarm) },
      uOpacity: { value: cfg.linkOpacity * theme.opacityScale },
    },
    vertexShader: /* glsl */ `
      attribute float aAlpha;
      attribute float aTint;
      varying float vAlpha;
      varying float vTint;
      void main() {
        vAlpha = aAlpha;
        vTint = aTint;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: /* glsl */ `
      uniform vec3 uCool;
      uniform vec3 uWarm;
      uniform float uOpacity;
      varying float vAlpha;
      varying float vTint;
      void main() {
        vec3 col = mix(uCool, uWarm, vTint);
        gl_FragColor = vec4(col, vAlpha * uOpacity);
      }
    `,
  })
  const linkLines = new THREE.LineSegments(linkGeo, linkMat)
  linkLines.frustumCulled = false
  nearGroup.add(linkLines)

  ;(() => {
    const limit = cfg.linkDist * cfg.linkDist
    const anchorLimit = limit * 1.96
    const baseDist = cfg.linkDist
    let idx = 0
    outer:
    for (let i = 0; i < nearCount; i += 1) {
      const ax = nearPos[i * 3]
      const ay = nearPos[i * 3 + 1]
      const az = nearPos[i * 3 + 2]
      const iAnchor = anchorFlag[i] === 1
      for (let j = i + 1; j < nearCount; j += 1) {
        if (idx >= cfg.maxLinks) break outer
        const bx = nearPos[j * 3]
        const by = nearPos[j * 3 + 1]
        const bz = nearPos[j * 3 + 2]
        const dx = ax - bx
        const dy = ay - by
        const dz = az - bz
        const d2 = dx * dx + dy * dy + dz * dz
        const jAnchor = anchorFlag[j] === 1
        const localLimit = (iAnchor || jAnchor) ? anchorLimit : limit
        if (d2 >= localLimit) continue
        const absX = Math.abs(dx)
        const absY = Math.abs(dy)
        const horizontal = absX / (absX + absY + 0.001)
        const vertical = 1 - horizontal
        const alignment = Math.max(horizontal, vertical)
        if (alignment < 0.62 && Math.random() > 0.18) continue
        const dist = Math.sqrt(d2)
        const distFade = dist <= baseDist ? 1 - dist / baseDist : 0.12
        const alpha = distFade * (0.35 + alignment * 0.65)
        const o = idx * 6
        linkPositions[o] = ax
        linkPositions[o + 1] = ay
        linkPositions[o + 2] = az
        linkPositions[o + 3] = bx
        linkPositions[o + 4] = by
        linkPositions[o + 5] = bz
        const tint = horizontal > vertical ? 1 : 0
        linkAlphas[idx * 2] = alpha
        linkAlphas[idx * 2 + 1] = alpha
        linkTints[idx * 2] = tint
        linkTints[idx * 2 + 1] = tint
        idx += 1
      }
    }
    linkGeo.setDrawRange(0, idx * 2)
    linkGeo.attributes.position.needsUpdate = true
    linkGeo.attributes.aAlpha.needsUpdate = true
    linkGeo.attributes.aTint.needsUpdate = true
  })()

  /* ---------- 信息流：RK4 流线 + 流动粒子 ---------- */
  function createFlow() {
    const F = cfg.flow
    const vortices = anchorIndices.map((i, k) => ({
      x: nearPos[i * 3],
      y: nearPos[i * 3 + 1],
      gamma: (k % 2 === 0 ? 1 : -1) * (F.gammaBase + k * F.gammaStep),
      softening: F.softening,
    }))

    function velocityField(x: number, y: number): [number, number] {
      let vx = -y * F.omega
      let vy = x * F.omega
      for (let k = 0; k < vortices.length; k += 1) {
        const v = vortices[k]
        const dx = x - v.x
        const dy = y - v.y
        const r2 = dx * dx + dy * dy + v.softening
        const f = v.gamma / (2 * Math.PI * r2)
        vx += -dy * f
        vy += dx * f
      }
      const r = Math.sqrt(x * x + y * y)
      if (r > 0.5) {
        const radial = -F.ringK * (r - F.ringRadius)
        vx += (x / r) * radial
        vy += (y / r) * radial
      }
      return [vx, vy]
    }

    function traceStreamline(x0: number, y0: number): number[] {
      const pts = [x0, y0]
      let x = x0
      let y = y0
      for (let i = 1; i < F.stepsPerLine; i += 1) {
        const k1 = velocityField(x, y)
        const k2 = velocityField(x + k1[0] * F.dt * 0.5, y + k1[1] * F.dt * 0.5)
        const k3 = velocityField(x + k2[0] * F.dt * 0.5, y + k2[1] * F.dt * 0.5)
        const k4 = velocityField(x + k3[0] * F.dt, y + k3[1] * F.dt)
        x += (k1[0] + 2 * k2[0] + 2 * k3[0] + k4[0]) / 6 * F.dt
        y += (k1[1] + 2 * k2[1] + 2 * k3[1] + k4[1]) / 6 * F.dt
        pts.push(x, y)
        if (Math.abs(x) > 130 || Math.abs(y) > 90) break
      }
      return pts
    }

    const streamlines: { pts: number[]; z: number }[] = []
    for (let i = 0; i < F.lineCount; i += 1) {
      const a = anchorIndices.length
        ? { x: nearPos[anchorIndices[i % anchorIndices.length] * 3], y: nearPos[anchorIndices[i % anchorIndices.length] * 3 + 1] }
        : { x: 0, y: 0 }
      const angle = i * 2.39996323
      const radius = 6 + hash(i * 31 + 7) * 26
      const x0 = a.x + Math.cos(angle) * radius
      const y0 = a.y + Math.sin(angle) * radius
      const z = F.zLayers[i % F.zLayers.length] + (hash(i * 17 + 3) - 0.5) * 2
      const pts = traceStreamline(x0, y0)
      if (pts.length >= 20) streamlines.push({ pts, z })
    }

    const lineVerts: number[] = []
    const lineAlphas: number[] = []
    const lineS: number[] = []
    for (const line of streamlines) {
      const pts = line.pts
      const n = pts.length / 2
      for (let i = 0; i < n - 1; i += 1) {
        const s0 = i / (n - 1)
        const s1 = (i + 1) / (n - 1)
        lineVerts.push(pts[i * 2], pts[i * 2 + 1], line.z)
        lineVerts.push(pts[i * 2 + 2], pts[i * 2 + 3], line.z)
        lineAlphas.push(Math.sin(Math.PI * s0) * F.lineMaxAlpha, Math.sin(Math.PI * s1) * F.lineMaxAlpha)
        lineS.push(s0, s1)
      }
    }

    const lineGeo = new THREE.BufferGeometry()
    lineGeo.setAttribute('position', new THREE.Float32BufferAttribute(lineVerts, 3))
    lineGeo.setAttribute('aAlpha', new THREE.Float32BufferAttribute(lineAlphas, 1))
    lineGeo.setAttribute('aS', new THREE.Float32BufferAttribute(lineS, 1))
    const lineMat = new THREE.ShaderMaterial({
      transparent: true,
      blending,
      depthWrite: false,
      uniforms: {
        uColor: { value: new THREE.Color(theme.flowLine) },
        uTime: { value: 0 },
        uFlowSpeed: { value: F.flowSpeed },
        uOpacity: { value: theme.opacityScale },
      },
      vertexShader: /* glsl */ `
        attribute float aAlpha;
        attribute float aS;
        varying float vAlpha;
        varying float vS;
        void main() {
          vAlpha = aAlpha;
          vS = aS;
          gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
        }
      `,
      fragmentShader: /* glsl */ `
        uniform vec3 uColor;
        uniform float uTime;
        uniform float uFlowSpeed;
        uniform float uOpacity;
        varying float vAlpha;
        varying float vS;
        void main() {
          float flow = fract(vS * 3.0 - uTime * uFlowSpeed);
          float glow = smoothstep(0.0, 0.15, flow) * smoothstep(0.35, 0.15, flow);
          float alpha = vAlpha * (0.55 + glow * 2.8) * uOpacity;
          gl_FragColor = vec4(uColor, min(alpha, 1.0));
        }
      `,
    })
    const lineMesh = new THREE.LineSegments(lineGeo, lineMat)
    lineMesh.frustumCulled = false
    nearGroup.add(lineMesh)

    let particlePoints: THREE.Points | null = null
    let particleMatFlow: THREE.ShaderMaterial | null = null
    let updateParticles: (dt: number) => void = () => undefined

    if (!reduceMotion && streamlines.length > 0) {
      const list: { lineIndex: number; s: number; speed: number; sizeBase: number }[] = []
      for (let li = 0; li < streamlines.length; li += 1) {
        for (let p = 0; p < F.particlesPerLine; p += 1) {
          list.push({
            lineIndex: li,
            s: (p + Math.random() * 0.6) / F.particlesPerLine,
            speed: F.particleSpeedMin + Math.random() * (F.particleSpeedMax - F.particleSpeedMin),
            sizeBase: 0.9 + Math.random() * 0.9,
          })
        }
      }
      const count = list.length
      const posArr = new Float32Array(count * 3)
      const sizeArr = new Float32Array(count)
      const colArr = new Float32Array(count * 3)
      const col = new THREE.Color()
      for (let i = 0; i < count; i += 1) {
        sizeArr[i] = list[i].sizeBase
        col.setHex(theme.flowParticle[i % theme.flowParticle.length])
        colArr[i * 3] = col.r
        colArr[i * 3 + 1] = col.g
        colArr[i * 3 + 2] = col.b
      }
      const pGeo = new THREE.BufferGeometry()
      pGeo.setAttribute('position', new THREE.BufferAttribute(posArr, 3).setUsage(THREE.DynamicDrawUsage))
      pGeo.setAttribute('aSize', new THREE.BufferAttribute(sizeArr, 1))
      pGeo.setAttribute('aColor', new THREE.BufferAttribute(colArr, 3))
      particleMatFlow = new THREE.ShaderMaterial({
        transparent: true,
        blending,
        depthWrite: false,
        uniforms: {
          uPixelRatio: { value: dpr() },
          uTime: { value: 0 },
          uPulse: { value: 1 },
        },
        vertexShader: /* glsl */ `
          attribute float aSize;
          attribute vec3 aColor;
          uniform float uPixelRatio;
          uniform float uTime;
          uniform float uPulse;
          varying vec3 vColor;
          void main() {
            vColor = aColor;
            float local = 1.0 + 0.15 * sin(uTime * 2.0 + position.x * 0.5 + position.y * 0.3);
            vec4 mvPosition = modelViewMatrix * vec4(position, 1.0);
            gl_PointSize = aSize * local * uPulse * uPixelRatio * (300.0 / -mvPosition.z);
            gl_Position = projectionMatrix * mvPosition;
          }
        `,
        fragmentShader: /* glsl */ `
          varying vec3 vColor;
          void main() {
            float d = length(gl_PointCoord - vec2(0.5));
            float alpha = smoothstep(0.5, 0.0, d);
            gl_FragColor = vec4(vColor, alpha * 0.95);
          }
        `,
      })
      particlePoints = new THREE.Points(pGeo, particleMatFlow)
      particlePoints.frustumCulled = false
      nearGroup.add(particlePoints)

      function sampleLine(line: { pts: number[] }, s: number): { x: number; y: number } {
        const pts = line.pts
        const n = pts.length / 2
        const f = s * (n - 1)
        const i = Math.min(Math.floor(f), n - 2)
        const frac = f - i
        return {
          x: pts[i * 2] + (pts[(i + 1) * 2] - pts[i * 2]) * frac,
          y: pts[i * 2 + 1] + (pts[(i + 1) * 2 + 1] - pts[i * 2 + 1]) * frac,
        }
      }
      const posAttr = pGeo.attributes.position as THREE.BufferAttribute
      for (let i = 0; i < count; i += 1) {
        const p = list[i]
        const line = streamlines[p.lineIndex]
        const pos = sampleLine(line, p.s)
        posAttr.setXYZ(i, pos.x, pos.y, line.z)
      }
      posAttr.needsUpdate = true
      updateParticles = (dt: number) => {
        for (let i = 0; i < count; i += 1) {
          const p = list[i]
          p.s += p.speed * dt
          if (p.s > 1) p.s -= 1
          const line = streamlines[p.lineIndex]
          const pos = sampleLine(line, p.s)
          posAttr.setXYZ(i, pos.x, pos.y, line.z)
        }
        posAttr.needsUpdate = true
      }
    }

    return {
      lineMat,
      particlePoints,
      particleMatFlow,
      update(dt: number, t: number) {
        if (reduceMotion) return
        lineMat.uniforms.uTime.value = t
        lineMat.uniforms.uOpacity.value = theme.opacityScale * (1 + Math.sin(t * BREATHING.lineAlphaSpeed) * BREATHING.lineAlphaAmp)
        updateParticles(dt)
        if (particleMatFlow) {
          particleMatFlow.uniforms.uTime.value = t
          particleMatFlow.uniforms.uPulse.value = 1 + Math.sin(t * BREATHING.particleSizeSpeed) * BREATHING.particleSizeAmp
        }
      },
    }
  }

  const flow = createFlow()

  /* ---------- 交互：视差 + 拖拽 + 回弹 ---------- */
  const pointer = { x: 0, y: 0, tx: 0, ty: 0 }
  let isDragging = false
  let dragAccumX = 0
  let dragAccumY = 0
  let dragVelX = 0
  let dragVelY = 0
  let pointerWeight = 1
  let lastPointerX = 0
  let lastPointerY = 0
  const DRAG_SENSITIVITY = 0.0045
  const DRAG_MAX = 0.85
  const SPRING_K = 0.045
  const SPRING_D = 0.86

  function isInteractiveTarget(el: EventTarget | null): boolean {
    const node = el as HTMLElement | null
    return !!(node?.closest && (
      node.closest('form') || node.closest('a') || node.closest('button') || node.closest('input')
    ))
  }
  function onPointerDown(e: PointerEvent) {
    if (isInteractiveTarget(e.target)) return
    isDragging = true
    document.documentElement.classList.add('login-dragging')
    lastPointerX = e.clientX
    lastPointerY = e.clientY
    dragVelX = 0
    dragVelY = 0
  }
  function onPointerMove(e: PointerEvent) {
    pointer.tx = (e.clientX / window.innerWidth) * 2 - 1
    pointer.ty = -((e.clientY / window.innerHeight) * 2 - 1)
    if (!isDragging) return
    dragAccumX += (e.clientX - lastPointerX) * DRAG_SENSITIVITY
    dragAccumY += (e.clientY - lastPointerY) * DRAG_SENSITIVITY
    lastPointerX = e.clientX
    lastPointerY = e.clientY
    dragAccumX = Math.tanh(dragAccumX / DRAG_MAX) * DRAG_MAX
    dragAccumY = Math.tanh(dragAccumY / DRAG_MAX) * DRAG_MAX
  }
  function onPointerUp() {
    if (!isDragging) return
    isDragging = false
    document.documentElement.classList.remove('login-dragging')
    dragVelX = 0
    dragVelY = 0
  }
  window.addEventListener('pointerdown', onPointerDown, { passive: true })
  window.addEventListener('pointermove', onPointerMove, { passive: true })
  window.addEventListener('pointerup', onPointerUp, { passive: true })
  window.addEventListener('pointercancel', onPointerUp, { passive: true })

  function updateSpring(dt: number) {
    if (isDragging) return
    const steps = Math.min(3, Math.max(1, Math.round(dt * 60)))
    for (let s = 0; s < steps; s += 1) {
      dragVelX += (0 - dragAccumX) * SPRING_K
      dragVelY += (0 - dragAccumY) * SPRING_K
      dragVelX *= SPRING_D
      dragVelY *= SPRING_D
      dragAccumX += dragVelX
      dragAccumY += dragVelY
    }
    if (Math.abs(dragAccumX) < 0.0008 && Math.abs(dragVelX) < 0.0008) { dragAccumX = 0; dragVelX = 0 }
    if (Math.abs(dragAccumY) < 0.0008 && Math.abs(dragVelY) < 0.0008) { dragAccumY = 0; dragVelY = 0 }
  }

  let rafId = 0
  let running = false
  function tick() {
    rafId = requestAnimationFrame(tick)
    const dt = Math.min(clock.getDelta(), 0.05)
    elapsed += dt
    pointer.x += (pointer.tx - pointer.x) * 0.06
    pointer.y += (pointer.ty - pointer.y) * 0.06
    updateSpring(dt)
    const targetWeight = isDragging ? 0 : 1
    pointerWeight += (targetWeight - pointerWeight) * 0.12
    const baseRotY = pointer.x * 0.06 * pointerWeight
    const baseRotX = pointer.y * 0.045 * pointerWeight
    nearGroup.rotation.y = baseRotY + dragAccumX
    nearGroup.rotation.x = baseRotX + dragAccumY
    farGroup.rotation.y = (baseRotY + dragAccumX) * 0.35
    farGroup.rotation.x = (baseRotX + dragAccumY) * 0.35
    farGroup.rotation.z += 0.00008
    nearGroup.scale.setScalar(1 + Math.sin(elapsed * BREATHING.sceneScaleSpeed) * BREATHING.sceneScaleAmp)
    particleMat.uniforms.uTime.value = elapsed
    particleMat.uniforms.uGlobalPulse.value = 1 + Math.sin(elapsed * BREATHING.particleSizeSpeed) * BREATHING.particleSizeAmp * 0.5
    linkMat.uniforms.uOpacity.value = cfg.linkOpacity * theme.opacityScale * (0.88 + 0.12 * Math.sin(elapsed * 0.5))
    flow.update(dt, elapsed)
    renderer.render(scene, camera)
  }
  function start() {
    if (running || reduceMotion) return
    running = true
    clock.start()
    rafId = requestAnimationFrame(tick)
  }
  function stop() {
    running = false
    clock.stop()
    cancelAnimationFrame(rafId)
  }
  function onVisibilityChange() {
    if (document.hidden) stop()
    else start()
  }
  document.addEventListener('visibilitychange', onVisibilityChange)

  let resizeTimer = 0
  function onResize() {
    clearTimeout(resizeTimer)
    resizeTimer = window.setTimeout(() => {
      const w = window.innerWidth
      const h = window.innerHeight
      camera.aspect = w / h
      camera.updateProjectionMatrix()
      renderer.setPixelRatio(dpr())
      renderer.setSize(w, h, false)
      particleMat.uniforms.uPixelRatio.value = dpr()
      if (flow.particleMatFlow) flow.particleMatFlow.uniforms.uPixelRatio.value = dpr()
      if (reduceMotion) renderer.render(scene, camera)
    }, 120)
  }
  window.addEventListener('resize', onResize, { passive: true })

  if (reduceMotion) renderer.render(scene, camera)
  else start()

  const disposed = new Set<THREE.Material>()
  return {
    supported: true,
    dispose() {
      stop()
      clearTimeout(resizeTimer)
      window.removeEventListener('pointerdown', onPointerDown)
      window.removeEventListener('pointermove', onPointerMove)
      window.removeEventListener('pointerup', onPointerUp)
      window.removeEventListener('pointercancel', onPointerUp)
      window.removeEventListener('resize', onResize)
      document.removeEventListener('visibilitychange', onVisibilityChange)
      document.documentElement.classList.remove('login-dragging')
      scene.traverse((obj) => {
        const renderable = obj as THREE.Mesh
        if (renderable.geometry) renderable.geometry.dispose()
        const material = renderable.material
        if (material) {
          const materials = Array.isArray(material) ? material : [material]
          for (const item of materials) {
            if (!disposed.has(item)) {
              disposed.add(item)
              item.dispose()
            }
          }
        }
      })
      renderer.dispose()
    },
  }
}
