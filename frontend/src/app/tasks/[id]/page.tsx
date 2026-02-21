'use client';

import React, { useCallback, useEffect, useState } from 'react';
import { useParams, useRouter } from 'next/navigation';
import {
    Button,
    Card,
    Col,
    Descriptions,
    Divider,
    Form,
    Image,
    Input,
    InputNumber,
    Row,
    Space,
    Spin,
    Tag,
    Typography,
    App,
    Popconfirm,
    Empty,
} from 'antd';
import {
    ArrowLeftOutlined,
    CheckOutlined,
    DeleteOutlined,
    PlusOutlined,
} from '@ant-design/icons';
import dayjs from 'dayjs';

import type { HumanEditItem, OrderTask, ParsedItem } from '@/types';
import { TaskStatus } from '@/types';
import { confirmTask, fetchTask, updateTask } from '@/services/api';

const { Title, Text } = Typography;

const STATUS_TAG_CONFIG: Record<TaskStatus, { color: string; label: string }> = {
    [TaskStatus.PENDING]: { color: 'gold', label: '待审核' },
    [TaskStatus.REVIEWING]: { color: 'blue', label: '审核中' },
    [TaskStatus.SUBMITTED]: { color: 'cyan', label: '已下单' },
    [TaskStatus.DONE]: { color: 'green', label: '已完成' },
    [TaskStatus.FAILED]: { color: 'red', label: '失败' },
};

function confidenceColor(c: number): string {
    if (c >= 0.85) return '#52c41a';
    if (c >= 0.6) return '#faad14';
    return '#ff4d4f';
}

function formatPrice(price: number | null | undefined): string {
    if (price == null) return '-';
    return `¥${price.toFixed(2)}`;
}

