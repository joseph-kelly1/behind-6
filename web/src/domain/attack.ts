import type { Contact } from '../schema.ts'

export type PassGrade = '0' | '1' | '2' | '3' | 'ungraded'
export type KillKind = 'floor' | 'block'

export function inFilmOrder(contacts: Contact[]): Contact[] {
  return [...contacts].sort((a, b) => a.time - b.time)
}

/** The opposing block that the attack touched: the linked contact, or else the next one. */
export function blockTouch(contacts: Contact[], attack: Contact): Contact | null {
  if (attack.skill !== 'attack') return null
  const ordered = inFilmOrder(contacts)
  const linked = ordered.find((item) => item.id === attack.nextId)
  const next = linked ?? ordered[ordered.findIndex((item) => item.id === attack.id) + 1]
  return next && next.skill === 'block' && next.team !== attack.team ? next : null
}

export function killKindFor(contacts: Contact[], contact: Contact): KillKind | null {
  if (contact.skill !== 'attack' || contact.outcome !== 'kill') return null
  return blockTouch(contacts, contact) ? 'block' : 'floor'
}

/** Null means no reception led to this attack. */
export function passGradeFor(contacts: Contact[], attack: Contact): PassGrade | null {
  if (attack.skill !== 'attack') return null
  const ordered = inFilmOrder(contacts)
  for (let index = ordered.findIndex((item) => item.id === attack.id) - 1; index >= 0; index -= 1) {
    const item = ordered[index]!
    if (item.team !== attack.team || item.skill === 'attack' || item.skill === 'dig' || item.skill === 'block') return null
    if (item.skill === 'reception') {
      const grade = item.grade.trim()
      return grade === '0' || grade === '1' || grade === '2' || grade === '3' ? grade : 'ungraded'
    }
  }
  return null
}

export function attackTypeOf(contact: Contact): string {
  return contact.type?.trim() || 'unset'
}
