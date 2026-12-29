import { useState } from 'react'

function parse(text: string): number[] {
  return text.split(',').map((item) => Number(item.trim())).filter((item) => Number.isInteger(item) && item >= 1 && item <= 6)
}

/** Keeps the typed text, so a comma survives until the next number. */
export function SetterSlots({ team, slots, onChange }: { team: string; slots: number[]; onChange: (slots: number[]) => void }) {
  const [text, setText] = useState(slots.join(','))
  const shown = parse(text).join(',') === slots.join(',') ? text : slots.join(',')
  return (
    <label className="field">
      {team} setter slots
      <input
        aria-label={`${team} setter slots`}
        placeholder="1 to 6, separated by commas"
        value={shown}
        onChange={(event) => {
          setText(event.target.value)
          onChange(parse(event.target.value))
        }}
      />
    </label>
  )
}
