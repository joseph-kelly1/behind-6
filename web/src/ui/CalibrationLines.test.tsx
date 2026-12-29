import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useRef, useState, type MouseEvent } from 'react'
import { describe, expect, it, vi } from 'vitest'
import { cloneSample } from '../sample.ts'
import type { MatchSet } from '../schema.ts'
import { CalibrationPanel } from './CalibrationPanel.tsx'
import { useCalibration, type CalibrationControl } from './useCalibration.ts'

const video = {
  videoWidth: 1920,
  videoHeight: 1080,
  currentTime: 0,
  getBoundingClientRect: () => ({ left: 0, top: 0, width: 1920, height: 1080 }),
} as unknown as HTMLVideoElement

let control: CalibrationControl

function Harness({ onSave }: { onSave: (set: MatchSet) => void }) {
  const [set, setSet] = useState<MatchSet>({ ...cloneSample().sets[0]!, videoId: 'film' })
  const [corners, setCorners] = useState<Array<[number, number]>>([])
  const [marking, setMarking] = useState(false)
  const videoRef = useRef<HTMLVideoElement | null>(video)
  const change = (next: MatchSet) => {
    setSet(next)
    onSave(next)
  }
  control = useCalibration({
    set, rally: null, contact: null, time: 0, canEdit: true, videoRef, corners, setCorners, marking, setMarking,
    onChange: change, onStatus: () => undefined, onError: () => undefined,
  })
  return <CalibrationPanel control={control} onChange={change} onOpen={() => undefined} />
}

const click = (x: number, y: number) =>
  act(() => control.onVideoClick({ clientX: x, clientY: y } as MouseEvent<HTMLElement>))

describe('marking court lines', () => {
  it('walks through eight clicks, undoes one and saves', async () => {
    const onSave = vi.fn()
    const user = userEvent.setup()
    render(<Harness onSave={onSave} />)
    await user.click(screen.getByRole('button', { name: 'Mark court lines' }))
    expect(screen.getByRole('status')).toHaveTextContent('Click 1 of 8: first point on the left sideline.')
    click(0, 790.3)
    click(5, 5)
    await user.click(screen.getByRole('button', { name: 'Undo last click' }))
    expect(screen.getByRole('status')).toHaveTextContent('Click 2 of 8')
    for (const [x, y] of [[320, 688.7], [1486.7, 650], [1920, 785], [300, 759]] as const) click(x, y)
    expect(screen.getByRole('status')).toHaveTextContent('Click 6 of 8: second point on the near attack line.')
    for (const [x, y] of [[1700, 759], [500, 667], [1400, 667]] as const) click(x, y)

    expect(onSave).toHaveBeenCalledTimes(1)
    expect(onSave.mock.calls[0]![0].calibrations[0].points).toHaveLength(4)
    expect(screen.getByRole('button', { name: 'Mark court lines again' })).toBeEnabled()
    expect(screen.queryByRole('button', { name: 'Adjust corners' })).toBeNull()
  })

  it('cancels without saving', async () => {
    const onSave = vi.fn()
    const user = userEvent.setup()
    render(<Harness onSave={onSave} />)
    await user.click(screen.getByRole('button', { name: 'Mark court lines' }))
    click(0, 790)
    await user.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(screen.getByRole('button', { name: 'Mark court lines' })).toBeEnabled()
    expect(onSave).not.toHaveBeenCalled()
  })
})
