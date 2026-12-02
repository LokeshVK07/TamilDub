import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, it, vi } from 'vitest'
import { CostConfirmation } from '../src/translation/CostConfirmation'
import type { Estimate } from '../src/translation/api'

const estimate: Estimate = {
  estimate_id: 'local-estimate', expires_at: 1, planned_requests: 3, max_estimated_requests: 9,
  estimated_input_tokens: 1000, estimated_output_tokens: 200, upper_estimated_cost_usd: '0.400000',
  available_budget_usd: '0.500000', blocker: null, can_authorize: true, maximum_request_limit: 500,
}

it('requires both consent decisions and a valid cap before starting', async () => {
  const submit = vi.fn()
  const user = userEvent.setup()
  render(<CostConfirmation estimate={estimate} busy={false} action="Queue translation" onConfirm={submit} />)
  const button = screen.getByRole('button', { name: 'Queue translation' })
  const cap = screen.getByLabelText('Maximum cost I authorise (USD)')
  await user.type(cap, '0.6')
  await user.click(screen.getByLabelText(/I authorise provider charges/))
  await user.click(screen.getByLabelText(/I agree to send approved English/))
  expect(button).toBeDisabled()
  await user.clear(cap)
  await user.type(cap, '0.25')
  await user.click(button)
  expect(submit).toHaveBeenCalledExactlyOnceWith({
    estimate_id: 'local-estimate', approved_maximum_cost_usd: '0.25',
    spend_confirmed: true, external_text_processing_confirmed: true,
  })
})

it('explains why translation is unavailable when the server has no budget', () => {
  render(<CostConfirmation estimate={{ ...estimate, blocker: 'TRANSLATION_BUDGET_REQUIRED', can_authorize: false }}
    busy={false} action="Queue translation" onConfirm={vi.fn()} />)
  expect(screen.getByRole('alert')).toHaveTextContent('Set positive per-job and daily translation limits')
  expect(screen.getByRole('button', { name: 'Queue translation' })).toBeDisabled()
})
