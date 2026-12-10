/** The node types of the group view: the map's own, plus the two group boxes. */
import { GroupBoxView, GroupFrameView } from './GroupNode'
import { nodeTypes } from './nodeTypes'

export const groupNodeTypes = { ...nodeTypes, groupBox: GroupBoxView, groupFrame: GroupFrameView }
