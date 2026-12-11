import { describe, expect, it } from 'vitest'
import { formatDate, formatDuration, formatNumber, formatPercent } from '@/utils/format'

describe('formatDuration', () => {
  it('0 和负数返回 "0秒"', () => {
    expect(formatDuration(0)).toBe('0秒')
    expect(formatDuration(-5)).toBe('0秒')
    expect(formatDuration(NaN)).toBe('0秒')
  })
  it('不足一分钟只显示秒', () => {
    expect(formatDuration(45)).toBe('0分45秒')
  })
  it('一小时内显示 x分y秒', () => {
    expect(formatDuration(90)).toBe('1分30秒')
    expect(formatDuration(60)).toBe('1分0秒')
  })
  it('一小时以上显示 x小时y分', () => {
    expect(formatDuration(3661)).toBe('1小时1分')
    expect(formatDuration(7200)).toBe('2小时0分')
  })
})

describe('formatPercent', () => {
  it('undefined / NaN → "--"', () => {
    expect(formatPercent(undefined)).toBe('--')
    expect(formatPercent(NaN)).toBe('--')
  })
  it('0–1 比例乘 100', () => {
    expect(formatPercent(0.875)).toBe('87.5%')
    expect(formatPercent(1)).toBe('100.0%')
    expect(formatPercent(0)).toBe('0.0%')
  })
  it('大于 1 视为已是百分数', () => {
    expect(formatPercent(87.5)).toBe('87.5%')
  })
  it('支持 digits 参数', () => {
    expect(formatPercent(0.1234, 2)).toBe('12.34%')
    expect(formatPercent(0.1234, 0)).toBe('12%')
  })
})

describe('formatDate', () => {
  it('默认 YYYY-MM-DD HH:mm', () => {
    expect(formatDate('2026-12-11T08:30:05')).toBe('2026-12-11 08:30')
  })
  it('支持自定义占位符', () => {
    expect(formatDate('2026-12-11T08:30:05', 'YYYY/MM/DD ss秒')).toBe('2026/12/11 05秒')
  })
  it('Date 对象输入', () => {
    const d = new Date(2026, 0, 2, 3, 4, 5)
    expect(formatDate(d)).toBe('2026-01-02 03:04')
  })
  it('非法输入返回空串', () => {
    expect(formatDate('not-a-date')).toBe('')
    expect(formatDate(undefined)).toBe('')
    expect(formatDate(null)).toBe('')
    expect(formatDate('')).toBe('')
  })
})

describe('formatNumber', () => {
  it('千分位分隔', () => {
    expect(formatNumber(12345)).toBe('12,345')
    expect(formatNumber(1234567)).toBe('1,234,567')
  })
  it('小数字不加分隔', () => {
    expect(formatNumber(999)).toBe('999')
    expect(formatNumber(0)).toBe('0')
  })
  it('非法输入 → "--"', () => {
    expect(formatNumber(undefined)).toBe('--')
    expect(formatNumber(null)).toBe('--')
    expect(formatNumber(NaN)).toBe('--')
  })
})
