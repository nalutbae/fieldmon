// CAD(STEP) → 웹 트윈용 GLB + 노드 대장(CSV)
//
//   node build_glb.mjs --step plant.step --out ../../frontend/src/twins/my-plant/assets/plant.glb
//   node build_glb.mjs --step plant.step --out plant.glb --uv "^Conv_0(01|13)$:40" --drop "^PRINT_0[234]$" --origin 850,75,0
//   node build_glb.mjs --out plant.glb --skip-step          # FreeCAD 단계를 건너뛰고 캐시로 GLB 만 다시 (규칙만 바꿨을 때)
//
// 파이프라인:  STEP ──(FreeCAD 콘솔: step_to_mesh.py)──▶ cad.json + cad.bin ──(gltf-transform)──▶ GLB
//   - 어셈블리 계층·라벨·로컬 배치 보존 → 웹에서 부품을 이름으로 찾아 움직인다
//   - 재질·색은 넣지 않는다 → 런타임에 노드 이름 규칙으로 입힌다
//   - 메시당 삼각형 예산 초과분은 단순화(면 경계 고정 = 틈 없음), 동일 메시 중복 제거, meshopt 압축(+양자화)
//   - 루트 노드 CAD_ROOT 가 mm·Z-up → m·Y-up 변환을 갖는다 (--no-root 면 CAD 좌표 그대로)
//
// 결과물
//   <out>.glb          모델 (three.js GLTFLoader + MeshoptDecoder, fieldmon runtime 의 loadModel 로 바로 읽힘)
//   <out>.nodes.csv    노드 대장 — 이름·three.js 이름·종류·삼각형·CAD 좌표(mm) 바운딩. 장치 대장·바인딩표의 근거
//   <out>.tree.txt     트리 요약 (grep 용)
//
// 옵션
//   --step <file>        입력 STEP                       --out <file.glb>   출력 (기본: STEP 이름.glb)
//   --cache <dir>        메시 덤프 캐시 (기본: tools/twin-cad/.cad-cache/<이름> — 커밋하지 않는다)
//   --skip-step          캐시 사용                        --no-root          좌표 변환 루트 없이
//   --origin x,y,z       CAD 원점 이동 (mm) — 예: 라인 중심을 월드 원점으로
//   --tri-budget N       메시당 최대 삼각형 (기본 12000)   --error E          단순화 허용 오차 (기본 0.004)
//   --uv "정규식:타일mm"  해당 노드 메시에 평면 UV (X/타일, Y/타일) — 벨트 이송 텍스처용. 여러 번 가능
//   --drop "정규식"       해당 노드(와 하위)를 뺀다 — 워크피스·나사 등. 여러 번 가능
// 환경변수: FREECAD_CMD (기본 Windows: C:/Program Files/FreeCAD 1.1/bin/freecadcmd.exe, 그 외: freecadcmd)
import { execFileSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { Document, NodeIO } from '@gltf-transform/core'
import { EXTMeshoptCompression, KHRMeshQuantization } from '@gltf-transform/extensions'
import { dedup, meshopt, prune, simplifyPrimitive } from '@gltf-transform/functions'
import { MeshoptEncoder, MeshoptSimplifier } from 'meshoptimizer'

// ───────── 인자 ─────────
const HERE_DIR = path.dirname(fileURLToPath(import.meta.url))
const argv = process.argv.slice(2)
const opt = { uv: [], drop: [] }
for (let i = 0; i < argv.length; i++) {
  const a = argv[i]
  const next = () => argv[++i]
  if (a === '--step') opt.step = next()
  else if (a === '--out') opt.out = next()
  else if (a === '--cache') opt.cache = next()
  else if (a === '--skip-step') opt.skip = true
  else if (a === '--no-root') opt.noRoot = true
  else if (a === '--origin') opt.origin = next().split(',').map(Number)
  else if (a === '--tri-budget') opt.budget = Number(next())
  else if (a === '--error') opt.error = Number(next())
  else if (a === '--uv') {
    const s = next()
    const k = s.lastIndexOf(':')
    opt.uv.push({ re: new RegExp(s.slice(0, k)), tile: Number(s.slice(k + 1)) })
  } else if (a === '--drop') opt.drop.push(new RegExp(next()))
  else if (a === '-h' || a === '--help') {
    console.log(fs.readFileSync(new URL(import.meta.url), 'utf8').split('\n').filter((l) => l.startsWith('//')).join('\n'))
    process.exit(0)
  } else throw new Error(`알 수 없는 인자: ${a}`)
}
if (!opt.out && !opt.step) throw new Error('--step 또는 --out 이 필요합니다 (--help)')
const OUT = path.resolve(opt.out ?? path.basename(opt.step).replace(/\.(step|stp)$/i, '') + '.glb')
const BASE = OUT.replace(/\.glb$/i, '')
const CACHE = path.resolve(opt.cache ?? path.join(HERE_DIR, '.cad-cache', path.basename(BASE)))
const TRI_BUDGET = opt.budget ?? 12000
const SIMPLIFY_ERROR = opt.error ?? 0.004
const FREECAD = process.env.FREECAD_CMD ?? (process.platform === 'win32' ? 'C:/Program Files/FreeCAD 1.1/bin/freecadcmd.exe' : 'freecadcmd')
const HERE = HERE_DIR

// ───────── 1. STEP → 메시 덤프 (FreeCAD) ─────────
if (!opt.skip) {
  if (!opt.step || !fs.existsSync(opt.step)) throw new Error(`STEP 파일 없음: ${opt.step}`)
  fs.mkdirSync(CACHE, { recursive: true })
  console.log('[1/2] FreeCAD 변환:', path.basename(opt.step), '(큰 어셈블리는 수 분)')
  const t0 = Date.now()
  execFileSync(FREECAD, [path.join(HERE, 'step_to_mesh.py')], {
    env: { ...process.env, CAD_STEP: path.resolve(opt.step), CAD_OUT: CACHE },
    stdio: ['ignore', 'ignore', 'inherit'],
  })
  console.log(`      ${((Date.now() - t0) / 1000).toFixed(0)}s`)
}
if (!fs.existsSync(path.join(CACHE, 'cad.json'))) throw new Error(`메시 덤프 없음: ${CACHE} (--skip-step 없이 먼저 실행)`)

// ───────── 2. 메시 덤프 → GLB ─────────
console.log('[2/2] GLB 생성')
const dump = JSON.parse(fs.readFileSync(path.join(CACHE, 'cad.json'), 'utf8'))
const bin = fs.readFileSync(path.join(CACHE, 'cad.bin'))
await MeshoptEncoder.ready
await MeshoptSimplifier.ready

const doc = new Document()
const buffer = doc.createBuffer()
const scene = doc.createScene('CAD')
const slice = (Type, offset, count) => new Type(bin.buffer.slice(bin.byteOffset + offset, bin.byteOffset + offset + count * Type.BYTES_PER_ELEMENT))

function computeNormals(pos, idx) {
  const n = new Float32Array(pos.length)
  for (let t = 0; t < idx.length; t += 3) {
    const a = idx[t] * 3, b = idx[t + 1] * 3, c = idx[t + 2] * 3
    const ux = pos[b] - pos[a], uy = pos[b + 1] - pos[a + 1], uz = pos[b + 2] - pos[a + 2]
    const vx = pos[c] - pos[a], vy = pos[c + 1] - pos[a + 1], vz = pos[c + 2] - pos[a + 2]
    const nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx
    for (const i of [a, b, c]) {
      n[i] += nx
      n[i + 1] += ny
      n[i + 2] += nz
    }
  }
  for (let i = 0; i < n.length; i += 3) {
    const l = Math.hypot(n[i], n[i + 1], n[i + 2]) || 1
    n[i] /= l
    n[i + 1] /= l
    n[i + 2] /= l
  }
  return n
}

const meshCache = new Map()
let simplified = 0
function buildMesh(mi, name) {
  const uvRule = opt.uv.find((r) => r.re.test(name))
  const key = uvRule ? `${mi}|uv${uvRule.tile}` : mi
  if (meshCache.has(key)) return meshCache.get(key)
  const rec = dump.meshes[mi]
  const pos = slice(Float32Array, rec.pos[0], rec.pos[1] * 3)
  const idx = slice(Uint32Array, rec.idx[0], rec.idx[1] * 3)
  const prim = doc
    .createPrimitive()
    .setAttribute('POSITION', doc.createAccessor().setType('VEC3').setArray(pos).setBuffer(buffer))
    .setAttribute('NORMAL', doc.createAccessor().setType('VEC3').setArray(computeNormals(pos, idx)).setBuffer(buffer))
    .setIndices(doc.createAccessor().setType('SCALAR').setArray(idx).setBuffer(buffer))
  if (uvRule) {
    const uv = new Float32Array((pos.length / 3) * 2)
    for (let i = 0, j = 0; i < pos.length; i += 3, j += 2) {
      uv[j] = pos[i] / uvRule.tile
      uv[j + 1] = pos[i + 1] / uvRule.tile
    }
    prim.setAttribute('TEXCOORD_0', doc.createAccessor().setType('VEC2').setArray(uv).setBuffer(buffer))
  }
  if (rec.idx[1] > TRI_BUDGET) {
    simplifyPrimitive(prim, { simplifier: MeshoptSimplifier, ratio: TRI_BUDGET / rec.idx[1], error: SIMPLIFY_ERROR, lockBorder: true })
    simplified++
  }
  const mesh = doc.createMesh(name).addPrimitive(prim)
  meshCache.set(key, mesh)
  return mesh
}

// 4×4 열 우선 행렬
const mul = (a, b) => {
  const o = new Array(16).fill(0)
  for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++) for (let k = 0; k < 4; k++) o[c * 4 + r] += a[k * 4 + r] * b[c * 4 + k]
  return o
}
const apply = (m, [x, y, z]) => [m[0] * x + m[4] * y + m[8] * z + m[12], m[1] * x + m[5] * y + m[9] * z + m[13], m[2] * x + m[6] * y + m[10] * z + m[14]]
/** three.js GLTFLoader 가 노드 이름에 하는 정리 (PropertyBinding.sanitizeNodeName) */
const threeName = (s) => s.replace(/\s/g, '_').replace(/[[\].:/]/g, '')

