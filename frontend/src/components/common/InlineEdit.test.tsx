import { fireEvent, render, screen } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { InlineEdit } from './InlineEdit'

it('starts from fresh data and preserves a draft until the user cancels', () => {
  const save = vi.fn()
  const edit = (value: string) => <InlineEdit value={value} onSave={save} />
  const { rerender } = render(edit('First'))
  rerender(edit('Second'))
  fireEvent.click(screen.getByRole('button'))
  const input = screen.getByRole('textbox')
  expect(input).toHaveValue('Second')
  fireEvent.change(input, { target: { value: 'Draft' } })
  rerender(edit('Third'))
  expect(input).toHaveValue('Draft')
  fireEvent.keyDown(input, { key: 'Escape' })
  fireEvent.click(screen.getByRole('button'))
  expect(screen.getByRole('textbox')).toHaveValue('Third')
  expect(save).not.toHaveBeenCalled()
})
