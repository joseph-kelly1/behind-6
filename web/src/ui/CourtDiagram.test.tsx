import { fireEvent, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { courtEvents } from '../domain/courtReport.ts'
import { cloneSample } from '../sample.ts'
import { SVG } from '../domain/court.ts'
import { CourtDiagram, type CourtPath } from './CourtDiagram.tsx'

function overlappingPaths(): CourtPath[] {
  const [first] = courtEvents(cloneSample(), { skill: 'attack' })
  if (!first) throw new Error('sample needs an attack path')
  const copy: CourtPath = {
    ...first,
    key: `${first.key}-copy`,
    rally: { ...first.rally, id: `${first.rally.id}-copy` },
    contact: { ...first.contact, id: `${first.contact.id}-copy` },
  }
  return [first, copy]
}

describe('court diagram', () => {
  it('keeps focus on the court when Show rally is chosen from overlapping plays', async () => {
    const paths = overlappingPaths()
    const onShowRally = vi.fn()
    const user = userEvent.setup()
    const { container } = render(
      <CourtDiagram
        near="home"
        paths={paths}
        selectedRallyId={null}
        selectedContactId={null}
        view="team"
        homeName="Harbor"
        awayName="Ridge"
        edit={false}
        drawArea={false}
        area={null}
        describePath={(path) => path.key}
        onOpen={vi.fn()}
        onShowRally={onShowRally}
        onPlace={vi.fn()}
        onArea={vi.fn()}
      />,
    )
    const court = screen.getByRole('group', { name: 'Volleyball court with editable paths' })
    const rect = { left: 0, top: 0, width: SVG.width, height: SVG.height, right: SVG.width, bottom: SVG.height, x: 0, y: 0, toJSON: () => ({}) }
    vi.spyOn(court, 'getBoundingClientRect').mockReturnValue(rect as DOMRect)
    const segment = container.querySelector(`[data-contact="${paths[0]!.contact.id}"] [data-segment]`)!.getAttribute('d')!
    const [x1, y1, x2, y2] = segment.match(/-?[\d.]+/g)!.map(Number)
    fireEvent.click(court, { clientX: (x1! + x2!) / 2, clientY: (y1! + y2!) / 2 })

    const chooser = screen.getByRole('list', { name: 'Matching plays' })
    await user.click(within(chooser).getAllByRole('button', { name: /^Show .* on court/ })[0]!)
    expect(onShowRally).toHaveBeenCalledTimes(1)
    expect(screen.queryByRole('list', { name: 'Matching plays' })).not.toBeInTheDocument()
    expect(court).toHaveFocus()
  })
})
