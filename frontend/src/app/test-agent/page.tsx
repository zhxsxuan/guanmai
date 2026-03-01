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

const { Title, Paragraph, Text } = Typography;
const { TextArea } = Input;

const STATUS_COLOR: Record<string, string> = {
    pending: 'gold',
    pending_manual_sku: 'purple',
    pending_manual_store: 'magenta',
    reviewing: 'blue',
    submitted: 'cyan',
    done: 'green',
    failed: 'red',
};

export default function TestAgentPage() {
    const router = useRouter();
    const { message } = App.useApp();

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
            void message.error(err instanceof Error ? err.message : 'Failed to load groups.');
        });
    }, [loadBase, message]);

    useEffect(() => {
        loadData().catch((err) => {
            void message.error(err instanceof Error ? err.message : 'Failed to load test data.');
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
                void message.success('Agent replied.');
            } else {
                void message.info('Message accepted, no direct reply.');
            }
            await loadData();
        } catch (err) {
            void message.error(err instanceof Error ? err.message : 'Send failed.');
        } finally {
            setSending(false);
        }
    }, [canQuery, groupId, input, loadData, message, userId]);

    const handleFileSelect = useCallback((e: React.ChangeEvent<HTMLInputElement>) => {
        const file = e.target.files?.[0];
        if (!file) return;

        // Validate file type
        if (!file.type.startsWith('image/')) {
            void message.error('Please select an image file.');
            return;
        }

        // Validate size (10MB max)
        if (file.size > 10 * 1024 * 1024) {
            void message.error('Image must be smaller than 10MB.');
            return;
        }

        if (previewUrl) URL.revokeObjectURL(previewUrl);
        setPreviewFile(file);
        setPreviewUrl(URL.createObjectURL(file));

        // Reset input so the same file can be re-selected
        e.target.value = '';
    }, [message, previewUrl]);

    const clearPreview = useCallback(() => {
        if (previewUrl) URL.revokeObjectURL(previewUrl);
        setPreviewFile(null);
        setPreviewUrl(null);
    }, [previewUrl]);

    const onSendImage = useCallback(async () => {
        if (!previewFile) return;
        if (!canQuery) {
            void message.warning('Select group and user first.');
            return;
        }

        setUploadingImage(true);
        try {
            const result = await sendTestAgentImage(groupId, userId.trim(), previewFile);
            void message.success(result.message);
            clearPreview();
            await loadData();
        } catch (err) {
            void message.error(err instanceof Error ? err.message : 'Image upload failed.');
        } finally {
            setUploadingImage(false);
        }
    }, [canQuery, clearPreview, groupId, loadData, message, previewFile, userId]);

    const taskColumns: ColumnsType<TestAgentTaskItem> = [
        {
            title: 'Status',
            dataIndex: 'status',
            width: 140,
            render: (status: string) => <Tag color={STATUS_COLOR[status] ?? 'default'}>{status}</Tag>,
        },
        {
            title: 'Created',
            dataIndex: 'created_at',
            width: 180,
            render: (v: string) => dayjs(v).format('YYYY-MM-DD HH:mm:ss'),
        },
        {
            title: 'Raw Text',
            dataIndex: 'raw_text',
            ellipsis: true,
        },
        {
            title: 'Action',
            dataIndex: 'id',
            width: 90,
            render: (id: string) => (
                <Button type="link" onClick={() => router.push(`/tasks/${id}`)}>
                    Open
                </Button>
            ),
        },
    ];

    return (
        <div>
            <Title level={3} style={{ marginTop: 0 }}>Test Agent Console</Title>
            <Paragraph type="secondary">
                Send text or images as a simulated WeChat user. Text replies appear immediately.
                Image orders go through OCR → AI parsing and create tasks in the review dashboard.
            </Paragraph>
            <Paragraph type="secondary">
                For your timeout flow: complete 2 rounds, then keep silent for 40 seconds.
                A new <Text code>reviewing</Text> task should appear automatically.
            </Paragraph>

            <Card size="small" style={{ marginBottom: 16 }}>
                <Space wrap>
                    <Select
                        style={{ width: 320 }}
                        placeholder="Select bound group"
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
                        placeholder="Simulated user id"
                    />
                    <Button
                        icon={<ReloadOutlined />}
                        loading={loading}
                        onClick={() => {
                            loadData().catch((err) => {
                                void message.error(err instanceof Error ? err.message : 'Refresh failed.');
                            });
                        }}
                    >
                        Refresh
                    </Button>
                </Space>
            </Card>

            <Row gutter={16}>
                <Col xs={24} xl={12}>
                    <Card title="Conversation">
                        <List
                            bordered
                            size="small"
                            style={{ marginBottom: 12, height: 360, overflow: 'auto' }}
                            dataSource={chat}
                            locale={{ emptyText: 'No messages yet.' }}
                            renderItem={(item) => (
                                <List.Item>
                                    <Text strong>{item.role === 'assistant' ? 'Bot' : 'User'}: </Text>
                                    <Text style={{ whiteSpace: 'pre-wrap' }}>{item.content}</Text>
                                </List.Item>
                            )}
                        />

                        {/* Text input area */}
                        <Space.Compact style={{ width: '100%' }}>
                            <TextArea
                                value={input}
                                onChange={(e) => setInput(e.target.value)}
                                placeholder="Type message, e.g. 买3斤猪肉, 改土豆为5斤..."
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
                                Send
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
                                                Send Image
                                            </Button>
                                            <Button onClick={clearPreview}>
                                                Cancel
                                            </Button>
                                            <Button
                                                icon={<PictureOutlined />}
                                                onClick={() => fileInputRef.current?.click()}
                                            >
                                                Change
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
                                            Click to select an image for order parsing test
                                        </Text>
                                    </div>
                                </div>
                            )}
                        </div>
                    </Card>
                </Col>

                <Col xs={24} xl={12}>
                    <Card title="Related Tasks">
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
        </div>
    );
}
