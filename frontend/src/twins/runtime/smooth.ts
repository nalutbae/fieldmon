/**
 * 값 다듬기 — 300ms 마다 오는 스냅샷 값을 60fps 애니메이션으로 바꾸는 도구.
 *
 * 원칙: 측정값을 그대로 물체에 대입하지 않는다. 목표값만 바꾸고 매 프레임 조금씩 따라가게 한다.
 * 그래야 스냅샷 간격(300ms) 계단이 보이지 않고, 값이 튀어도 기계가 순간이동하지 않는다.
 */

/** 지수 감쇠 — tau(초) 동안 차이의 63% 를 좁힌다. 프레임 속도와 무관하게 같은 결과 */
export function damp(current: number, target: number, tau: number, dt: number): number {
  if (tau <= 0) return target
  return target + (current - target) * Math.exp(-dt / tau)
}

/** 범위 변환 (기본: 결과를 out 범위로 자름) */
export function mapRange(v: number, inMin: number, inMax: number, outMin: number, outMax: number, clamp = true): number {
  const k = inMax === inMin ? 0 : (v - inMin) / (inMax - inMin)
  const c = clamp ? Math.min(1, Math.max(0, k)) : k
  return outMin + (outMax - outMin) * c
}

/** 목표값을 부드럽게 따라가는 값 */
export class Smoothed {
  value: number
  target: number
  tau: number
  constructor(initial = 0, tau = 0.25) {
    this.value = initial
    this.target = initial
    this.tau = tau
  }
  set(target: number): this {
    this.target = target
    return this
  }
  step(dt: number): number {
    this.value = damp(this.value, this.target, this.tau, dt)
    return this.value
  }
  /** 첫 값 등 — 보간 없이 바로 맞춘다 */
  snap(v = this.target): number {
    this.value = this.target = v
    return v
  }
}

/**
 * 회전체 — 속도(rad/s)를 받아 각도를 누적한다. 속도가 바뀌면 가감속이 부드럽다.
 * 측정값이 끊기면(stale) 속도 0 을 주어 서서히 멈추게 한다.
 */
export class Spinner {
  angle = 0
  private speed: Smoothed
  constructor(tau = 0.6) {
    this.speed = new Smoothed(0, tau)
  }
  /** @returns 누적 각도 (rad) */
  step(dt: number, targetRadPerSec: number): number {
    this.speed.set(targetRadPerSec)
    this.angle = (this.angle + this.speed.step(dt) * dt) % (Math.PI * 2)
    return this.angle
  }
  get radPerSec(): number {
    return this.speed.value
  }
}

/** 컨베이어·흐름 — 속도(단위/초)를 받아 이동 거리를 누적 (텍스처 오프셋·물체 이동) */
export class Travel {
  distance = 0
  private speed: Smoothed
  constructor(tau = 0.5) {
    this.speed = new Smoothed(0, tau)
  }
  step(dt: number, targetSpeed: number): number {
    this.speed.set(targetSpeed)
    this.distance += this.speed.step(dt) * dt
    return this.distance
  }
}

/** 단조 증가 카운터(생산 수량·사이클)의 증가분 — 늘어난 만큼 이벤트(배출 애니메이션 등)를 만든다 */
export class CounterWatch {
  private last: number | null = null
  /** @returns 이번에 늘어난 양 (첫 호출·감소(리셋)는 0) */
  update(v: number | null): number {
    if (v == null) return 0
    const prev = this.last
    this.last = v
    if (prev == null || v < prev) return 0
    return v - prev
  }
}

/** 0↔1 신호(비트)를 부드러운 0~1 로 — 램프 점등·문 열림 */
export class Fader extends Smoothed {
  constructor(tau = 0.12) {
    super(0, tau)
  }
  stepBool(dt: number, on: boolean): number {
    this.set(on ? 1 : 0)
    return this.step(dt)
  }
}
