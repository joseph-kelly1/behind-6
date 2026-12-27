import type { Contact, MatchSet, Project, Rally, Side, Skill } from './schema.ts'

function player(id: string, name: string, number: string) {
  return { id, name, number }
}

function contact(
  id: string,
  time: number,
  team: Side,
  playerId: string | null,
  skill: Skill,
  outcome: string,
  origin: { x: number; y: number } | null,
  end: { x: number; y: number } | null,
  nextId: string | null = null,
  phase = '',
  grade = '',
): Contact {
  return { id, time, team, playerId, skill, outcome, grade, phase, origin, end, nextId }
}

function rally(id: string, start: number, end: number, winner: Rally['winner'], contacts: Contact[]): Rally {
  return { id, start, end, winner, confirmed: true, contacts }
}

const homeLineup = ['h4', 'h2', 'h3', 'h1', 'h6', 'h5']
const awayLineup = ['a2', 'a3', 'a1', 'a4', 'a6', 'a5']

const set1Rallies: Rally[] = [
  rally('r1', 2.0, 6.4, 'home', [
    contact('c1a', 2.1, 'home', 'h4', 'serve', 'play', { x: 4.4, y: -0.8 }, { x: 5.1, y: 16.2 }),
    contact('c1b', 3.0, 'away', 'a5', 'reception', 'play', { x: 5.1, y: 16.2 }, { x: 4.6, y: 13.4 }, null, '', '2'),
    contact('c1c', 3.8, 'away', 'a1', 'set', 'play', { x: 4.6, y: 13.4 }, { x: 2.2, y: 12.1 }),
    contact('c1d', 4.6, 'away', 'a2', 'attack', 'error', { x: 2.2, y: 12.1 }, { x: -0.6, y: 4.8 }, null, 'reception'),
  ]),
  rally('r2', 8.0, 10.1, 'home', [
    contact('c2a', 8.1, 'home', 'h4', 'serve', 'ace', { x: 4.8, y: -0.6 }, { x: 7.4, y: 17.3 }),
  ]),
  rally('r3', 12.0, 16.5, 'away', [
    contact('c3a', 12.1, 'home', 'h4', 'serve', 'play', { x: 3.9, y: -0.7 }, { x: 2.8, y: 15.8 }),
    contact('c3b', 13.0, 'away', 'a6', 'reception', 'play', { x: 2.8, y: 15.8 }, { x: 4.4, y: 13.0 }, null, '', '3'),
    contact('c3c', 13.7, 'away', 'a1', 'set', 'play', { x: 4.4, y: 13.0 }, { x: 7.1, y: 11.6 }),
    contact('c3d', 14.6, 'away', 'a3', 'attack', 'kill', { x: 7.1, y: 11.6 }, { x: 1.4, y: 3.2 }, null, 'reception'),
  ]),
  rally('r4', 18.2, 22.0, 'away', [
    contact('c4a', 18.3, 'away', 'a2', 'serve', 'play', { x: 4.2, y: 18.7 }, { x: 6.0, y: 2.1 }),
    contact('c4b', 19.1, 'home', 'h5', 'reception', 'play', { x: 6.0, y: 2.1 }, { x: 4.5, y: 4.4 }, null, '', '2'),
    contact('c4c', 19.8, 'home', 'h1', 'set', 'play', { x: 4.5, y: 4.4 }, { x: 7.4, y: 5.6 }),
    contact('c4d', 20.6, 'home', 'h3', 'attack', 'error', { x: 7.4, y: 5.6 }, { x: 6.8, y: 10.2 }, 'c4e', 'reception'),
    contact('c4e', 20.9, 'away', 'a4', 'block', 'kill', { x: 6.8, y: 10.2 }, { x: 7.2, y: 4.1 }),
  ]),
  rally('r5', 24.0, 29.6, 'home', [
    contact('c5a', 24.1, 'away', 'a2', 'serve', 'play', { x: 5.0, y: 18.6 }, { x: 3.3, y: 2.4 }),
    contact('c5b', 24.9, 'home', 'h6', 'reception', 'play', { x: 3.3, y: 2.4 }, { x: 4.8, y: 4.8 }, null, '', '3'),
    contact('c5c', 25.6, 'home', 'h1', 'set', 'play', { x: 4.8, y: 4.8 }, { x: 1.8, y: 6.2 }),
    contact('c5d', 26.4, 'home', 'h2', 'attack', 'play', { x: 1.8, y: 6.2 }, { x: 6.4, y: 14.8 }, 'c5e', 'reception'),
    contact('c5e', 27.1, 'away', 'a6', 'dig', 'dig', { x: 6.4, y: 14.8 }, { x: 4.9, y: 13.2 }),
    contact('c5f', 27.8, 'away', 'a1', 'set', 'play', { x: 4.9, y: 13.2 }, { x: 2.0, y: 12.0 }),
    contact('c5g', 28.6, 'away', 'a2', 'attack', 'error', { x: 2.0, y: 12.0 }, { x: 9.6, y: 5.4 }, null, 'transition'),
  ]),
  rally('r6', 31.0, 38.2, 'away', [
    contact('c6a', 31.1, 'home', 'h2', 'serve', 'play', { x: 4.0, y: -0.5 }, { x: 6.6, y: 16.0 }),
    contact('c6b', 32.0, 'away', 'a5', 'reception', 'play', { x: 6.6, y: 16.0 }, { x: 4.2, y: 13.5 }, null, '', '1'),
    contact('c6c', 33.1, 'away', 'a1', 'set', 'play', { x: 4.2, y: 13.5 }, { x: 7.5, y: 11.2 }),
    contact('c6d', 34.0, 'away', 'a3', 'attack', 'play', { x: 7.5, y: 11.2 }, { x: 2.4, y: 4.0 }, 'c6e', 'reception'),
    contact('c6e', 34.8, 'home', 'h6', 'dig', 'dig', { x: 2.4, y: 4.0 }, { x: 4.6, y: 5.1 }),
    contact('c6f', 35.6, 'home', 'h1', 'set', 'play', { x: 4.6, y: 5.1 }, { x: 7.2, y: 6.0 }),
    contact('c6g', 36.5, 'home', 'h4', 'attack', 'play', { x: 7.2, y: 6.0 }, { x: 3.1, y: 15.2 }, 'c6h', 'transition'),
    contact('c6h', 37.2, 'away', 'a4', 'dig', 'dig', { x: 3.1, y: 15.2 }, { x: 4.8, y: 13.8 }),
    contact('c6i', 37.8, 'away', 'a3', 'attack', 'kill', { x: 4.8, y: 13.8 }, { x: 8.1, y: 2.6 }, null, 'transition'),
  ]),
  rally('r7', 40.0, 44.0, 'home', [
    contact('c7a', 40.1, 'away', 'a3', 'serve', 'play', { x: 3.6, y: 18.5 }, { x: 5.5, y: 1.8 }),
    contact('c7b', 40.9, 'home', 'h5', 'reception', 'play', { x: 5.5, y: 1.8 }, { x: 4.4, y: 4.6 }, null, '', '2'),
    contact('c7c', 41.6, 'home', 'h1', 'set', 'play', { x: 4.4, y: 4.6 }, { x: 1.6, y: 6.4 }),
    contact('c7d', 42.5, 'home', null, 'attack', 'kill', { x: 1.6, y: 6.4 }, { x: 7.8, y: 16.4 }, null, 'reception'),
  ]),
  rally('r8', 46.0, 48.8, 'away', [
    contact('c8a', 46.1, 'away', 'a3', 'serve', 'play', { x: 6.2, y: 18.6 }, { x: 2.2, y: 2.0 }),
    contact('c8b', 46.8, 'home', 'h6', 'reception', 'error', { x: 2.2, y: 2.0 }, null, null, '', '0'),
  ]),
  rally('r9', 50.6, 54.4, 'home', [
    contact('c9a', 50.7, 'home', 'h3', 'serve', 'play', { x: 4.5, y: -0.7 }, { x: 3.0, y: 16.4 }),
    contact('c9b', 51.5, 'away', 'a6', 'reception', 'play', { x: 3.0, y: 16.4 }, { x: 4.7, y: 13.1 }, null, '', '2'),
    contact('c9c', 52.2, 'away', 'a1', 'set', 'play', { x: 4.7, y: 13.1 }, { x: 7.0, y: 11.8 }),
    contact('c9d', 53.0, 'away', null, 'attack', 'play', { x: 7.0, y: 11.8 }, { x: 2.8, y: 3.6 }, 'c9e', 'reception'),
    contact('c9e', 53.6, 'home', 'h5', 'dig', 'dig', { x: 2.8, y: 3.6 }, { x: 4.5, y: 4.9 }),
    contact('c9f', 54.0, 'home', 'h2', 'attack', 'kill', { x: 1.9, y: 6.1 }, { x: 6.6, y: 15.8 }, null, 'transition'),
  ]),
  rally('r10', 56.0, 59.1, 'away', [
    contact('c10a', 56.1, 'home', 'h3', 'serve', 'error', { x: 5.2, y: -0.4 }, { x: 10.2, y: 12.0 }),
  ]),
]

