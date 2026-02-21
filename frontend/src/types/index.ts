/**
 * Shared TypeScript type definitions for the Guanmai AI Order Assistant.
 * These mirror the backend Pydantic schemas.
 */

// ── Task Status ──────────────────────────────────────────────────────

export enum TaskStatus {
    PENDING = 'pending',
    REVIEWING = 'reviewing',
    SUBMITTED = 'submitted',
    DONE = 'done',
    FAILED = 'failed',
}

// ── AI Parse Result ──────────────────────────────────────────────────

export interface ParsedItem {
    raw_name: string;
    quantity: number | null;
    unit: string | null;
    suggest_sku_id: string | null;
    suggest_sku_name: string | null;
    confidence: number;
    unit_price: number | null;
    note: string | null;
}

export interface AIParseResult {
    items: ParsedItem[];
    raw_text: string;
    receive_time: string | null;
    receive_date: string | null;
}

// ── Human Edit Result ────────────────────────────────────────────────

export interface HumanEditItem {
    sku_id: string;
    sku_name: string;
    quantity: number;
    unit: string;
    unit_price: number | null;
    note: string | null;
}

export interface HumanEditResult {
    items: HumanEditItem[];
}

// ── Task ─────────────────────────────────────────────────────────────

export interface OrderTask {
    id: string;
    source_event_id: string;
    group_id: string;
    user_id: string;
    message_type: 'text' | 'image';
    raw_text: string | null;
    raw_media_url: string | null;
    ai_result_json: AIParseResult | null;
    human_result_json: HumanEditResult | null;
    status: TaskStatus;
    openapi_order_id: string | null;
    error_message: string | null;
    created_at: string;
    updated_at: string;
}

// ── API Responses ────────────────────────────────────────────────────

export interface TaskListResponse {
    items: OrderTask[];
    total: number;
    page: number;
    page_size: number;
}

// ── API Requests ─────────────────────────────────────────────────────

export interface TaskUpdateRequest {
    human_result?: HumanEditResult;
    status?: TaskStatus;
}

export interface TaskConfirmRequest {
    human_result: HumanEditResult;
    receive_begin_time?: string;
    receive_end_time?: string;
}
