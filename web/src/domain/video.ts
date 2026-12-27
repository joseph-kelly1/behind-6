export function frameForTime(times: number[], fps: number, time: number): number {
  if (times.length > 0) {
    let best = 0
    let bestGap = Math.abs((times[0] ?? 0) - time)
    for (let i = 1; i < times.length; i += 1) {
      const gap = Math.abs((times[i] ?? 0) - time)
      if (gap < bestGap) {
        best = i
        bestGap = gap
      }
    }
    return best
  }
  const rate = fps > 0 ? fps : 30
  return Math.max(0, Math.round(time * rate))
}

export function timeForFrame(times: number[], fps: number, frame: number): number {
  if (times.length > 0) {
    const index = Math.min(Math.max(frame, 0), times.length - 1)
    return times[index] ?? 0
  }
  const rate = fps > 0 ? fps : 30
  return Math.max(0, frame / rate)
}

export function stepTime(times: number[], fps: number, time: number, deltaFrames: number): number {
  const frame = frameForTime(times, fps, time)
  return timeForFrame(times, fps, frame + deltaFrames)
}

export function clampTime(time: number, duration: number): number {
  if (duration <= 0) {
    return Math.max(0, time)
  }
  return Math.min(Math.max(time, 0), duration)
}
