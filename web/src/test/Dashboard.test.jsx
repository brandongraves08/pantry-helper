import { render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, expect, it, vi } from 'vitest';
import * as api from '../api/client';
import Dashboard from '../pages/Dashboard';

vi.mock('../api/client', () => ({
  listInventory: vi.fn(),
  listCaptures: vi.fn(),
  listDevices: vi.fn(),
  listPendingReviews: vi.fn(),
}));

beforeEach(() => {
  api.listInventory.mockResolvedValue({ total: 41, items: [{ id: 1 }] });
  api.listCaptures.mockResolvedValue({
    total: 27,
    captures: [{ id: 'cap-1', status: 'analyzing' }],
  });
  api.listDevices.mockResolvedValue({ total: 3, items: [{ status: 'inactive' }] });
  api.listPendingReviews.mockResolvedValue([]);
});

it('shows API totals and the pending review queue without inventing a trend', async () => {
  render(<MemoryRouter><Dashboard /></MemoryRouter>);
  expect(await screen.findByText('41')).toBeInTheDocument();
  expect(within(screen.getByText('Total Captures').parentElement).getByText('27')).toBeInTheDocument();
  expect(within(screen.getByText('Registered Devices').parentElement).getByText('3')).toBeInTheDocument();
  expect(within(screen.getByText('Pending Reviews').parentElement).getByText('0')).toBeInTheDocument();
  expect(screen.queryByText('+12%')).not.toBeInTheDocument();
  expect(screen.getByText('analyzing')).toBeInTheDocument();
});

it('counts review records even when no recent capture is analyzing', async () => {
  api.listCaptures.mockResolvedValueOnce({ total: 0, captures: [] });
  api.listPendingReviews.mockResolvedValueOnce([{ id: 'review-1' }, { id: 'review-2' }]);
  render(<MemoryRouter><Dashboard /></MemoryRouter>);
  expect(await screen.findByText('41')).toBeInTheDocument();
  expect(within(screen.getByText('Pending Reviews').parentElement).getByText('2')).toBeInTheDocument();
  expect(within(screen.getByText('Total Captures').parentElement).getByText('0')).toBeInTheDocument();
});

it('does not report an unavailable review queue as empty', async () => {
  api.listPendingReviews.mockRejectedValueOnce(new Error('offline'));
  render(<MemoryRouter><Dashboard /></MemoryRouter>);
  expect(await screen.findByText('41')).toBeInTheDocument();
  expect(within(screen.getByText('Pending Reviews').parentElement).getByText('—')).toBeInTheDocument();
});
