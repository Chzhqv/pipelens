/** Which component draws which edge type. Only "calls" arrows on maps use "tour". */
import type { EdgeTypes } from '@xyflow/react'
import { TourEdge } from '../tour/TourEdge'

export const edgeTypes: EdgeTypes = { tour: TourEdge }
