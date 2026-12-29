import { request } from './api.ts'
import { parseProject, type Project, type Side, type Skill } from './schema.ts'

export type ContactValue = { time: number; skill: Skill; team: Side | null; playerId: string | null }

export type Proposal = {
  id: string
  setId: string
  camera: string
  proposed: ContactValue
  final: ContactValue | null
  confidence: number
  status: 'open' | 'accepted' | 'edited' | 'rejected'
  decidedBy: string | null
  rallyId: string | null
  note: string | null
  disagreements: Array<{ kind: string; text: string }>
  contactMissing: boolean
}

export type ProposalList = { proposals: Proposal[]; lastDecisionId: string | null }

export type MetricRow = {
  camera: string
  skill: string
  offered: number
  accepted: number
  edited: number
  rejected: number
  missed: number
  precision: number | null
  medianSeconds: number | null
  verdict: string
}

export type Metrics = { rows: MetricRow[]; target: number; minimumReviewed: number }

function post(path: string, body: unknown): Promise<unknown> {
  return request(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
}

export async function listProposals(setId: string): Promise<ProposalList> {
  return await request(`/api/proposals?setId=${encodeURIComponent(setId)}`) as ProposalList
}

export async function getMetrics(): Promise<Metrics> {
  return await request('/api/proposals/metrics') as Metrics
}

export async function saveProposals(input: { setId: string; fixture: unknown; side: Side; camera: string; offset: number }) {
  return await post('/api/proposals', input) as { saved: number; alreadySaved: number; alreadyDecided: number }
}

export async function decideProposal(
  id: string,
  input: { decision: 'accept' | 'reject'; revision: number; reopenRally?: boolean; seconds?: number } & Partial<ContactValue>,
): Promise<Project | null> {
  const result = await post(`/api/proposals/${encodeURIComponent(id)}/decide`, input) as { project: unknown }
  return result.project ? parseProject(result.project) : null
}

export async function undoDecision(setId: string, revision: number): Promise<Project | null> {
  const result = await post('/api/proposals/undo', { setId, revision }) as { project: unknown }
  return result.project ? parseProject(result.project) : null
}
