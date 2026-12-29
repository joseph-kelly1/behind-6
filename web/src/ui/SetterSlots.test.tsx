import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { describe, expect, it } from 'vitest'
import { SetterSlots } from './SetterSlots.tsx'

function Harness() {
  const [slots, setSlots] = useState<number[]>([])
  return (
    <>
      <SetterSlots team="Harbor Club" slots={slots} onChange={setSlots} />
      <output>{JSON.stringify(slots)}</output>
    </>
  )
}

describe('setter slots', () => {
  it('accepts a second slot after a comma', async () => {
    const user = userEvent.setup()
    render(<Harness />)
    await user.type(screen.getByLabelText('Harbor Club setter slots'), '1,4')
    expect(screen.getByLabelText('Harbor Club setter slots')).toHaveValue('1,4')
    expect(screen.getByRole('status')).toHaveTextContent('[1,4]')
  })
})
