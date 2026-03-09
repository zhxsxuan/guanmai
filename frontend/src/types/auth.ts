/**
 * Auth types for the frontend.
 */

export interface LoginRequest {
    merchant_name: string;
    username: string;
    password: string;
}

export interface RegisterRequest {
    merchant_name: string;
    username: string;
    password: string;
    display_name: string;
}

export interface TokenResponse {
    access_token: string;
    token_type: string;
}

export interface UserInfo {
    id: string;
    merchant_id: string;
    merchant_name: string;
    username: string;
    display_name: string;
    role: string;
}

export interface OperatorCreateRequest {
    username: string;
    password: string;
    display_name: string;
}

export interface OperatorInfo {
    id: string;
    username: string;
    display_name: string;
    role: string;
    is_active: boolean;
    created_at: string;
}

export interface GroupBindingCreateRequest {
    wx_group_id: string;
    wx_group_name: string;
    gm_customer_id?: string;
    gm_customer_name?: string;
    salemenu_ids?: string[];
    store_mappings?: Record<string, string>;
    reviewer_user_ids?: string[];
}

export interface GroupBindingInfo {
    id: string;
    wx_group_id: string;
    wx_group_name: string;
    gm_customer_id?: string;
    gm_customer_name?: string;
    salemenu_ids?: string[];
    store_mappings?: Record<string, string>;
    reviewer_user_ids?: string[];
    created_at: string;
}

export interface GroupBindingUpdateRequest {
    wx_group_name?: string;
    gm_customer_id?: string | null;
    gm_customer_name?: string | null;
    salemenu_ids?: string[];
    store_mappings?: Record<string, string>;
    reviewer_user_ids?: string[];
}

// ── SSO types ────────────────────────────────────────────────────────

export interface QuotaInfo {
    available_quota: number;
    is_active: boolean;
    name: string;
}


export interface AdminMerchantInfo {
    id: string;
    name: string;
    gm_station_id?: string;
    gm_group_id?: string;
    yjy_access_key?: string;
    yjy_robot_key?: string;
    quota_used: number;
    total_quota: number;
    upstream_quota?: number | null;
    upstream_quota_error?: string | null;
    is_active: boolean;
    created_at: string;
}


export interface AdminMerchantCreate {
    name: string;
    gm_station_id?: string;
    gm_group_id?: string;
    gm_appid?: string;
    gm_secret?: string;
    yjy_access_key?: string;
    yjy_access_secret?: string;
    yjy_robot_key?: string;
    total_quota: number;
}


export interface AdminMerchantUpdate {
    name?: string;
    gm_station_id?: string;
    gm_appid?: string;
    gm_secret?: string;
    yjy_access_key?: string;
    yjy_access_secret?: string;
    yjy_robot_key?: string;
    total_quota?: number;
    is_active?: boolean;
}

export interface GmSsoResponse {
    access_token: string;
    token_type: string;
    user: UserInfo;
    quota: QuotaInfo;
}

