// @vitest-environment happy-dom
import { expect, it, vi } from 'vitest'
import { mountTaskSelect } from './taskSelect'

it('ignores pending updates after dialog destruction and removes its popup', () => {
  const host = document.createElement('div')
  document.body.append(host)
  const shadow = host.attachShadow({ mode: 'open' })
  const container = document.createElement('div')
  shadow.append(container)
  const value = document.createElement('select')
  const selector = mountTaskSelect(container, shadow, value)
  selector.destroy()
  expect(() => {
    selector.setBusy(false)
    selector.update([{ id: 'one', name: 'late result' }])
    selector.destroy()
  }).not.toThrow()
  expect(container.childElementCount).toBe(0)
  expect(shadow.querySelector('[style*="2147483647"]')).toBeNull()
  host.remove()
})

it('selects an option after a composed mouse press inside a closed shadow root', async () => {
  const host = document.createElement('div')
  document.body.append(host)
  const shadow = host.attachShadow({ mode: 'closed' })
  const container = document.createElement('div')
  const value = document.createElement('select')
  for (const [label, id] of [['Choose', ''], ['Alpha', 'one']]) {
    const option = document.createElement('option')
    option.textContent = label
    option.value = id
    value.append(option)
  }
  shadow.append(container, value)
  const selector = mountTaskSelect(container, shadow, value)
  selector.update([{ id: 'one', name: 'Alpha' }])

  const input = shadow.querySelector<HTMLInputElement>('input[role="combobox"]')!
  input.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, composed: true }))
  await new Promise(resolve => setTimeout(resolve, 0))
  const option = shadow.querySelector<HTMLElement>('.ant-select-item-option')!
  const windowMouseDown = vi.fn()
  window.addEventListener('mousedown', windowMouseDown)
  option.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, composed: true }))
  option.dispatchEvent(new MouseEvent('mouseup', { bubbles: true, composed: true }))
  option.dispatchEvent(new MouseEvent('click', { bubbles: true, composed: true }))

  expect(value.value).toBe('one')
  expect(windowMouseDown).not.toHaveBeenCalled()
  window.removeEventListener('mousedown', windowMouseDown)
  selector.destroy()
  host.remove()
})