const rows = []
const tree = []
const seen = new Map()
let dropped = 0
function buildNode(n, depth, parentPath, parentWorld) {
  if (opt.drop.some((re) => re.test(n.name))) {
    dropped++
    return null
  }
  const node = doc.createNode(n.name).setMatrix(n.matrix)
  node.setExtras({ type: n.type })
  const p = `${parentPath}/${n.name}`
  const world = mul(parentWorld, n.matrix)
  let bb = null
  let tris = 0
  if (n.mesh !== undefined) {
    node.setMesh(buildMesh(n.mesh, n.name))
    const m = dump.meshes[n.mesh]
    tris = m.idx[1]
    const [x0, y0, z0, x1, y1, z1] = m.bbox
    bb = [Infinity, Infinity, Infinity, -Infinity, -Infinity, -Infinity]
    for (const c of [[x0, y0, z0], [x1, y0, z0], [x0, y1, z0], [x1, y1, z0], [x0, y0, z1], [x1, y0, z1], [x0, y1, z1], [x1, y1, z1]]) {
      const w = apply(world, c)
      for (let k = 0; k < 3; k++) {
        bb[k] = Math.min(bb[k], w[k])
        bb[k + 3] = Math.max(bb[k + 3], w[k])
      }
    }
  }
  const row = { depth, name: n.name, three: threeName(n.name), type: n.type, path: p, tris, bb: null }
  rows.push(row)
  tree.push(`${'  '.repeat(depth)}${n.name}${n.mesh !== undefined ? `  tris=${tris}` : `  [${n.type}]`}`)
  seen.set(row.three, (seen.get(row.three) ?? 0) + 1)
  for (const c of n.children ?? []) {
    const r = buildNode(c, depth + 1, p, world)
    if (!r) continue
    node.addChild(r.node)
    row.tris += r.row.tris
    if (r.row.bb) {
      bb ??= [Infinity, Infinity, Infinity, -Infinity, -Infinity, -Infinity]
      for (let k = 0; k < 3; k++) {
        bb[k] = Math.min(bb[k], r.row.bb[k])
        bb[k + 3] = Math.max(bb[k + 3], r.row.bb[k + 3])
      }
    }
  }
  row.bb = bb
  return { node, row }
}
const IDENTITY = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
const built = buildNode(dump.root, 0, '', IDENTITY)
if (!built) throw new Error('루트가 --drop 에 걸렸습니다')
if (opt.noRoot) scene.addChild(built.node)
else {
  // mm·Z-up(CAD) → m·Y-up(three.js): (x, y, z)mm → (x, z, −y)/1000, --origin 만큼 먼저 뺀다
  const [ox, oy, oz] = opt.origin ?? [0, 0, 0]
  const s = 0.001
  const root = doc.createNode('CAD_ROOT').setMatrix([s, 0, 0, 0, 0, 0, -s, 0, 0, s, 0, 0, -ox * s, -oz * s, oy * s, 1])
  root.setExtras({ source: dump.source, unit: 'mm→m', up: 'Z→Y', origin: [ox, oy, oz] })
  root.addChild(built.node)
  scene.addChild(root)
}

