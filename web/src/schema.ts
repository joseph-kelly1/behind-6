import { z } from 'zod'
import { mapProblem } from './domain/calibration.ts'

export const SideSchema = z.enum(['home', 'away'])
export const WinnerSchema = z.enum(['home', 'away', 'replay']).nullable()
export const SkillSchema = z.enum(['attack', 'dig', 'serve', 'reception', 'set', 'block'])
export const ChangeKindSchema = z.enum([
  'substitution',
  'libero',
  'return',
  'switch',
  'adjustment',
  'sanction',
  'checkpoint',
])
export const BlockCreditSchema = z.enum(['solo', 'assist', 'touch', 'deflection', 'error'])

export const PointSchema = z.looseObject({
  x: z.number(),
  y: z.number(),
  estimated: z.boolean().optional(),
})

const PixelSchema = z.tuple([z.number(), z.number()])

export const PointSourceSchema = z.looseObject({
  pixel: PixelSchema.nullable(),
  time: z.number(),
  pointType: z.enum(['floor', 'takeoff', 'ball']),
  from: z.enum(['videoClick', 'courtClick']),
  calibrationId: z.string().nullable(),
  calibrationVersion: z.number().nullable(),
  review: z.enum(['placed', 'needsReview', 'kept']),
  keptFor: z.object({ id: z.string(), version: z.number() }).nullish(),
})

export const CalibrationSchema = z.looseObject({
  id: z.string().min(1),
  start: z.number().min(0),
  corners: z.array(PixelSchema).nullish(),
  points: z.array(z.object({ pixel: PixelSchema, court: PointSchema })).nullish(),
  width: z.number().positive(),
  height: z.number().positive(),
  version: z.number().int().min(1),
  checks: z.array(z.looseObject({ pixel: PixelSchema, court: PointSchema })).nullish(),
  error: z.object({ pixels: z.number(), metres: z.number() }).nullish(),
  earlierFilm: z.boolean().nullish(),
}).refine((item) => mapProblem(item) === null, 'Calibration corners or reference points are not usable')

export const PlayerSchema = z.looseObject({
  id: z.string(),
  name: z.string(),
  number: z.string(),
})

export const TeamSchema = z.looseObject({
  name: z.string(),
  players: z.array(PlayerSchema),
})

export const ContactSchema = z.looseObject({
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
  type: z.string().nullish(),
  target: z.string().nullish(),
  tempo: z.string().nullish(),
  linkedId: z.string().nullish(),
  assist: z.boolean().nullish(),
  opportunity: z.boolean().nullish(),
  controlled: z.boolean().nullish(),
  disputed: z.boolean().nullish(),
  participants: z.array(z.string()).nullish(),
  blockCredit: BlockCreditSchema.nullish(),
  originSource: PointSourceSchema.nullish(),
  endSource: PointSourceSchema.nullish(),
  ballSource: PointSourceSchema.nullish(),
})

export const RallySchema = z.looseObject({
  id: z.string(),
  start: z.number(),
  end: z.number(),
  winner: WinnerSchema,
  confirmed: z.boolean(),
  contacts: z.array(ContactSchema),
  cause: z.string().nullish(),
})

export const LineupChangeSchema = z.looseObject({
  id: z.string(),
  rallyId: z.string(),
  kind: ChangeKindSchema,
  team: SideSchema.nullish(),
  slot: z.number().nullish(),
  playerId: z.string().nullish(),
  lineupVersion: z.literal(1).nullish(),
  delta: z.number().nullish(),
  homeScore: z.number().nullish(),
  awayScore: z.number().nullish(),
  reason: z.string().nullish(),
})

export const RulesSchema = z.record(z.string(), z.unknown())

export const SetSchema = z.looseObject({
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
  homeSetters: z.array(z.number()).nullish(),
  awaySetters: z.array(z.number()).nullish(),
  changes: z.array(LineupChangeSchema).nullish(),
  calibrations: z.array(CalibrationSchema).nullish(),
})

export const FilterSchema = z.looseObject({
  name: z.string(),
  criteria: z.record(z.string(), z.unknown()),
})

