// Recording endpoints (plan "walkthrough stage 2", section 4).
import type { Overlay, RecordedTour, Recording, RecordingRequest } from './recordingTypes'
import { getJson, sendJson } from './client'

const base = (importId: string) => `/imports/${encodeURIComponent(importId)}/recordings`
const one = (importId: string, id: string) => `${base(importId)}/${encodeURIComponent(id)}`

export const startRecording = (importId: string, request: RecordingRequest) => sendJson<Recording>('POST', base(importId), request)
export const listRecordings = (importId: string) => getJson<Recording[]>(base(importId))
export const getRecording = (importId: string, id: string) => getJson<Recording>(one(importId, id))
/** With all its events; `getRecording` gives only the facts about it. */
export const getWholeRecording = (importId: string, id: string) => getJson<Recording>(`${one(importId, id)}?events=true`)
export const stopRecording = (importId: string, id: string) => sendJson<Recording>('POST', `${one(importId, id)}/stop`)
export const deleteRecording = (importId: string, id: string) => sendJson<unknown>('DELETE', one(importId, id))
export const getRecordedTour = (importId: string, id: string) => getJson<RecordedTour>(`${one(importId, id)}/tour`)
export const getOverlay = (importId: string, id: string) => getJson<Overlay>(`${one(importId, id)}/overlay`)
