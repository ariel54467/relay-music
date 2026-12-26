export type Trial = { id: string; a: string; b: string }
export type Choice = 'a' | 'b' | 'tie' | 'skip'
export type Objective = 'transition' | 'personal'
const listenerKey = 'relay.listener'

export async function startTrial(pair: string, signal: AbortSignal): Promise<Trial> {
  const response = await fetch('/api/v1/comparisons/' + pair, { method: 'POST', signal })
  if (!response.ok) throw new Error('Could not prepare a comparison for this preview.')
  return response.json()
}

export async function rate(id: string, choice: Choice, objective: Objective) {
  const listener = localStorage.getItem(listenerKey) || crypto.randomUUID()
  localStorage.setItem(listenerKey, listener)
  const response = await fetch('/api/v1/feedback', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ id, choice, listener, objective }),
  })
  if (!response.ok) throw new Error('Could not save this comparison.')
}

export async function deleteRatings() {
  const response = await fetch('/api/v1/feedback', { method: 'DELETE' })
  if (!response.ok) throw new Error('Could not delete ratings.')
  localStorage.removeItem(listenerKey)
}
