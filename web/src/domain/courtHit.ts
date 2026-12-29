export type SvgPoint = { x: number; y: number }

export type HitPath = {
  rallyId: string
  contactId: string
  start: SvgPoint
  via?: SvgPoint | null
  end: SvgPoint | null
}

export function distanceToSegment(point: SvgPoint, start: SvgPoint, end: SvgPoint): number {
  const dx = end.x - start.x
  const dy = end.y - start.y
  const lengthSq = dx * dx + dy * dy
  if (lengthSq === 0) {
    return Math.hypot(point.x - start.x, point.y - start.y)
  }
  const t = Math.max(0, Math.min(1, ((point.x - start.x) * dx + (point.y - start.y) * dy) / lengthSq))
  return Math.hypot(point.x - (start.x + t * dx), point.y - (start.y + t * dy))
}

export function pathsNearPoint(paths: HitPath[], point: SvgPoint, radius = 12): HitPath[] {
  return paths
    .map((path) => {
      const distance = !path.end
        ? Math.hypot(point.x - path.start.x, point.y - path.start.y)
        : path.via
          ? Math.min(distanceToSegment(point, path.start, path.via), distanceToSegment(point, path.via, path.end))
          : distanceToSegment(point, path.start, path.end)
      return { path, distance }
    })
    .filter((item) => item.distance <= radius)
    .sort((a, b) => a.distance - b.distance || a.path.contactId.localeCompare(b.path.contactId))
    .map((item) => item.path)
}