export const ProjectSchema = z.looseObject({
  version: z.literal(1),
  revision: z.number(),
  name: z.string(),
  home: TeamSchema,
  away: TeamSchema,
  sets: z.array(SetSchema),
  filters: z.array(FilterSchema),
  rules: RulesSchema.nullish(),
  rubricVersion: z.string().nullish(),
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

export const MatchReportRowSchema = z.looseObject({
  rallyId: z.string(),
  homeScore: z.number(),
  awayScore: z.number(),
  server: SideSchema,
  homeRotation: z.number(),
  awayRotation: z.number(),
  homeLineup: z.array(z.string()).optional(),
  awayLineup: z.array(z.string()).optional(),
  near: SideSchema.optional(),
  serverPlayerId: z.string().nullable().optional(),
})

export const MatchReportSetSchema = z.looseObject({
  id: z.string(),
  homeScore: z.number(),
  awayScore: z.number(),
  rows: z.array(MatchReportRowSchema),
  conflicts: z.array(z.string()),
  complete: z.boolean(),
})

export const MatchStatsSliceSchema = z.looseObject({
  players: z.array(z.record(z.string(), z.unknown())),
  teams: z.array(z.record(z.string(), z.unknown())),
  partial: z.boolean().optional(),
  rubricVersion: z.string().nullish(),
})

export const MatchReportSchema = z.looseObject({
  sets: z.array(MatchReportSetSchema),
  stats: z
    .looseObject({
      players: z.array(z.record(z.string(), z.unknown())),
      teams: z.array(z.record(z.string(), z.unknown())),
      partial: z.boolean(),
      rubricVersion: z.string().nullish(),
      rotationTeam: SideSchema.optional(),
      rotation: z.number().nullable().optional(),
      rotationRows: z
        .array(
          z.looseObject({
            rotation: z.number(),
            players: z.array(z.record(z.string(), z.unknown())),
            teams: z.array(z.record(z.string(), z.unknown())),
          }),
        )
        .optional(),
    })
    .nullable(),
})

export const HistoryListSchema = z.looseObject({
  revisions: z.array(
    z.looseObject({
      revision: z.number(),
      createdAt: z.string(),
      summary: z.string(),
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

export const RoleSchema = z.enum(['admin', 'coach', 'player'])

export const PolicySchema = z.object({
  ballDetection: z.boolean(),
  rallySuggestions: z.boolean(),
  playerUpload: z.boolean(),
  playerExport: z.boolean(),
})

export const SessionSchema = z.object({
  mode: z.enum(['local', 'club']),
  user: z
    .object({
      id: z.string(),
      name: z.string(),
      role: RoleSchema,
    })
    .nullable(),
  club: z
    .object({
      id: z.string(),
      name: z.string(),
    })
    .nullable(),
  owner: z.boolean(),
  policy: PolicySchema,
})

export const ClubListSchema = z.object({
  clubs: z.array(z.object({ id: z.string(), name: z.string() })),
})

export const MemberSchema = z.object({
  id: z.string(),
  name: z.string(),
  role: RoleSchema,
  owner: z.boolean(),
  revoked: z.boolean(),
})

export const MemberListSchema = z.object({
  members: z.array(MemberSchema),
})

export const PlaylistSchema = z.looseObject({
  id: z.string(),
  name: z.string(),
  videoId: z.string(),
  intervals: z.array(z.object({ id: z.string(), start: z.number(), end: z.number() })),
  before: z.number(),
  after: z.number(),
  createdAt: z.string().optional(),
})

export const PlaylistListSchema = z.object({
  playlists: z.array(PlaylistSchema),
})

export const CorrectionSchema = z.looseObject({
  id: z.string(),
  rallyId: z.string(),
  note: z.string(),
  patch: z.unknown().optional(),
  status: z.string(),
  authorId: z.string().optional(),
  authorName: z.string().optional(),
  createdAt: z.string().optional(),
})

export const CorrectionListSchema = z.object({
  corrections: z.array(CorrectionSchema),
})

export type Side = z.infer<typeof SideSchema>
export type Winner = z.infer<typeof WinnerSchema>
export type Skill = z.infer<typeof SkillSchema>
export type ChangeKind = z.infer<typeof ChangeKindSchema>
export type BlockCredit = z.infer<typeof BlockCreditSchema>
export type Point = z.infer<typeof PointSchema>
export type PointSource = z.infer<typeof PointSourceSchema>
export type Calibration = z.infer<typeof CalibrationSchema>
export type Player = z.infer<typeof PlayerSchema>
export type Team = z.infer<typeof TeamSchema>
export type Contact = z.infer<typeof ContactSchema>
export type Rally = z.infer<typeof RallySchema>
export type LineupChange = z.infer<typeof LineupChangeSchema>
export type Rules = z.infer<typeof RulesSchema>
export type MatchSet = z.infer<typeof SetSchema>
export type SavedFilter = z.infer<typeof FilterSchema>
export type Project = z.infer<typeof ProjectSchema>
export type Report = z.infer<typeof ReportSchema>
export type MatchReport = z.infer<typeof MatchReportSchema>
export type MatchReportSet = z.infer<typeof MatchReportSetSchema>
export type MatchReportRow = z.infer<typeof MatchReportRowSchema>
export type HistoryList = z.infer<typeof HistoryListSchema>
export type HistoryRevision = HistoryList['revisions'][number]
export type VideoImport = z.infer<typeof VideoImportSchema>
export type Timing = z.infer<typeof TimingSchema>
export type Suggestions = z.infer<typeof SuggestionsSchema>
export type ReelResult = z.infer<typeof ReelSchema>
export type StatLine = Report['stats'][number]
export type ScoreRow = Report['rows'][number]
export type Role = z.infer<typeof RoleSchema>
export type Policy = z.infer<typeof PolicySchema>
export type Session = z.infer<typeof SessionSchema>
export type ClubSummary = z.infer<typeof ClubListSchema>['clubs'][number]
export type Member = z.infer<typeof MemberSchema>
export type Playlist = z.infer<typeof PlaylistSchema>
export type Correction = z.infer<typeof CorrectionSchema>

export function parseProject(data: unknown): Project {
  return ProjectSchema.parse(data)
}

export function parseMatchReport(data: unknown): MatchReport {
  return MatchReportSchema.parse(data)
}

export function parseHistoryList(data: unknown): HistoryList {
  return HistoryListSchema.parse(data)
}

export function parseSession(data: unknown): Session {
  return SessionSchema.parse(data)
}
