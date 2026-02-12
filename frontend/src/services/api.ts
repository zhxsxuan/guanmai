/**
 * API service layer for communicating with the backend.
 * All functions are fully typed — no `any` usage.
 */

import type {
    OrderTask,
    TaskConfirmRequest,
    TaskListResponse,
    TaskStatus,
    TaskUpdateRequest,
} from '@/types';

const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:8000/api/v1';

/**
 * Generic fetch wrapper with error handling.
 */
async function apiFetch<T>(
    path: string,
    options: RequestInit = {},
): Promise<T> {
    const url = `${API_BASE}${path}`;
    const res = await fetch(url, {
        headers: {
            'Content-Type': 'application/json',
            ...options.headers,
        },
        ...options,
    });

    if (!res.ok) {
        const errorBody: unknown = await res.json().catch(() => ({}));
        const detail =
            typeof errorBody === 'object' &&
                errorBody !== null &&
                'detail' in errorBody &&
                typeof (errorBody as Record<string, unknown>).detail === 'string'
                ? (errorBody as Record<string, string>).detail
                : `HTTP ${res.status}`;
        throw new Error(detail);
    }

    return res.json() as Promise<T>;
}

// ── Task API ─────────────────────────────────────────────────────────

export async function fetchTasks(params?: {
    status?: TaskStatus;
    page?: number;
    page_size?: number;
}): Promise<TaskListResponse> {
    const searchParams = new URLSearchParams();
    if (params?.status) searchParams.set('status', params.status);
    if (params?.page) searchParams.set('page', String(params.page));
    if (params?.page_size) searchParams.set('page_size', String(params.page_size));

    const query = searchParams.toString();
    return apiFetch<TaskListResponse>(`/tasks${query ? `?${query}` : ''}`);
}

export async function fetchTask(id: string): Promise<OrderTask> {
    return apiFetch<OrderTask>(`/tasks/${id}`);
}

export async function updateTask(
    id: string,
    data: TaskUpdateRequest,
): Promise<OrderTask> {
    return apiFetch<OrderTask>(`/tasks/${id}`, {
        method: 'PUT',
        body: JSON.stringify(data),
    });
}

export async function confirmTask(
    id: string,
    data: TaskConfirmRequest,
): Promise<OrderTask> {
    return apiFetch<OrderTask>(`/tasks/${id}/confirm`, {
        method: 'POST',
        body: JSON.stringify(data),
    });
}
