/** 时长格式化：60s→"1分0秒"，3600s→"1小时0分"，负数/非法值→"0秒"。 */
export function formatDuration(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds <= 0) return '0秒'
  const total = Math.floor(seconds)
  const hours = Math.floor(total / 3600)
  const minutes = Math.floor((total % 3600) / 60)
  const secs = total % 60
  if (hours > 0) return `${hours}小时${minutes}分`
  return `${minutes}分${secs}秒`
}

/**
 * 百分比格式化。约定输入为 0–1 的比例（如 accuracy=0.875 → "87.5%"）；
 * 若输入已大于 1，视为本身就是百分数（accuracy=87.5 → "87.5%"）。
 * undefined / NaN → "--"。
 */
export function formatPercent(v: number | undefined, digits = 1): string {
  if (typeof v !== 'number' || !Number.isFinite(v)) return '--'
  const ratio = v > 1 ? v / 100 : v
  return `${(ratio * 100).toFixed(digits)}%`
}

const pad = (n: number): string => String(n).padStart(2, '0')

/**
 * 日期格式化，支持占位符 YYYY MM DD HH mm ss。
 * 默认 'YYYY-MM-DD HH:mm'；非法输入返回 ''。
 */
export function formatDate(iso: string | Date | undefined | null, pattern = 'YYYY-MM-DD HH:mm'): string {
  if (iso === undefined || iso === null || iso === '') return ''
  const date = iso instanceof Date ? iso : new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  const map: Record<string, string> = {
    YYYY: String(date.getFullYear()),
    MM: pad(date.getMonth() + 1),
    DD: pad(date.getDate()),
    HH: pad(date.getHours()),
    mm: pad(date.getMinutes()),
    ss: pad(date.getSeconds()),
  }
  return pattern.replace(/YYYY|MM|DD|HH|mm|ss/g, (token) => map[token])
}

/** 数字千分位格式化：12345→"12,345"；undefined/null/NaN→"--"。 */
export function formatNumber(n: number | undefined | null): string {
  if (n === undefined || n === null || !Number.isFinite(n)) return '--'
  return n.toLocaleString('en-US')
}