await doc.transform(dedup(), prune(), meshopt({ encoder: MeshoptEncoder, level: 'medium' }))
const io = new NodeIO().registerExtensions([EXTMeshoptCompression, KHRMeshQuantization]).registerDependencies({ 'meshopt.encoder': MeshoptEncoder })
fs.mkdirSync(path.dirname(OUT), { recursive: true })
await io.write(OUT, doc)

// ───────── 노드 대장 ─────────
const q = (s) => (/[",\n]/.test(s) ? `"${String(s).replace(/"/g, '""')}"` : s)
const f1 = (v) => (Number.isFinite(v) ? v.toFixed(1) : '')
const csv = ['depth,name,three_name,type,tris,min_x,min_y,min_z,max_x,max_y,max_z,size_x,size_y,size_z,dup_name,path']
for (const r of rows) {
  const b = r.bb ?? [NaN, NaN, NaN, NaN, NaN, NaN]
  csv.push(
    [r.depth, q(r.name), q(r.three), r.type, r.tris, ...b.map(f1), f1(b[3] - b[0]), f1(b[4] - b[1]), f1(b[5] - b[2]), seen.get(r.three) > 1 ? 1 : 0, q(r.path)].join(','),
  )
}
fs.writeFileSync(`${BASE}.nodes.csv`, '\ufeff' + csv.join('\n'), 'utf8')
fs.writeFileSync(`${BASE}.tree.txt`, tree.join('\n'), 'utf8')

let tris = 0
for (const m of doc.getRoot().listMeshes()) for (const pr of m.listPrimitives()) tris += (pr.getIndices()?.getCount() ?? 0) / 3
const dups = [...seen.values()].filter((n) => n > 1).length
const rb = built.row.bb
console.log(
  `완료: ${OUT}\n` +
    `  ${(fs.statSync(OUT).size / 1048576).toFixed(2)} MB · 노드 ${rows.length} · 고유 메시 ${doc.getRoot().listMeshes().length} · ` +
    `삼각형 ${Math.round(tris).toLocaleString()} (원본 ${dump.stats.tris.toLocaleString()}) · 단순화 ${simplified} · 제외 ${dropped}\n` +
    `  전체 크기 (CAD mm) X ${f1(rb[3] - rb[0])} · Y ${f1(rb[4] - rb[1])} · Z ${f1(rb[5] - rb[2])}  — 최소 (${rb.slice(0, 3).map(f1)}) 최대 (${rb.slice(3).map(f1)})\n` +
    `  노드 대장: ${BASE}.nodes.csv · 트리: ${BASE}.tree.txt` +
    (dups ? `\n  주의: three.js 이름이 겹치는 노드 ${dups}종 (dup_name=1) — GLTFLoader 가 _1, _2 를 붙인다. 바인딩할 노드면 CAD 에서 이름을 바꾸세요` : ''),
)
