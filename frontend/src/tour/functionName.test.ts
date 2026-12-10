import { expect, test } from 'vitest'
import { functionName } from './player'

test('function ids of every language give a short name', () => {
  expect(functionName('fn:support_bot.main.handle_ticket')).toBe('handle_ticket')
  expect(functionName('fn:ts:src/bot.ts:handleTicket')).toBe('handleTicket')
  expect(functionName('fn:ts:src/server.ts:POST /tickets')).toBe('POST /tickets')
  expect(functionName('fn:rs:src/bot.rs:Bot::handle_ticket')).toBe('Bot::handle_ticket')
})
