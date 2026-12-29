import { useEffect, useRef, useState, type RefObject } from 'react'

/** Pauses the film when a clip opened from the court reaches its end. */
export function useClip(videoRef: RefObject<HTMLVideoElement | null>, setPlaying: (playing: boolean) => void) {
  const end = useRef<number | null>(null)
  const [started, setStarted] = useState(0)

  function check() {
    const video = videoRef.current
    if (end.current === null || !video || video.seeking || video.currentTime < end.current) return
    end.current = null
    video.pause()
    setPlaying(false)
  }

  // timeupdate fires about four times a second, which overshoots a short clip. Watch every frame too.
  useEffect(() => {
    if (!started) return
    let frame = requestAnimationFrame(function tick() {
      check()
      if (end.current !== null) frame = requestAnimationFrame(tick)
    })
    return () => cancelAnimationFrame(frame)
  }, [started])

  return {
    check,
    start(at: number) {
      end.current = at
      setStarted((value) => value + 1)
    },
    cancel() {
      end.current = null
    },
  }
}