export default function TaskDetailPage() {
    const params = useParams();
    const router = useRouter();
    const { message } = App.useApp();

    const taskId = typeof params.id === 'string' ? params.id : '';

    const [task, setTask] = useState<OrderTask | null>(null);
    const [loading, setLoading] = useState(true);
    const [submitting, setSubmitting] = useState(false);
    const [editItems, setEditItems] = useState<HumanEditItem[]>([]);

    const loadTask = useCallback(async () => {
        if (!taskId) return;
        setLoading(true);
        try {
            const result = await fetchTask(taskId);
            setTask(result);

            // Initialize edit items from human_result or ai_result
            if (result.human_result_json?.items?.length) {
                setEditItems(result.human_result_json.items);
            } else if (result.ai_result_json?.items?.length) {
                setEditItems(
                    result.ai_result_json.items.map((item: ParsedItem) => ({
                        sku_id: item.suggest_sku_id ?? '',
                        sku_name: item.suggest_sku_name ?? item.raw_name,
                        quantity: item.quantity ?? 0,
                        unit: item.unit ?? '斤',
                        unit_price: item.unit_price ?? null,
                        note: item.note ?? null,
                    })),
                );
            }
        } catch (err) {
            const errorMsg = err instanceof Error ? err.message : '加载失败';
            void message.error(errorMsg);
        } finally {
            setLoading(false);
        }
    }, [taskId, message]);

    useEffect(() => {
        void loadTask();
    }, [loadTask]);

    const handleSave = async () => {
        setSubmitting(true);
        try {
            const result = await updateTask(taskId, {
                human_result: { items: editItems },
                status: TaskStatus.REVIEWING,
            });
            setTask(result);
            void message.success('保存成功');
        } catch (err) {
            const errorMsg = err instanceof Error ? err.message : '保存失败';
            void message.error(errorMsg);
        } finally {
            setSubmitting(false);
        }
    };

    const handleConfirm = async () => {
        if (editItems.length === 0) {
            void message.warning('请至少添加一个商品');
            return;
        }
        setSubmitting(true);
        try {
            // Build receive times from AI result or defaults
            const aiDate = task?.ai_result_json?.receive_date;
            let targetDate = aiDate;
            if (!targetDate) {
                const tomorrow = new Date();
                tomorrow.setDate(tomorrow.getDate() + 1);
                targetDate = tomorrow.toISOString().split('T')[0];
            }

            const result = await confirmTask(taskId, {
                human_result: { items: editItems },
                receive_begin_time: `${targetDate} 06:00:00`,
                receive_end_time: `${targetDate} 22:00:00`,
            });
            setTask(result);
            if (result.status === TaskStatus.SUBMITTED) {
                void message.success(`下单成功！订单号: ${result.openapi_order_id || '-'}`);
            } else if (result.status === TaskStatus.FAILED) {
                void message.error(result.error_message || '下单失败');
            }
        } catch (err) {
            const errorMsg = err instanceof Error ? err.message : '下单失败';
            void message.error(errorMsg);
        } finally {
            setSubmitting(false);
        }
    };

    const updateItem = (index: number, field: keyof HumanEditItem, value: string | number | null) => {
        setEditItems((prev) =>
            prev.map((item, i) => (i === index ? { ...item, [field]: value } : item)),
        );
    };

    const removeItem = (index: number) => {
        setEditItems((prev) => prev.filter((_, i) => i !== index));
    };

    const addItem = () => {
        setEditItems((prev) => [
            ...prev,
            { sku_id: '', sku_name: '', quantity: 1, unit: '斤', unit_price: null, note: null },
        ]);
    };

    // Calculate grand total
    const grandTotal = editItems.reduce((sum, item) => {
        if (item.unit_price != null && item.quantity > 0) {
            return sum + item.unit_price * item.quantity;
        }
        return sum;
    }, 0);

    if (loading) {
        return (
            <div style={{ textAlign: 'center', padding: 80 }}>
                <Spin size="large" />
            </div>
        );
    }

    if (!task) {
        return <Empty description="任务不存在" />;
    }

    const statusConfig = STATUS_TAG_CONFIG[task.status];
    const isEditable = task.status === TaskStatus.PENDING || task.status === TaskStatus.REVIEWING;

    return (
        <div>
            {/* Header */}
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <Space>
                    <Button icon={<ArrowLeftOutlined />} onClick={() => router.push('/tasks')}>
                        返回
                    </Button>
                    <Title level={3} style={{ margin: 0 }}>任务详情</Title>
                    <Tag color={statusConfig.color}>{statusConfig.label}</Tag>
                </Space>
                {isEditable && (
                    <Space>
                        <Button onClick={() => void handleSave()} loading={submitting}>
                            保存
                        </Button>
                        <Popconfirm
                            title="确认下单？"
                            description="将使用当前编辑的商品列表创建订单"
                            onConfirm={() => void handleConfirm()}
                        >
                            <Button type="primary" icon={<CheckOutlined />} loading={submitting}>
                                确认下单
                            </Button>
                        </Popconfirm>
                    </Space>
                )}
            </div>

            <Divider />

            <Row gutter={24}>
                {/* Left: Original message */}
                <Col xs={24} lg={10}>
                    <Card title="原始消息" size="small">
                        <Descriptions column={1} size="small">
                            <Descriptions.Item label="来源事件ID">
                                <Text code copyable>{task.source_event_id}</Text>
                            </Descriptions.Item>
                            <Descriptions.Item label="群组ID">{task.group_id}</Descriptions.Item>
                            <Descriptions.Item label="用户ID">{task.user_id}</Descriptions.Item>
                            <Descriptions.Item label="消息类型">
                                <Tag>{task.message_type === 'image' ? '图片' : '文本'}</Tag>
                            </Descriptions.Item>
                            <Descriptions.Item label="创建时间">
                                {dayjs(task.created_at).format('YYYY-MM-DD HH:mm:ss')}
                            </Descriptions.Item>
                            {task.ai_result_json?.receive_time && (
                                <Descriptions.Item label="AI 识别收货时间">
                                    {task.ai_result_json.receive_time}
                                    {task.ai_result_json.receive_date && (
                                        <Tag color="blue" style={{ marginLeft: 8 }}>
                                            {task.ai_result_json.receive_date}
                                        </Tag>
                                    )}
                                </Descriptions.Item>
                            )}
                            {task.openapi_order_id && (
                                <Descriptions.Item label="观麦订单号">
                                    <Text code copyable>{task.openapi_order_id}</Text>
                                </Descriptions.Item>
                            )}
                            {task.error_message && (
                                <Descriptions.Item label="错误信息">
                                    <Text type="danger">{task.error_message}</Text>
                                </Descriptions.Item>
                            )}
                        </Descriptions>

                        {task.raw_text && (
                            <>
                                <Divider plain>原始文本</Divider>
                                <div
                                    style={{
                                        background: '#fafafa',
                                        padding: 12,
                                        borderRadius: 8,
                                        whiteSpace: 'pre-wrap',
                                        fontSize: 14,
                                    }}
                                >
                                    {task.raw_text}
                                </div>
                            </>
                        )}

                        {task.raw_media_url && (
                            <>
                                <Divider plain>原始图片</Divider>
                                <Image
                                    src={task.raw_media_url.startsWith('/') ? `http://localhost:8000${task.raw_media_url}` : task.raw_media_url}
                                    alt="原始图片"
                                    style={{ maxWidth: '100%' }}
                                />
                            </>
                        )}

                        {task.ai_result_json && task.ai_result_json.items.length > 0 && (
                            <>
                                <Divider plain>AI 识别结果</Divider>
                                <div style={{ fontSize: 12, color: '#999', marginBottom: 4, display: 'flex', justifyContent: 'space-between', padding: '0 4px' }}>
                                    <span>商品</span>
                                    <span>单价 / 置信度</span>
                                </div>
                                {task.ai_result_json.items.map((item: ParsedItem, idx: number) => (
                                    <div
                                        key={idx}
                                        style={{
                                            display: 'flex',
                                            justifyContent: 'space-between',
                                            padding: '4px 0',
                                            borderBottom: '1px solid #f0f0f0',
                                        }}
                                    >
                                        <span>
                                            {item.raw_name}
                                            {item.quantity != null && ` ${item.quantity}`}
                                            {item.unit && item.unit}
                                        </span>
                                        <Space size={4}>
                                            {item.unit_price != null && (
                                                <Tag color="geekblue">{formatPrice(item.unit_price)}</Tag>
                                            )}
                                            <Tag color={confidenceColor(item.confidence)}>
                                                {(item.confidence * 100).toFixed(0)}%
                                            </Tag>
                                        </Space>
                                    </div>
                                ))}
                                {/* AI result total */}
                                {(() => {
                                    const aiTotal = task.ai_result_json.items.reduce((sum, item) => {
                                        if (item.unit_price != null && item.quantity != null) {
                                            return sum + item.unit_price * item.quantity;
                                        }
                                        return sum;
                                    }, 0);
                                    return aiTotal > 0 ? (
                                        <div style={{ textAlign: 'right', marginTop: 8, fontWeight: 600 }}>
                                            预估合计: <Text type="warning" strong>{formatPrice(aiTotal)}</Text>
                                        </div>
                                    ) : null;
                                })()}
                            </>
                        )}
                    </Card>
                </Col>

                {/* Right: Editable order items */}
                <Col xs={24} lg={14}>
                    <Card
                        title="订单商品（可编辑）"
                        size="small"
                        extra={
                            isEditable && (
                                <Button size="small" icon={<PlusOutlined />} onClick={addItem}>
                                    添加商品
                                </Button>
                            )
                        }
                    >
                        {editItems.length === 0 ? (
                            <Empty description="暂无商品" />
                        ) : (
                            <Form layout="vertical">
                                {editItems.map((item, idx) => (
                                    <div
                                        key={idx}
                                        style={{
                                            display: 'flex',
                                            gap: 8,
                                            marginBottom: 12,
                                            padding: 12,
                                            background: '#fafafa',
                                            borderRadius: 8,
                                            alignItems: 'flex-end',
                                        }}
                                    >
                                        <Form.Item label="SKU ID" style={{ flex: 1, marginBottom: 0 }}>
                                            <Input
                                                value={item.sku_id}
                                                onChange={(e) => updateItem(idx, 'sku_id', e.target.value)}
                                                placeholder="SKU ID"
                                                disabled={!isEditable}
                                            />
                                        </Form.Item>
                                        <Form.Item label="商品名" style={{ flex: 2, marginBottom: 0 }}>
                                            <Input
                                                value={item.sku_name}
                                                onChange={(e) => updateItem(idx, 'sku_name', e.target.value)}
                                                placeholder="商品名称"
                                                disabled={!isEditable}
                                            />
                                        </Form.Item>
                                        <Form.Item label="数量" style={{ flex: 1, marginBottom: 0 }}>
                                            <InputNumber
                                                value={item.quantity}
                                                onChange={(v) => updateItem(idx, 'quantity', v ?? 0)}
                                                min={0.01}
                                                style={{ width: '100%' }}
                                                disabled={!isEditable}
                                            />
                                        </Form.Item>
                                        <Form.Item label="单位" style={{ width: 70, marginBottom: 0 }}>
                                            <Input
                                                value={item.unit}
                                                onChange={(e) => updateItem(idx, 'unit', e.target.value)}
                                                placeholder="斤"
                                                disabled={!isEditable}
                                            />
                                        </Form.Item>
                                        <Form.Item label="单价" style={{ width: 100, marginBottom: 0 }}>
                                            <InputNumber
                                                value={item.unit_price}
                                                onChange={(v) => updateItem(idx, 'unit_price', v)}
                                                min={0}
                                                step={0.01}
                                                prefix="¥"
                                                style={{ width: '100%' }}
                                                disabled={!isEditable}
                                            />
                                        </Form.Item>
                                        <Form.Item label="小计" style={{ width: 80, marginBottom: 0 }}>
                                            <Text strong style={{ lineHeight: '32px', display: 'block' }}>
                                                {item.unit_price != null && item.quantity > 0
                                                    ? formatPrice(item.unit_price * item.quantity)
                                                    : '-'}
                                            </Text>
                                        </Form.Item>
                                        {isEditable && (
                                            <Button
                                                danger
                                                icon={<DeleteOutlined />}
                                                onClick={() => removeItem(idx)}
                                                style={{ marginBottom: 0 }}
                                            />
                                        )}
                                    </div>
                                ))}

                                {/* Grand total */}
                                <div
                                    style={{
                                        display: 'flex',
                                        justifyContent: 'flex-end',
                                        padding: '12px 16px',
                                        background: '#f6ffed',
                                        borderRadius: 8,
                                        border: '1px solid #b7eb8f',
                                    }}
                                >
                                    <Space size={16}>
                                        <Text>共 {editItems.length} 项商品</Text>
                                        <Text strong style={{ fontSize: 16 }}>
                                            合计: <Text type="success" strong style={{ fontSize: 18 }}>{formatPrice(grandTotal)}</Text>
                                        </Text>
                                    </Space>
                                </div>
                            </Form>
                        )}

                        {task.openapi_order_id && (
                            <>
                                <Divider />
                                <Descriptions>
                                    <Descriptions.Item label="观麦订单号">
                                        <Text code>{task.openapi_order_id}</Text>
                                    </Descriptions.Item>
                                </Descriptions>
                            </>
                        )}

                        {task.error_message && (
                            <>
                                <Divider />
                                <Text type="danger">{task.error_message}</Text>
                            </>
                        )}
                    </Card>
                </Col>
            </Row>
        </div>
    );
}
