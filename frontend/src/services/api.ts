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
    GroupBindingUpdateRequest,
    LoginRequest,
    OperatorCreateRequest,
    OperatorInfo,
    RegisterRequest,
    TokenResponse,
    UserInfo,
} from '@/types/auth';
import type {
    TestAgentChatMessage,
    TestAgentGroupOption,
    TestAgentSendImageResponse,
    TestAgentSendMessageRequest,
    TestAgentSendMessageResponse,
    TestAgentTaskItem,
} from '@/types/test-agent';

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

export async function apiFetch<T>(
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
        ...options,
        headers: {
            ...headers,
            ...(options.headers as Record<string, string> | undefined),
        },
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

export async function gmSsoLogin(code: string): Promise<import('@/types/auth').GmSsoResponse> {
    return apiFetch<import('@/types/auth').GmSsoResponse>('/auth/gm-sso', {
        method: 'POST',
        body: JSON.stringify({ code }),
    });
}

// ── Dashboard API ────────────────────────────────────────────────────

export interface DashboardStats {
    pending: number;
    done: number;
    failed: number;
}

export async function fetchStats(): Promise<DashboardStats> {
    return apiFetch<DashboardStats>('/tasks/stats');
}

export async function fetchQuota(): Promise<import('@/types/auth').QuotaInfo> {
    return apiFetch<import('@/types/auth').QuotaInfo>('/merchant/quota');
}

// ── Task API ─────────────────────────────────────────────────────────

export async function fetchTasks(params?: {
    status?: TaskStatus;
    created_after?: string;
    created_before?: string;
    receive_date?: string;
    group_id?: string;
    assignee_id?: string;
    page?: number;
    page_size?: number;
}): Promise<TaskListResponse> {
    const searchParams = new URLSearchParams();
    if (params?.status) searchParams.set('status', params.status);
    if (params?.created_after) searchParams.set('created_after', params.created_after);
    if (params?.created_before) searchParams.set('created_before', params.created_before);
    if (params?.receive_date) searchParams.set('receive_date', params.receive_date);
    if (params?.group_id) searchParams.set('group_id', params.group_id);
    if (params?.assignee_id) searchParams.set('assignee_id', params.assignee_id);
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

export async function fetchCategoryList(): Promise<{ id: string; name: string }[]> {
    const res = await apiFetch<{
        data: Array<{ id: string; name: string }>;
    }>('/product/categories');
    return res.data ?? [];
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

// ── SKU Search API ──────────────────────────────────────────────────

export interface SKUSearchItem {
    gm_sku_id: string;
    name: string;
    sale_unit: string | null;
    sale_price: number | null;
    std_unit: string | null;
}

export async function searchSkus(params: {
    q: string;
    customer_id?: string;
    page_size?: number;
}): Promise<{ items: SKUSearchItem[]; total: number }> {
    const sp = new URLSearchParams();
    sp.set('q', params.q);
    if (params.customer_id) sp.set('customer_id', params.customer_id);
    sp.set('page_size', String(params.page_size ?? 20));
    return apiFetch<{ items: SKUSearchItem[]; total: number }>(`/sku/list?${sp.toString()}`);
}

// ── Merchant Management API ──────────────────────────────────────────

export async function fetchOperators(): Promise<OperatorInfo[]> {
    return apiFetch<OperatorInfo[]>('/merchant/operators');
}

export async function fetchAuditors(): Promise<OperatorInfo[]> {
    return apiFetch<OperatorInfo[]>('/merchant/auditors');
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

export async function updateGroupBinding(bindingId: string, data: GroupBindingUpdateRequest): Promise<GroupBindingInfo> {
    return apiFetch<GroupBindingInfo>(`/merchant/groups/${bindingId}`, {
        method: 'PATCH',
        body: JSON.stringify(data),
    });
}

export async function deleteGroupBinding(bindingId: string): Promise<void> {
    await apiFetch<void>(`/merchant/groups/${bindingId}`, {
        method: 'DELETE',
    });
}

// Test Agent API

export async function fetchTestAgentGroups(): Promise<TestAgentGroupOption[]> {
    return apiFetch<TestAgentGroupOption[]>('/test-agent/groups');
}

export async function fetchTestAgentChat(params: {
    group_id: string;
    user_id: string;
    limit?: number;
}): Promise<TestAgentChatMessage[]> {
    const searchParams = new URLSearchParams({
        group_id: params.group_id,
        user_id: params.user_id,
    });
    if (params.limit) {
        searchParams.set('limit', String(params.limit));
    }
    return apiFetch<TestAgentChatMessage[]>(`/test-agent/chat?${searchParams.toString()}`);
}

export async function fetchTestAgentTasks(params: {
    group_id: string;
    user_id: string;
    limit?: number;
}): Promise<TestAgentTaskItem[]> {
    const searchParams = new URLSearchParams({
        group_id: params.group_id,
        user_id: params.user_id,
    });
    if (params.limit) {
        searchParams.set('limit', String(params.limit));
    }
    return apiFetch<TestAgentTaskItem[]>(`/test-agent/tasks?${searchParams.toString()}`);
}

export async function sendTestAgentMessage(
    data: TestAgentSendMessageRequest,
): Promise<TestAgentSendMessageResponse> {
    return apiFetch<TestAgentSendMessageResponse>('/test-agent/send', {
        method: 'POST',
        body: JSON.stringify(data),
    });
}

export async function sendTestAgentImage(
    groupId: string,
    userId: string,
    file: File,
): Promise<TestAgentSendImageResponse> {
    const formData = new FormData();
    formData.append('image', file);
    formData.append('group_id', groupId);
    formData.append('user_id', userId);

    const token = getToken();
    const headers: Record<string, string> = {};
    if (token) {
        headers['Authorization'] = `Bearer ${token}`;
    }

    const res = await fetch(`${API_BASE}/test-agent/send-image`, {
        method: 'POST',
        headers,
        body: formData,
    });

    if (res.status === 401) {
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

    return res.json() as Promise<TestAgentSendImageResponse>;
}

// ── Prompt Template API ──────────────────────────────────────────────

export interface PromptTemplateInfo {
    id: string;
    merchant_id: string;
    group_binding_id: string | null;
    name: string;
    prompt_type: string;
    content: string;
    is_active: boolean;
    created_at: string;
    updated_at: string;
    group_name: string | null;
}

export interface PromptTestResult {
    result: Record<string, unknown>;
    prompt_used: string;
}

export async function fetchPromptTemplates(): Promise<PromptTemplateInfo[]> {
    return apiFetch<PromptTemplateInfo[]>('/prompts');
}

export async function createPromptTemplate(data: {
    name: string;
    prompt_type: string;
    group_binding_id?: string | null;
    content: string;
    is_active: boolean;
}): Promise<PromptTemplateInfo> {
    return apiFetch<PromptTemplateInfo>('/prompts', {
        method: 'POST',
        body: JSON.stringify(data),
    });
}

export async function updatePromptTemplate(id: string, data: {
    name?: string;
    content?: string;
    group_binding_id?: string | null;
    is_active?: boolean;
}): Promise<PromptTemplateInfo> {
    return apiFetch<PromptTemplateInfo>(`/prompts/${id}`, {
        method: 'PUT',
        body: JSON.stringify(data),
    });
}

export async function deletePromptTemplate(id: string): Promise<void> {
    return apiFetch<void>(`/prompts/${id}`, { method: 'DELETE' });
}

export async function testPrompt(data: {
    prompt_content: string;
    test_text: string;
}): Promise<PromptTestResult> {
    return apiFetch<PromptTestResult>('/prompts/test', {
        method: 'POST',
        body: JSON.stringify(data),
    });
}

// ── Super Admin API ──────────────────────────────────────────────────

export async function fetchAdminMerchants(): Promise<import('@/types/auth').AdminMerchantInfo[]> {
    return apiFetch<import('@/types/auth').AdminMerchantInfo[]>('/admin/merchants');
}

export async function fetchAdminMerchantQuota(merchantId: string): Promise<{ upstream_quota?: number; upstream_quota_error?: string }> {
    return apiFetch<{ upstream_quota?: number; upstream_quota_error?: string }>(`/admin/merchants/${merchantId}/quota`);
}

export async function createAdminMerchant(
    data: import('@/types/auth').AdminMerchantCreate,
): Promise<import('@/types/auth').AdminMerchantInfo> {
    return apiFetch<import('@/types/auth').AdminMerchantInfo>('/admin/merchants', {
        method: 'POST',
        body: JSON.stringify(data),
    });
}

export async function updateAdminMerchant(
    id: string,
    data: import('@/types/auth').AdminMerchantUpdate,
): Promise<import('@/types/auth').AdminMerchantInfo> {
    return apiFetch<import('@/types/auth').AdminMerchantInfo>(`/admin/merchants/${id}`, {
        method: 'PATCH',
        body: JSON.stringify(data),
    });
}

export async function deleteAdminMerchant(id: string): Promise<void> {
    await apiFetch<void>(`/admin/merchants/${id}`, {
        method: 'DELETE',
    });
}
