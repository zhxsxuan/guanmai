/**
 * Shared TypeScript type definitions for the Guanmai AI Order Assistant.
 */

export enum TaskStatus {
    PENDING = 'pending',
    DONE = 'done',
    FAILED = 'failed',
}

export interface ParsedItem {
    raw_name: string;
    quantity: number | null;
    unit: string | null;
    suggest_sku_id: string | null;
    suggest_sku_name: string | null;
    confidence: number;
    unit_price: number | null;
    sale_unit: string | null;
    unit_warning?: boolean;
    note: string | null;
}

export interface ParsedStore {
    store_name: string;
    items: ParsedItem[];
}

export interface ParsedDateGroup {
    receive_date: string | null;
    store_name: string;
    items: ParsedItem[];
    unmatched_store?: boolean;
}

export interface AIParseResult {
    items: ParsedItem[];
    stores?: ParsedStore[] | null;
    date_groups?: ParsedDateGroup[] | null;
    raw_text: string;
    receive_time: string | null;
    receive_date: string | null;
}

export interface HumanEditItem {
    raw_name?: string;
    sku_id: string;
    sku_name: string;
    quantity: number;
    unit: string;
    unit_price: number | null;
    sale_unit?: string | null;
    unit_warning?: boolean;
    note: string | null;
}

export interface HumanEditStore {
    store_name: string;
    items: HumanEditItem[];
}

export interface HumanDateGroup {
    receive_date: string | null;
    store_name: string;
    items: HumanEditItem[];
    unmatched_store?: boolean;
}

export interface HumanEditResult {
    items: HumanEditItem[];
    stores?: HumanEditStore[] | null;
    date_groups?: HumanDateGroup[] | null;
}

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
    openapi_order_id: string | Record<string, string> | string[] | null;
    error_message: string | null;
    assignee_id?: string | null;
    created_at: string;
    updated_at: string;
}

export interface TaskListResponse {
    items: OrderTask[];
    total: number;
    page: number;
    page_size: number;
}

export interface TaskUpdateRequest {
    human_result?: HumanEditResult;
    status?: TaskStatus;
    assignee_id?: string | null;
}

export interface TaskConfirmRequest {
    human_result: HumanEditResult;
    receive_begin_time?: string;
    receive_end_time?: string;
    group_index?: number;
}

export interface SpuCreateRequest {
    spu_name: string;
    std_unit_name: string;
    pinlei_id: string;
}

export interface SkuCreateRequest {
    salemenu_id: string;
    spu_id?: string;
    sku_name: string;
    sale_price: number;
    sale_unit_name: string;
    pinlei_id?: string;
}
