/** Which component draws which node type. */
import type { NodeTypes } from '@xyflow/react'
import {
  CodeView,
  ConditionView,
  HttpView,
  InputView,
  LlmView,
  OutputView,
  PromptView,
  RetrieverView,
  StepView,
} from './nodes'

export const nodeTypes: NodeTypes = {
  input: InputView,
  prompt: PromptView,
  llm: LlmView,
  retriever: RetrieverView,
  http: HttpView,
  code: CodeView,
  condition: ConditionView,
  output: OutputView,
  step: StepView,
}
