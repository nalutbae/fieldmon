# STEP → 메시 덤프 (FreeCAD 콘솔 전용). build_glb.mjs 가 호출한다.
#   실행: freecadcmd step_to_mesh.py      (환경변수로 입력·출력 지정)
#   CAD_STEP  입력 STEP (AP203/AP214/AP242, 어셈블리 트리 포함 권장)
#   CAD_OUT   출력 폴더 → cad.json (노드 계층·라벨·로컬 배치·메시 참조) + cad.bin (Float32 위치 + Uint32 인덱스)
#   CAD_TOL_REL (0.003)  선형 편차 = 부품 바운딩 대각선 × 이 값, CAD_TOL_MIN (0.1) ~ CAD_TOL_MAX (1.0) mm 로 자름
#   CAD_ANG     (0.45)   각도 편차 (rad, 약 26°) — 업체 부품의 나사산·각인이 삼각형 수백만 개로 폭증하는 것을 막는다
#
# 원칙 (실제 프로젝트 경험)
# - 어셈블리 계층과 라벨(STEP 인스턴스/제품 이름)을 그대로 보존한다 → 웹에서 부품을 이름으로 찾아 움직인다.
# - 메시는 '부품 로컬 좌표'로 만들고 배치(Placement)는 노드 행렬로 따로 둔다 → 실린더 로드 등을 개별로 움직일 수 있다.
# - B-rep 면(Face)마다 따로 삼각분할 → 면 사이 꼭짓점을 공유하지 않아 모서리가 날카롭게 유지된다.
# - 헤드리스 Import 는 STEP 색을 잃는다 → 색은 웹에서 노드 이름 규칙으로 입힌다.
# - occt-import-js 같은 WASM 변환기는 큰 어셈블리 STEP 에서 빈 메시를 내는 경우가 있었다 → FreeCAD 를 쓴다.
import os, sys, json, struct, time
import FreeCAD as App
import Import
import MeshPart

step = os.environ['CAD_STEP']
outdir = os.environ['CAD_OUT']
TOL_REL = float(os.environ.get('CAD_TOL_REL', '0.003'))
TOL_MIN = float(os.environ.get('CAD_TOL_MIN', '0.1'))
TOL_MAX = float(os.environ.get('CAD_TOL_MAX', '1.0'))
ANG = float(os.environ.get('CAD_ANG', '0.45'))
os.makedirs(outdir, exist_ok=True)

log = lambda *a: print(*a, file=sys.stderr, flush=True)
t0 = time.time()
doc = App.newDocument('assy')
Import.insert(step, doc.Name)
log('import', round(time.time() - t0, 1), 's', len(doc.Objects), 'objects')

KINDS = ('App::Part', 'Part::Feature', 'App::Link')
roots = [o for o in doc.Objects if not o.InList and (o.TypeId in KINDS or o.TypeId.startswith('Part::'))]
if not roots:
    sys.exit('STEP 에 형상이 없습니다')

binf = open(os.path.join(outdir, 'cad.bin'), 'wb')
offset = 0
meshes = []
stats = {'tris': 0, 'verts': 0, 'faces': 0, 'flipped': 0, 'nodes': 0}


def mat16(pl):
    m = pl.toMatrix()
    # glTF: 열 우선(column-major)
    return [m.A11, m.A21, m.A31, m.A41, m.A12, m.A22, m.A32, m.A42,
            m.A13, m.A23, m.A33, m.A43, m.A14, m.A24, m.A34, m.A44]


def tessellate(obj):
    global offset
    s = obj.Shape.copy()
    s.Placement = App.Placement()
    bb = s.BoundBox
    tol = min(max(bb.DiagonalLength * TOL_REL, TOL_MIN), TOL_MAX)
    pts_all, tris_all = [], []
    for f in s.Faces:
        try:
            m = MeshPart.meshFromShape(Shape=f, LinearDeflection=tol, AngularDeflection=ANG, Relative=False)
            pts, tris = m.Topology
        except Exception:
            continue
        if not tris:
            continue
        # 면 방향: 면 중앙에 가장 가까운 삼각형의 기하 법선과 면 법선을 비교해 뒤집힘 보정
        try:
            u0, u1, v0, v1 = f.ParameterRange
            pm = f.valueAt((u0 + u1) / 2, (v0 + v1) / 2)
            best, bi = None, 0
            for i, (a, b, c) in enumerate(tris):
                cx = (pts[a].x + pts[b].x + pts[c].x) / 3 - pm.x
                cy = (pts[a].y + pts[b].y + pts[c].y) / 3 - pm.y
                cz = (pts[a].z + pts[b].z + pts[c].z) / 3 - pm.z
                d = cx * cx + cy * cy + cz * cz
                if best is None or d < best:
                    best, bi = d, i
            a, b, c = tris[bi]
            tn = (pts[b] - pts[a]).cross(pts[c] - pts[a])
            cen = (pts[a] + pts[b] + pts[c]) * (1.0 / 3.0)
            uv = f.Surface.parameter(cen)
            fn = f.normalAt(uv[0], uv[1])
            if tn.Length > 1e-12 and tn.dot(fn) < 0:
                tris = [(a, c, b) for (a, b, c) in tris]
                stats['flipped'] += 1
        except Exception:
            pass
        base = len(pts_all)
        pts_all.extend(pts)
        tris_all.extend((a + base, b + base, c + base) for (a, b, c) in tris)
        stats['faces'] += 1
    if not tris_all:
        return None
    pos = struct.pack('<%df' % (len(pts_all) * 3), *[c for p in pts_all for c in (p.x, p.y, p.z)])
    idx = struct.pack('<%dI' % (len(tris_all) * 3), *[i for t in tris_all for i in t])
    rec = {'pos': [offset, len(pts_all)], 'idx': [offset + len(pos), len(tris_all)],
           'bbox': [bb.XMin, bb.YMin, bb.ZMin, bb.XMax, bb.YMax, bb.ZMax], 'tol': round(tol, 3)}
    binf.write(pos)
    binf.write(idx)
    offset += len(pos) + len(idx)
    stats['tris'] += len(tris_all)
    stats['verts'] += len(pts_all)
    meshes.append(rec)
    return len(meshes) - 1


def walk(o):
    stats['nodes'] += 1
    node = {'name': o.Label, 'type': o.TypeId, 'matrix': mat16(o.Placement)}
    if o.TypeId == 'App::Part':
        node['children'] = [walk(c) for c in o.Group if c.TypeId in KINDS or c.TypeId.startswith('Part::')]
    elif o.TypeId == 'App::Link':
        node['children'] = [walk(o.LinkedObject)] if o.LinkedObject else []
    elif hasattr(o, 'Shape') and not o.Shape.isNull():
        mi = tessellate(o)
        if mi is not None:
            node['mesh'] = mi
    return node


if len(roots) == 1:
    tree = walk(roots[0])
else:  # 어셈블리가 아닌 STEP (부품 여러 개) — 가상의 루트로 묶는다
    tree = {'name': os.path.splitext(os.path.basename(step))[0], 'type': 'App::Part',
            'matrix': mat16(App.Placement()), 'children': [walk(r) for r in roots]}
binf.close()
with open(os.path.join(outdir, 'cad.json'), 'w', encoding='utf-8') as f:
    json.dump({'source': os.path.basename(step), 'unit': 'mm', 'up': 'Z', 'root': tree, 'meshes': meshes, 'stats': stats},
              f, ensure_ascii=False)
log('done', round(time.time() - t0, 1), 's', json.dumps(stats))
