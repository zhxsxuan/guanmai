export interface TestAgentGroupOption {
    wx_group_id: string;
    wx_group_name: string;
    gm_customer_id?: string | null;
    gm_customer_name?: string | null;
}

export interface TestAgentSendMessageRequest {
    group_id: string;
    user_id: string;
    content: string;
}

export interface TestAgentSendMessageResponse {
    reply: string | null;
    created_at: string;
}

export interface TestAgentSendImageResponse {
    task_id: string;
    status: string;
    message: string;
    created_at: string;
}

export interface TestAgentChatMessage {
    role: string;
    content: string;
}

export interface TestAgentTaskItem {
    id: string;
    status: string;
    created_at: string;
    updated_at: string;
    raw_text: string | null;
}
