import { fireEvent, render, screen } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { cloneSample } from '../sample.ts'
import type { MatchSet } from '../schema.ts'
import { SkillEditor } from './SkillEditor.tsx'

it('unlinks a contact when None is chosen', () => {
  const project = cloneSample()
  const set = project.sets[0]!
  const rally = set.rallies.find((item) => item.contacts.some((contact) => contact.nextId))!
  const contact = rally.contacts.find((item) => item.nextId)!
  const onChange = vi.fn<(next: MatchSet) => void>()
  render(<SkillEditor project={project} set={set} rally={rally} contact={contact} onCourtIds={[]} onChange={onChange} />)
  fireEvent.change(screen.getByLabelText('Linked contact'), { target: { value: '' } })
  const saved = onChange.mock.calls[0]![0].rallies.find((item) => item.id === rally.id)!.contacts.find((item) => item.id === contact.id)!
  expect(saved.nextId).toBeNull()
  expect(saved.linkedId).toBeNull()
})
