export function sizeLabel(bytes: number | null): string {
  if (bytes === null) return 'missing'
  if (bytes >= 1024 ** 3) return `${(bytes / 1024 ** 3).toFixed(1)} GB`
  if (bytes >= 1024 ** 2) return `${(bytes / 1024 ** 2).toFixed(1)} MB`
  if (bytes === 0) return '0 KB'
  return `${Math.max(1, Math.round(bytes / 1024))} KB`
}
