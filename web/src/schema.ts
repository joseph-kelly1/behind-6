import { z } from 'zod'

export const SideSchema = z.enum(['home', 'away'])
export const WinnerSchema = z.enum(['home', 'away', 'replay']).nullable()
export const SkillSchema = z.enum(['attack', 'dig', 'serve', 'reception', 'set', 'block'])

export const PointSchema = z.object({
  x: z.number(),
  y: z.number(),
})

export const PlayerSchema = z.object({
  id: z.string(),
  name: z.string(),
  number: z.string(),
})

export const TeamSchema = z.object({
  name: z.string(),
  players: z.array(PlayerSchema),
})

export const ContactSchema = z.object({
  id: z.string(),
  time: z.number(),
  team: SideSchema,
  playerId: z.string().nullable(),
  skill: SkillSchema,
  outcome: z.string(),
  grade: z.string(),
  phase: z.string(),
  origin: PointSchema.nullable(),
  end: PointSchema.nullable(),
  nextId: z.string().nullable(),
})

export const RallySchema = z.object({
  id: z.string(),
  start: z.number(),
  end: z.number(),
  winner: WinnerSchema,
  confirmed: z.boolean(),
  contacts: z.array(ContactSchema),
})

export const SetSchema = z.object({
  id: z.string(),
  name: z.string(),
  videoId: z.string().nullable(),
  duration: z.number(),
  fps: z.number(),
  near: SideSchema,
  firstServer: SideSchema,
  homeLineup: z.array(z.string()),
  awayLineup: z.array(z.string()),
  homeRotation: z.number(),
  awayRotation: z.number(),
  complete: z.boolean(),
  rallies: z.array(RallySchema),
})

export const FilterSchema = z.object({
  name: z.string(),
  criteria: z.record(z.string(), z.unknown()),
})

export const ProjectSchema = z.object({
  version: z.literal(1),
  revision: z.number(),
  name: z.string(),
  home: TeamSchema,
  away: TeamSchema,
  sets: z.array(SetSchema),
  filters: z.array(FilterSchema),
})

export const ReportSchema = z.object({
  rows: z.array(
    z.object({
      rallyId: z.string(),
      homeScore: z.number(),
      awayScore: z.number(),
      server: SideSchema,
      homeRotation: z.number(),
      awayRotation: z.number(),
    }),
  ),
  homeScore: z.number(),
  awayScore: z.number(),
  stats: z.array(
    z.object({
      team: SideSchema,
      playerId: z.string().nullable(),
      attacks: z.number(),
      kills: z.number(),
      errors: z.number(),
      digs: z.number(),
      aces: z.number(),
      pointsConceded: z.number(),
    }),
  ),
})

export const VideoImportSchema = z.object({
  videoId: z.string(),
  duration: z.number(),
  fps: z.number(),
  times: z.array(z.number()),
})

export const TimingSchema = z.object({
  times: z.array(z.number()),
  duration: z.number(),
  fps: z.number(),
})

export const SuggestionsSchema = z.object({
  intervals: z.array(
    z.object({
      start: z.number(),
      end: z.number(),
    }),
  ),
})

export const ReelSchema = z.object({
  url: z.string(),
  manifestUrl: z.string(),
})

export const CalibrateSchema = z.object({
  x: z.number(),
  y: z.number(),
})

export type Side = z.infer<typeof SideSchema>
export type Winner = z.infer<typeof WinnerSchema>
export type Skill = z.infer<typeof SkillSchema>
export type Point = z.infer<typeof PointSchema>
export type Player = z.infer<typeof PlayerSchema>
export type Team = z.infer<typeof TeamSchema>
export type Contact = z.infer<typeof ContactSchema>
export type Rally = z.infer<typeof RallySchema>
export type MatchSet = z.infer<typeof SetSchema>
export type SavedFilter = z.infer<typeof FilterSchema>
export type Project = z.infer<typeof ProjectSchema>
export type Report = z.infer<typeof ReportSchema>
export type VideoImport = z.infer<typeof VideoImportSchema>
export type Timing = z.infer<typeof TimingSchema>
export type Suggestions = z.infer<typeof SuggestionsSchema>
export type ReelResult = z.infer<typeof ReelSchema>
export type StatLine = Report['stats'][number]
export type ScoreRow = Report['rows'][number]

export function parseProject(data: unknown): Project {
  return ProjectSchema.parse(data)
}
