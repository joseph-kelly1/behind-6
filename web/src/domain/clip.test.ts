import { describe, expect, it } from 'vitest'
import { contactClip } from './clip.ts'

describe('contact clip', () => {
  it('runs from one second before the contact to two seconds after', () => {
    expect(contactClip(10, 60)).toEqual({ start: 9, end: 12 })
  })

  it('stays inside the film', () => {
    expect(contactClip(0.4, 60)).toEqual({ start: 0, end: 2.4 })
    expect(contactClip(59, 60)).toEqual({ start: 58, end: 60 })
    expect(contactClip(59, 0)).toEqual({ start: 58, end: 61 })
  })
})
