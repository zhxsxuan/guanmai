'use client';

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import {
    App,
    Button,
    Card,
    Col,
    Image,
    Input,
    List,
    Row,
    Select,
    Space,
    Table,
    Tag,
    Tooltip,
    Typography,
    Upload,
} from 'antd';
import {
    FileImageOutlined,
    PictureOutlined,
    ReloadOutlined,
    SendOutlined,
} from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import dayjs from 'dayjs';

import {
    fetchTestAgentChat,
    fetchTestAgentGroups,
    fetchTestAgentTasks,
    sendTestAgentImage,
    sendTestAgentMessage,
} from '@/services/api';
import type {
    TestAgentChatMessage,
    TestAgentGroupOption,
    TestAgentTaskItem,
} from '@/types/test-agent';
import { useAuth } from '@/contexts/AuthContext';

const { Title, Paragraph, Text } = Typography;
const { TextArea } = Input;

const STATUS_COLOR: Record<string, string> = {
    pending: 'gold',
    done: 'green',
    failed: 'red',
};

export default function ManualOrderPage() {
    const router = useRouter();
    const { message } = App.useApp();
    const { user } = useAuth();

    // Prevent access for super_admin
    useEffect(() => {
        if (user && user.role === 'super_admin') {
            void message.warning('超级管理员无权限访问此页面');
            router.replace('/');
        }
    }, [user, router, message]);

    const [groups, setGroups] = useState<TestAgentGroupOption[]>([]);
    const [groupId, setGroupId] = useState('');
    const [userId, setUserId] = useState('tester');
    const [input, setInput] = useState('');
    const [chat, setChat] = useState<TestAgentChatMessage[]>([]);
    const [tasks, setTasks] = useState<TestAgentTaskItem[]>([]);
    const [sending, setSending] = useState(false);
    const [loading, setLoading] = useState(false);
    const [uploadingImage, setUploadingImage] = useState(false);

    // Image preview
    const [previewFile, setPreviewFile] = useState<File | null>(null);
    const [previewUrl, setPreviewUrl] = useState<string | null>(null);
    const fileInputRef = useRef<HTMLInputElement>(null);

    const canQuery = useMemo(() => Boolean(groupId.trim() && userId.trim()), [groupId, userId]);

    const loadBase = useCallback(async () => {
        const allGroups = await fetchTestAgentGroups();
        setGroups(allGroups);
        if (!groupId && allGroups.length > 0) {
            setGroupId(allGroups[0].wx_group_id);
        }
    }, [groupId]);

    const loadData = useCallback(async () => {
        if (!canQuery) return;
        setLoading(true);
        try {
            const [chatData, taskData] = await Promise.all([
                fetchTestAgentChat({ group_id: groupId, user_id: userId, limit: 50 }),
                fetchTestAgentTasks({ group_id: groupId, user_id: userId, limit: 20 }),
            ]);
            setChat(chatData);
            setTasks(taskData);
        } finally {
            setLoading(false);
        }
    }, [canQuery, groupId, userId]);

    useEffect(() => {
        loadBase().catch((err) => {
            void message.error(err instanceof Error ? err.message : '加载群列表失败');
        });
    }, [loadBase, message]);

    useEffect(() => {
        loadData().catch((err) => {
            void message.error(err instanceof Error ? err.message : '加载数据失败');
        });
    }, [loadData, message]);

    useEffect(() => {
        if (!canQuery) return;
        const timer = window.setInterval(() => {
            if (!document.hidden) {
                loadData().catch(() => undefined);
            }
        }, 15000);
        return () => window.clearInterval(timer);
    }, [canQuery, loadData]);

    // Clean up preview URL on unmount or change
    useEffect(() => {
        return () => {
            if (previewUrl) URL.revokeObjectURL(previewUrl);
        };
    }, [previewUrl]);

    const onSend = useCallback(async () => {
        const content = input.trim();
        if (!content) return;
        if (!canQuery) {
            void message.warning('Select group and user first.');
            return;
        }

        setSending(true);
        try {
            const result = await sendTestAgentMessage({
                group_id: groupId,
                user_id: userId.trim(),
                content,
            });

            setInput('');
            if (result.reply) {
                void message.success('AI 已回复');
            } else {
                void message.info('消息已发送，无直接回复');
            }
            await loadData();
        } catch (err) {
            void message.error(err instanceof Error ? err.message : '发送失败');
        } finally {
            setSending(false);
        }
    }, [canQuery, groupId, input, loadData, message, userId]);

    const handleFileSelect = useCallback((e: React.ChangeEvent<HTMLInputElement>) => {
        const file = e.target.files?.[0];
        if (!file) return;

        // Validate file type
        if (!file.type.startsWith('image/')) {
            void message.error('请选择一张图片');
            return;
        }

        // Validate size (10MB max)
        if (file.size > 10 * 1024 * 1024) {
            void message.error('图片大小不能超过 10MB');
            return;
        }

        if (previewUrl) URL.revokeObjectURL(previewUrl);
        setPreviewFile(file);
        setPreviewUrl(URL.createObjectURL(file));

        // Reset input so the same file can be re-selected
        e.target.value = '';
    }, [message, previewUrl]);

    // Handle paste image from clipboard
    const handlePaste = useCallback((e: ClipboardEvent) => {
        const items = e.clipboardData?.items;
        if (!items) return;
        for (let i = 0; i < items.length; i++) {
            if (items[i].type.startsWith('image/')) {
                const file = items[i].getAsFile();
                if (!file) continue;
                if (file.size > 10 * 1024 * 1024) {
                    void message.error('图片大小不能超过 10MB');
                    return;
                }
                e.preventDefault();
                if (previewUrl) URL.revokeObjectURL(previewUrl);
                setPreviewFile(file);
                setPreviewUrl(URL.createObjectURL(file));
                void message.success('已粘贴图片');
                return;
            }
        }
    }, [message, previewUrl]);

    useEffect(() => {
        document.addEventListener('paste', handlePaste);
        return () => document.removeEventListener('paste', handlePaste);
    }, [handlePaste]);

    const clearPreview = useCallback(() => {
        if (previewUrl) URL.revokeObjectURL(previewUrl);
        setPreviewFile(null);
        setPreviewUrl(null);
    }, [previewUrl]);

    const onSendImage = useCallback(async () => {
        if (!previewFile) return;
        if (!canQuery) {
            void message.warning('请先选择群和用户');
            return;
        }

        setUploadingImage(true);
        try {
            const result = await sendTestAgentImage(groupId, userId.trim(), previewFile);
            void message.success(result.message);
            clearPreview();
            await loadData();
        } catch (err) {
            void message.error(err instanceof Error ? err.message : '图片上传失败');
        } finally {
            setUploadingImage(false);
        }
    }, [canQuery, clearPreview, groupId, loadData, message, previewFile, userId]);

    const taskColumns: ColumnsType<TestAgentTaskItem> = [
        {
            title: '状态',
            dataIndex: 'status',
            width: 140,
            render: (status: string) => <Tag color={STATUS_COLOR[status] ?? 'default'}>{status}</Tag>,
        },
        {
            title: '创建时间',
            dataIndex: 'created_at',
            width: 180,
            render: (v: string) => dayjs(v).format('YYYY-MM-DD HH:mm:ss'),
        },
        {
            title: '原始内容',
            dataIndex: 'raw_text',
            ellipsis: true,
        },
        {
            title: '操作',
            dataIndex: 'id',
            width: 90,
            render: (id: string) => (
                <Button type="link" onClick={() => router.push(`/tasks/${id}`)}>
                    查看
                </Button>
            ),
        },
    ];

    return (
        <div>
            <Title level={3} style={{ marginTop: 0 }}>手动录单</Title>
            <Paragraph type="secondary">
                当微信机器人不可用时，可通过此页面手动录入订单。支持文字和图片两种方式：
                文字消息会由 AI 自动解析并生成审核任务，图片会经过 OCR 识别后解析为订单。
            </Paragraph>

            <Card size="small" style={{ marginBottom: 16 }}>
                <Space wrap>
                    <Select
                        style={{ width: 320 }}
                        placeholder="选择微信群"
                        value={groupId || undefined}
                        onChange={setGroupId}
                        options={groups.map((g) => ({
                            value: g.wx_group_id,
                            label: `${g.wx_group_name || g.wx_group_id} (${g.wx_group_id})`,
                        }))}
                    />
                    <Input
                        style={{ width: 200 }}
                        value={userId}
                        onChange={(e) => setUserId(e.target.value)}
                        placeholder="用户 ID"
                    />
                    <Button
                        icon={<ReloadOutlined />}
                        loading={loading}
                        onClick={() => {
                            loadData().catch((err) => {
                                void message.error(err instanceof Error ? err.message : '刷新失败');
                            });
                        }}
                    >
                        刷新
                    </Button>
                </Space>
            </Card>

            <Row gutter={16}>
                <Col xs={24} xl={12}>
                    <Card title="对话记录">
                        <List
                            bordered
                            size="small"
                            style={{ marginBottom: 12, height: 360, overflow: 'auto' }}
                            dataSource={chat}
                            locale={{ emptyText: '暂无消息' }}
                            renderItem={(item) => (
                                <List.Item>
                                    <Text strong>{item.role === 'assistant' ? 'AI' : '用户'}: </Text>
                                    <Text style={{ whiteSpace: 'pre-wrap' }}>{item.content}</Text>
                                </List.Item>
                            )}
                        />

                        {/* Text input area */}
                        <Space.Compact style={{ width: '100%' }}>
                            <TextArea
                                value={input}
                                onChange={(e) => setInput(e.target.value)}
                                placeholder="输入订单内容，如：买 3 斤猪肉、改土豆为 5 斤..."
                                autoSize={{ minRows: 2, maxRows: 4 }}
                                onPressEnter={(e) => {
                                    if (!e.shiftKey) {
                                        e.preventDefault();
                                        void onSend();
                                    }
                                }}
                            />
                            <Button
                                type="primary"
                                icon={<SendOutlined />}
                                loading={sending}
                                onClick={() => void onSend()}
                            >
                                发送
                            </Button>
                        </Space.Compact>

                        {/* Image upload area */}
                        <div style={{
                            marginTop: 12,
                            padding: 12,
                            border: '1px dashed #d9d9d9',
                            borderRadius: 8,
                            background: '#fafafa',
                        }}>
                            <input
                                ref={fileInputRef}
                                type="file"
                                accept="image/*"
                                style={{ display: 'none' }}
                                onChange={handleFileSelect}
                            />

                            {previewUrl ? (
                                <div>
                                    <div style={{
                                        display: 'flex',
                                        alignItems: 'center',
                                        gap: 8,
                                        marginBottom: 8,
                                    }}>
                                        <FileImageOutlined style={{ color: '#1890ff' }} />
                                        <Text strong>{previewFile?.name}</Text>
                                        <Text type="secondary">
                                            ({((previewFile?.size ?? 0) / 1024).toFixed(1)} KB)
                                        </Text>
                                    </div>
                                    <div style={{
                                        marginBottom: 8,
                                        maxHeight: 200,
                                        overflow: 'hidden',
                                        borderRadius: 6,
                                        border: '1px solid #e8e8e8',
                                        display: 'inline-block',
                                    }}>
                                        <Image
                                            src={previewUrl}
                                            alt="Preview"
                                            style={{ maxHeight: 200, objectFit: 'contain' }}
                                            preview={true}
                                        />
                                    </div>
                                    <div>
                                        <Space>
                                            <Button
                                                type="primary"
                                                icon={<SendOutlined />}
                                                loading={uploadingImage}
                                                onClick={() => void onSendImage()}
                                            >
                                                发送图片
                                            </Button>
                                            <Button onClick={clearPreview}>
                                                取消
                                            </Button>
                                            <Button
                                                icon={<PictureOutlined />}
                                                onClick={() => fileInputRef.current?.click()}
                                            >
                                                换一张
                                            </Button>
                                        </Space>
                                    </div>
                                </div>
                            ) : (
                                <div
                                    style={{
                                        textAlign: 'center',
                                        cursor: 'pointer',
                                        padding: '8px 0',
                                    }}
                                    onClick={() => fileInputRef.current?.click()}
                                >
                                    <PictureOutlined style={{ fontSize: 24, color: '#999' }} />
                                    <div style={{ marginTop: 4 }}>
                                        <Text type="secondary">
                                            点击选择图片，或直接 Ctrl+V 粘贴图片
                                        </Text>
                                    </div>
                                </div>
                            )}
                        </div>
                    </Card>
                </Col>

                <Col xs={24} xl={12}>
                    <Card title="相关任务">
                        <Table<TestAgentTaskItem>
                            rowKey="id"
                            columns={taskColumns}
                            dataSource={tasks}
                            loading={loading}
                            pagination={false}
                            scroll={{ y: 520 }}
                        />
                    </Card>
                </Col>
            </Row>
        </div >
    );
}
