import { useState } from 'react'
import { Notice } from '../ui'
import { blockerText } from './api'
import type { Consent, Estimate } from './api'

export function CostConfirmation({ estimate, busy, action, onConfirm, automatic = false }: {
  estimate: Estimate; busy: boolean; action: string; onConfirm: (value: Consent) => void; automatic?: boolean;
}) {
  const [amount, setAmount] = useState('')
  const [spend, setSpend] = useState(false)
  const [external, setExternal] = useState(false)
  const valid = /^\d+(?:\.\d{1,6})?$/.test(amount) && Number(amount) > 0 && Number(amount) <= Number(estimate.available_budget_usd)
  return <section className="card translate-card" aria-label="Translation estimate">
    <h2>Estimate and authorisation</h2>
    <dl className="translation-metrics">
      <div><dt>Planned request ceiling</dt><dd>{estimate.planned_requests}</dd></div>
      <div><dt>Conservative upper estimate</dt><dd>{estimate.upper_estimated_cost_usd === null ? 'Unavailable' : `$${estimate.upper_estimated_cost_usd} USD`}</dd></div>
      <div><dt>Current available budget</dt><dd>${estimate.available_budget_usd} USD</dd></div>
    </dl>
    <p className="muted">The upper estimate includes token ceilings, retries and correction rounds. Cache hits can reduce usage. The worker stops making requests if its available budget runs out.</p>
    {estimate.blocker && <Notice>{blockerText(estimate.blocker)}</Notice>}
    {!estimate.blocker && estimate.maximum_request_limit < estimate.planned_requests && <Notice>The operation exceeds the backend request limit.</Notice>}
    <form className="translation-form" onSubmit={event => {
      event.preventDefault()
      if (estimate.can_authorize && valid && spend && external && !busy) onConfirm({
        estimate_id: estimate.estimate_id, approved_maximum_cost_usd: amount,
        spend_confirmed: spend, external_text_processing_confirmed: external,
      })
    }}>
      <label className="field">Maximum cost I authorise (USD)
        <input value={amount} onChange={event => setAmount(event.target.value)} inputMode="decimal"
          placeholder="0.00" disabled={busy || !estimate.can_authorize} required />
      </label>
      <label className="check-label"><input type="checkbox" checked={spend} onChange={event => setSpend(event.target.checked)} disabled={busy} />
        I authorise provider charges up to this amount.</label>
      <label className="check-label"><input type="checkbox" checked={external} onChange={event => setExternal(event.target.checked)} disabled={busy} />
        {automatic
          ? 'I agree to send English dialogue, glossary and relevant translation text to OpenAI for this workflow.'
          : 'I agree to send approved English dialogue, glossary and relevant translation text to OpenAI for processing.'}</label>
      <div className="button-row"><button className="button primary" disabled={busy || !estimate.can_authorize || !valid || !spend || !external}>{action}</button></div>
    </form>
  </section>
}
