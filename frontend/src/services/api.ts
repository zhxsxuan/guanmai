/**
 * API service layer — updated with JWT auth support.
 * All functions are fully typed — no `any` usage.
 */

import type {
    OrderTask,
    TaskConfirmRequest,
    TaskListResponse,
    TaskStatus,
    TaskUpdateRequest,
    SpuCreateRequest,
    SkuCreateRequest,
} from '@/types';
import type {
    GroupBindingCreateRequest,
    GroupBindingInfo,
    LoginRequest,
    OperatorCreateRequest,
    OperatorInfo,
    RegisterRequest,
    TokenResponse,
    UserInfo,
} from '@/types/auth';

const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:8000/api/v1';

// ── Token management ─────────────────────────────────────────────────

const TOKEN_KEY = 'guanmai_token';

export function getToken(): string | null {
    if (typeof window === 'undefined') return null;
    return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string): void {
    localStorage.setItem(TOKEN_KEY, token);
}

export function clearToken(): void {
    localStorage.removeItem(TOKEN_KEY);
}

function tryDecodeLatin1Utf8(input: string): string {
    const bytes = new Uint8Array(input.length);
    for (let i = 0; i < input.length; i += 1) {
        const code = input.charCodeAt(i);
        if (code > 255) return input;
        bytes[i] = code;
    }
    try {
        return new TextDecoder('utf-8', { fatal: true }).decode(bytes);
    } catch {
        return input;
    }
}

function hasCjk(s: string): boolean {
    return /[\u3400-\u9FFF]/.test(s);
}

function looksLikeMojibake(s: string): boolean {
    return /[ÃÂÅÆÇÈÉÊËÌÍÎÏÐÑÒÓÔÕÖØÙÚÛÜÝÞßæåäöçéèêëïñø]/.test(s)
        || /[æåäöçé]/.test(s);
}

function fixTextRecursively<T>(value: T): T {
    if (typeof value === 'string') {
        if (!looksLikeMojibake(value) || hasCjk(value)) return value as T;
        const repaired = tryDecodeLatin1Utf8(value);
        if (repaired !== value && hasCjk(repaired)) {
            return repaired as T;
        }
        return value as T;
    }
    if (Array.isArray(value)) {
        return value.map((v) => fixTextRecursively(v)) as T;
    }
    if (value && typeof value === 'object') {
        const obj = value as Record<string, unknown>;
        const out: Record<string, unknown> = {};
        Object.keys(obj).forEach((k) => {
            out[k] = fixTextRecursively(obj[k]);
        });
        return out as T;
    }
    return value;
}

// ── Generic fetch wrapper ────────────────────────────────────────────

async function apiFetch<T>(
    path: string,
    options: RequestInit = {},
): Promise<T> {
    const url = `${API_BASE}${path}`;
    const token = getToken();

    const headers: Record<string, string> = {
        'Content-Type': 'application/json',
    };
    if (token) {
        headers['Authorization'] = `Bearer ${token}`;
    }

    const res = await fetch(url, {
        headers: {
            ...headers,
            ...(options.headers as Record<string, string> | undefined),
        },
        ...options,
    });

    if (res.status === 401 && !path.startsWith('/auth/')) {
        clearToken();
        if (typeof window !== 'undefined') {
            window.location.href = '/login';
        }
        throw new Error('认证已过期，请重新登录');
    }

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

    if (res.status === 204) {
        return undefined as T;
    }
    const data = await res.json() as T;
    return fixTextRecursively(data);
}

// ── Auth API ─────────────────────────────────────────────────────────

export async function login(data: LoginRequest): Promise<TokenResponse> {
    return apiFetch<TokenResponse>('/auth/login', {
        method: 'POST',
        body: JSON.stringify(data),
    });
}

export async function register(data: RegisterRequest): Promise<TokenResponse> {
    return apiFetch<TokenResponse>('/auth/register', {
        method: 'POST',
        body: JSON.stringify(data),
    });
}

export async function fetchMe(): Promise<UserInfo> {
    return apiFetch<UserInfo>('/auth/me');
}

// ── Dashboard API ────────────────────────────────────────────────────

export interface DashboardStats {
    pending: number;
    reviewing: number;
    done: number;
    failed: number;
}

export async function fetchStats(): Promise<DashboardStats> {
    return apiFetch<DashboardStats>('/tasks/stats');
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

export async function retryTask(id: string): Promise<OrderTask> {
    return apiFetch<OrderTask>(`/tasks/${id}/retry`, {
        method: 'POST',
    });
}

// ── Product API ──────────────────────────────────────────────────────

export async function fetchSalemenuList(): Promise<{ id: string; name: string }[]> {
    const res = await apiFetch<{
        data: Array<Record<string, unknown>>;
    }>('/product/salemenus');
    return (res.data ?? [])
        .map((m) => {
            const id =
                String(m.id ?? m.salemenu_id ?? m.menu_id ?? '').trim();
            const name =
                String(m.name ?? m.salemenu_name ?? m.menu_name ?? m.title ?? id).trim();
            return { id, name };
        })
        .filter((m) => m.id);
}

export async function createSpu(data: SpuCreateRequest): Promise<{ spu_id: string; message: string }> {
    return apiFetch<{ spu_id: string; message: string }>('/product/spu', {
        method: 'POST',
        body: JSON.stringify(data),
    });
}

export async function createSku(data: SkuCreateRequest): Promise<{ sku_id: string; message: string }> {
    return apiFetch<{ sku_id: string; message: string }>('/product/sku', {
        method: 'POST',
        body: JSON.stringify(data),
    });
}

// ── Merchant Management API ──────────────────────────────────────────

export async function fetchOperators(): Promise<OperatorInfo[]> {
    return apiFetch<OperatorInfo[]>('/merchant/operators');
}

export async function createOperator(data: OperatorCreateRequest): Promise<OperatorInfo> {
    return apiFetch<OperatorInfo>('/merchant/operators', {
        method: 'POST',
        body: JSON.stringify(data),
    });
}

export async function deleteOperator(userId: string): Promise<void> {
    await apiFetch<void>(`/merchant/operators/${userId}`, {
        method: 'DELETE',
    });
}

export async function fetchGroupBindings(): Promise<GroupBindingInfo[]> {
    return apiFetch<GroupBindingInfo[]>('/merchant/groups');
}

export async function createGroupBinding(data: GroupBindingCreateRequest): Promise<GroupBindingInfo> {
    return apiFetch<GroupBindingInfo>('/merchant/groups', {
        method: 'POST',
        body: JSON.stringify(data),
    });
}

export async function deleteGroupBinding(bindingId: string): Promise<void> {
    await apiFetch<void>(`/merchant/groups/${bindingId}`, {
        method: 'DELETE',
    });
}