const set1: MatchSet = {
  id: 'set-1',
  name: 'Set 1',
  videoId: null,
  duration: 60,
  fps: 30,
  near: 'home',
  firstServer: 'home',
  homeLineup,
  awayLineup,
  homeRotation: 1,
  awayRotation: 1,
  complete: false,
  rallies: set1Rallies,
}

const set2: MatchSet = {
  id: 'set-2',
  name: 'Set 2',
  videoId: null,
  duration: 60,
  fps: 30,
  near: 'away',
  firstServer: 'away',
  homeLineup,
  awayLineup,
  homeRotation: 1,
  awayRotation: 1,
  complete: false,
  rallies: [
    rally('s2r1', 3.0, 7.2, 'away', [
      contact('s2c1', 3.1, 'away', 'a2', 'serve', 'play', { x: 4.1, y: 18.6 }, { x: 5.0, y: 2.2 }),
      contact('s2c2', 4.4, 'home', 'h4', 'attack', 'error', { x: 7.0, y: 6.0 }, { x: 8.8, y: 17.4 }, null, 'reception'),
    ]),
    rally('s2r2', 10.0, 14.5, 'home', [
      contact('s2c3', 10.1, 'away', 'a2', 'serve', 'play', { x: 3.8, y: 18.5 }, { x: 6.2, y: 1.7 }),
      contact('s2c4', 12.6, 'home', 'h2', 'attack', 'kill', { x: 1.7, y: 6.3 }, { x: 4.4, y: 16.1 }, null, 'reception'),
    ]),
  ],
}

