/** A walkthrough (plan "walkthrough stage 1", section 2), generated from schema/tour.schema.json. */
import type { Tour, TourStop } from '../../shared/api/types.gen'
import type { RecordedStop, RecordedTour } from '../recording/types'

export type { Tour, TourStart, TourStop } from '../../shared/api/types.gen'
export type Confidence = TourStop['confidence']

/** What the player can play: a guess from reading the code, or a recorded run (stage 2). */
export type PlayableTour = Tour | RecordedTour
export type PlayableStop = TourStop | RecordedStop
