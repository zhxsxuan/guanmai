/**
 * Auth types for the frontend.
 */

export interface LoginRequest {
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
}

export interface GroupBindingInfo {
    id: string;
    wx_group_id: string;
    wx_group_name: string;
    gm_customer_id?: string;
    gm_customer_name?: string;
    salemenu_ids?: string[];
    store_mappings?: Record<string, string>;
    created_at: string;
}