export const SAMPLE_PROJECT: Project = {
  version: 1,
  revision: 1,
  name: 'Harbor vs Ridge',
  home: {
    name: 'Harbor',
    players: [
      player('h1', 'Maya Chen', '4'),
      player('h2', 'Luis Ortega', '7'),
      player('h3', 'Priya Shah', '11'),
      player('h4', 'Jonah Blake', '14'),
      player('h5', 'Elena Voss', '2'),
      player('h6', 'Samira Cole', '9'),
      player('h7', 'Noah Kim', '6'),
    ],
  },
  away: {
    name: 'Ridge',
    players: [
      player('a1', 'Tess Nguyen', '3'),
      player('a2', 'Omar Haddad', '8'),
      player('a3', 'Riley Grant', '12'),
      player('a4', 'Chris Adeyemi', '5'),
      player('a5', 'Quinn Patel', '1'),
      player('a6', 'Dana Brooks', '10'),
      player('a7', 'Alex Romero', '15'),
    ],
  },
  sets: [set1, set2],
  filters: [{ name: 'Harbor kills', criteria: { team: 'home', skill: 'attack', outcome: 'kill', confirmedOnly: true } }],
}

export function cloneSample(): Project {
  return parseClone(SAMPLE_PROJECT)
}

function parseClone(project: Project): Project {
  return structuredClone(project)
}
