'use client';

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { useParams, useRouter } from 'next/navigation';
import {
    App,
    Badge,
    Button,
    Card,
    Col,
    Descriptions,
    Divider,
    Empty,
    Form,
    Image,
    Input,
    InputNumber,
    Popconfirm,
    Row,
    Space,
    Spin,
    Table,
    Tag,
    Typography,
} from 'antd';
import { ArrowLeftOutlined, CheckOutlined, DeleteOutlined, PlusOutlined, CalendarOutlined, WarningOutlined } from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import dayjs from 'dayjs';

import type { HumanEditItem, HumanDateGroup, OrderTask, ParsedItem, ParsedDateGroup } from '@/types';
import { TaskStatus } from '@/types';
import { confirmTask, fetchTask, updateTask } from '@/services/api';
import { ManualSkuDialog } from '../components/ManualSkuDialog';

const { Title, Text } = Typography;

const STATUS_TAG_CONFIG: Record<TaskStatus, { color: string; label: string }> = {
    [TaskStatus.PENDING]: { color: 'gold', label: '待审核' },
    [TaskStatus.PENDING_MANUAL_SKU]: { color: 'purple', label: '待补商品' },
    [TaskStatus.PENDING_MANUAL_STORE]: { color: 'magenta', label: '待补门店映射' },
    [TaskStatus.REVIEWING]: { color: 'blue', label: '审核中' },
    [TaskStatus.SUBMITTED]: { color: 'cyan', label: '已提交' },
    [TaskStatus.DONE]: { color: 'green', label: '已完成' },
    [TaskStatus.FAILED]: { color: 'red', label: '失败' },
};

function formatPrice(price: number | null | undefined): string {
    if (price == null) return '-';
    return `¥${price.toFixed(2)}`;
}

function confidenceColor(c: number | null | undefined): string {
    const v = Number(c ?? 0);
    if (v >= 0.85) return 'green';
    if (v >= 0.6) return 'gold';
    if (v > 0) return 'orange';
    return 'default';
}

function formatOpenapiOrderId(v: OrderTask['openapi_order_id']): string {
    if (!v) return '-';
    if (typeof v === 'string') return v;
    if (Array.isArray(v)) return v.join(', ');
    return Object.entries(v).map(([k, val]) => `${k}: ${val}`).join(' | ');
}

function isLikelyCorruptedText(text: string): boolean {
    if (!text) return false;
    const q = (text.match(/\?/g) ?? []).length;
    return q / Math.max(text.length, 1) > 0.2;
}

function rebuildFromDateGroups(groups: ParsedDateGroup[]): string {
    if (!groups.length) return '';
    const lines: string[] = [];
    for (const g of groups) {
        lines.push(`--- ${g.receive_date ?? '未知日期'} / ${g.store_name} ---`);
        for (const item of g.items) {
            lines.push(`  ${item.raw_name || item.suggest_sku_name || '?'}: ${item.quantity ?? '-'}${item.unit ?? ''}`);
        }
    }
    return lines.join('\n');
}

function mapParsedToHumanItem(item: ParsedItem): HumanEditItem {
    return {
        sku_id: item.suggest_sku_id ?? '',
        sku_name: item.suggest_sku_name ?? item.raw_name,
        quantity: item.quantity ?? 0,
        unit: item.unit ?? '斤',
        unit_price: item.unit_price ?? null,
        note: item.note ?? null,
    };
}

function parsedGroupToHumanGroup(g: ParsedDateGroup): HumanDateGroup {
    return {
        receive_date: g.receive_date,
        store_name: g.store_name,
        items: g.items.map(mapParsedToHumanItem),
    };
}

export default function TaskDetailPage() {
    const params = useParams();
    const router = useRouter();
    const { message } = App.useApp();

    const taskId = typeof params.id === 'string' ? params.id : '';

    const [task, setTask] = useState<OrderTask | null>(null);
    const [loading, setLoading] = useState(true);
    const [submitting, setSubmitting] = useState<number | 'all' | null>(null);

    // Unified state: date_groups for multi-date/multi-store, editItems for legacy single
    const [editGroups, setEditGroups] = useState<HumanDateGroup[] | null>(null);
    const [editItems, setEditItems] = useState<HumanEditItem[]>([]);

    const [skuDialogOpen, setSkuDialogOpen] = useState(false);
    const [activeSkuName, setActiveSkuName] = useState('');

    const isEditable = task?.status === TaskStatus.PENDING || task?.status === TaskStatus.REVIEWING;

    const loadTask = useCallback(async () => {
        if (!taskId) return;
        setLoading(true);
        try {
            const result = await fetchTask(taskId);
            setTask(result);

            // Priority: human_result.date_groups > ai_result.date_groups > human_result.stores converted > ai_result.stores converted > items
            if (result.human_result_json?.date_groups?.length) {
                setEditGroups(result.human_result_json.date_groups);
                setEditItems([]);
            } else if (result.ai_result_json?.date_groups?.length) {
                setEditGroups(result.ai_result_json.date_groups.map(parsedGroupToHumanGroup));
                setEditItems([]);
            } else if (result.human_result_json?.stores?.length) {
                // Convert legacy stores to date_groups
                const globalDate = result.ai_result_json?.receive_date ?? null;
                setEditGroups(result.human_result_json.stores.map(s => ({
                    receive_date: globalDate,
                    store_name: s.store_name,
                    items: s.items,
                })));
                setEditItems([]);
            } else if (result.ai_result_json?.stores?.length) {
                const globalDate = result.ai_result_json.receive_date ?? null;
                setEditGroups(result.ai_result_json.stores.map(s => ({
                    receive_date: globalDate,
                    store_name: s.store_name,
                    items: s.items.map(mapParsedToHumanItem),
                })));
                setEditItems([]);
            } else if (result.human_result_json?.items?.length) {
                setEditItems(result.human_result_json.items);
                setEditGroups(null);
            } else if (result.ai_result_json?.items?.length) {
                setEditItems(result.ai_result_json.items.map(mapParsedToHumanItem));
                setEditGroups(null);
            } else {
                setEditItems([]);
                setEditGroups(null);
            }
        } catch (err) {
            void message.error(err instanceof Error ? err.message : '加载任务失败');
        } finally {
            setLoading(false);
        }
    }, [message, taskId]);

    useEffect(() => {
        void loadTask();
    }, [loadTask]);

    // Check if a specific group has been submitted already
    const isGroupSubmitted = useCallback((group: HumanDateGroup): boolean => {
        const orderMap = task?.openapi_order_id;
        if (!orderMap || typeof orderMap !== 'object' || Array.isArray(orderMap)) return false;
        const key = `${group.receive_date ?? ''}/${group.store_name || '默认'}`;
        return key in orderMap;
    }, [task]);

    // ── Group editing ────────────────────────────────────
    const updateGroupItem = (groupIdx: number, itemIdx: number, field: keyof HumanEditItem, value: string | number | null) => {
        setEditGroups(prev => {
            if (!prev) return prev;
            return prev.map((g, gi) => {
                if (gi !== groupIdx) return g;
                return {
                    ...g,
                    items: g.items.map((item, ii) => (ii === itemIdx ? { ...item, [field]: value } : item)),
                };
            });
        });
    };

    const removeGroupItem = (groupIdx: number, itemIdx: number) => {
        setEditGroups(prev => {
            if (!prev) return prev;
            return prev.map((g, gi) => {
                if (gi !== groupIdx) return g;
                return { ...g, items: g.items.filter((_, ii) => ii !== itemIdx) };
            });
        });
    };

    const addGroupItem = (groupIdx: number) => {
        setEditGroups(prev => {
            if (!prev) return prev;
            return prev.map((g, gi) => {
                if (gi !== groupIdx) return g;
                return {
                    ...g,
                    items: [...g.items, { sku_id: '', sku_name: '', quantity: 1, unit: '斤', unit_price: null, note: null }],
                };
            });
        });
    };

    // ── Single-item editing (legacy) ────────────────────────
    const updateSingleItem = (index: number, field: keyof HumanEditItem, value: string | number | null) => {
        setEditItems((prev) => prev.map((item, i) => (i === index ? { ...item, [field]: value } : item)));
    };

    // ── Save (update without submitting) ────────────────────
    const handleSave = async () => {
        if (!task) return;
        setSubmitting('all');
        try {
            const human_result = editGroups?.length
                ? { items: [], date_groups: editGroups }
                : { items: editItems };
            const result = await updateTask(task.id, {
                human_result,
                status: TaskStatus.REVIEWING,
            });
            setTask(result);
            void message.success('已保存');
        } catch (err) {
            void message.error(err instanceof Error ? err.message : '保存失败');
        } finally {
            setSubmitting(null);
        }
    };

    // ── Confirm single group ────────────────────────────────
    const handleConfirmGroup = async (groupIndex: number) => {
        if (!task || !editGroups) return;
        setSubmitting(groupIndex);
        try {
            const group = editGroups[groupIndex];
            const targetDate = group.receive_date || dayjs().add(1, 'day').format('YYYY-MM-DD');

            const result = await confirmTask(task.id, {
                human_result: { items: [], date_groups: editGroups },
                receive_begin_time: `${targetDate} 06:00:00`,
                receive_end_time: `${targetDate} 22:00:00`,
                group_index: groupIndex,
            });
            setTask(result);

            if (result.status === TaskStatus.SUBMITTED) {
                void message.success('所有组已提交完成');
            } else {
                void message.success(`已提交: ${group.receive_date ?? '未知日期'} / ${group.store_name}`);
            }
        } catch (err) {
            void message.error(err instanceof Error ? err.message : '下单失败');
        } finally {
            setSubmitting(null);
        }
    };

    // ── Confirm all groups at once ──────────────────────────
    const handleConfirmAll = async () => {
        if (!task) return;
        setSubmitting('all');
        try {
            const human_result = editGroups?.length
                ? { items: [], date_groups: editGroups }
                : { items: editItems };

            const fallbackDate = task.ai_result_json?.receive_date || dayjs().add(1, 'day').format('YYYY-MM-DD');

            const result = await confirmTask(task.id, {
                human_result,
                receive_begin_time: `${fallbackDate} 06:00:00`,
                receive_end_time: `${fallbackDate} 22:00:00`,
            });
            setTask(result);

            if (result.status === TaskStatus.SUBMITTED) {
                void message.success(`下单成功：${formatOpenapiOrderId(result.openapi_order_id)}`);
            } else {
                void message.warning(result.error_message || '任务已更新');
            }
        } catch (err) {
            void message.error(err instanceof Error ? err.message : '下单失败');
        } finally {
            setSubmitting(null);
        }
    };

    // ── Raw text display ────────────────────────────────────
    const displayRawText = useMemo(() => {
        if (!task) return '';
        const raw = task.raw_text ?? '';
        if (raw && !isLikelyCorruptedText(raw)) return raw;
        // Fallback: rebuild from date_groups or stores
        const dg = task.ai_result_json?.date_groups ?? [];
        if (dg.length) return rebuildFromDateGroups(dg);
        return raw;
    }, [task]);

    if (loading) {
        return <div style={{ textAlign: 'center', padding: 80 }}><Spin size='large' /></div>;
    }
    if (!task) return <Empty description='任务不存在' />;

    const statusConfig = STATUS_TAG_CONFIG[task.status];

    // ── Render: AI detail columns (shared) ──────────────────
    const aiDetailColumns: ColumnsType<ParsedItem> = [
        { title: '识别原名', dataIndex: 'raw_name', key: 'raw_name', width: 150 },
        {
            title: '数量',
            key: 'quantity',
            width: 100,
            render: (_: unknown, row) => `${row.quantity ?? '-'}${row.unit ?? ''}`,
        },
        {
            title: '推荐SKU',
            key: 'suggest_sku_name',
            width: 180,
            render: (_: unknown, row) => row.suggest_sku_name ?? '-',
        },
        {
            title: '置信度',
            key: 'confidence',
            width: 120,
            render: (_: unknown, row) => {
                if (!row.suggest_sku_id) {
                    return (
                        <Tag color='red' icon={<WarningOutlined />}>
                            未匹配
                        </Tag>
                    );
                }
                return (
                    <Tag color={confidenceColor(row.confidence)}>
                        {Math.round((row.confidence ?? 0) * 100)}%
                    </Tag>
                );
            },
        },
        {
            title: '单价',
            key: 'unit_price',
            width: 100,
            render: (_: unknown, row) => formatPrice(row.unit_price),
        },
    ];

    // ── Helper: group order ID lookup ───────────────────────
    const getGroupOrderId = (group: HumanDateGroup): string | null => {
        const orderMap = task.openapi_order_id;
        if (!orderMap || typeof orderMap !== 'object' || Array.isArray(orderMap)) return null;
        const key = `${group.receive_date ?? ''}/${group.store_name || '默认'}`;
        return (orderMap as Record<string, string>)[key] ?? null;
    };

    // ── Render: single group card ───────────────────────────
    const renderGroupCard = (group: HumanDateGroup, groupIdx: number) => {
        const submitted = isGroupSubmitted(group);
        const orderId = getGroupOrderId(group);

        return (
            <Card
                key={`group-${groupIdx}`}
                size='small'
                style={{ marginBottom: 16 }}
                title={
                    <Space>
                        <CalendarOutlined />
                        <span>{group.receive_date ?? '未指定日期'}</span>
                        <Tag>{group.store_name || '默认'}</Tag>
                        <Text type='secondary'>({group.items.length} 项)</Text>
                        {submitted && <Badge status='success' text={`已提交: ${orderId ?? ''}`} />}
                    </Space>
                }
                extra={
                    !submitted && isEditable ? (
                        <Space>
                            <Button
                                size='small'
                                icon={<PlusOutlined />}
                                onClick={() => addGroupItem(groupIdx)}
                            >
                                添加
                            </Button>
                            <Popconfirm
                                title={`确认提交 ${group.receive_date ?? ''} / ${group.store_name}？`}
                                onConfirm={() => void handleConfirmGroup(groupIdx)}
                            >
                                <Button
                                    size='small'
                                    type='primary'
                                    icon={<CheckOutlined />}
                                    loading={submitting === groupIdx}
                                    disabled={submitted}
                                >
                                    确认下单
                                </Button>
                            </Popconfirm>
                        </Space>
                    ) : null
                }
            >
                {group.items.length === 0 ? (
                    <Empty description='暂无商品' />
                ) : (
                    <div style={{ display: 'grid', gap: 8 }}>
                        {group.items.map((item, idx) => {
                            const unmatched = !item.sku_id;
                            return (
                                <div
                                    key={idx}
                                    style={{
                                        display: 'flex',
                                        gap: 8,
                                        padding: 8,
                                        background: submitted ? '#f6ffed' : unmatched ? '#fff1f0' : '#fafafa',
                                        borderRadius: 8,
                                        alignItems: 'flex-end',
                                        opacity: submitted ? 0.7 : 1,
                                        border: unmatched ? '1px solid #ffa39e' : 'none',
                                    }}
                                >
                                    <Form.Item label={<>{unmatched && <WarningOutlined style={{ color: '#ff4d4f', marginRight: 4 }} />}SKU ID</>} style={{ flex: 1, marginBottom: 0 }}>
                                        <Input
                                            value={item.sku_id}
                                            onChange={(e) => updateGroupItem(groupIdx, idx, 'sku_id', e.target.value)}
                                            disabled={!isEditable || submitted}
                                            size='small'
                                            status={unmatched ? 'error' : undefined}
                                        />
                                    </Form.Item>
                                    <Form.Item label='商品名' style={{ flex: 2, marginBottom: 0 }}>
                                        <Input
                                            value={item.sku_name}
                                            onChange={(e) => updateGroupItem(groupIdx, idx, 'sku_name', e.target.value)}
                                            disabled={!isEditable || submitted}
                                            size='small'
                                        />
                                    </Form.Item>
                                    <Form.Item label='数量' style={{ width: 100, marginBottom: 0 }}>
                                        <InputNumber
                                            min={0.01}
                                            value={item.quantity}
                                            style={{ width: '100%' }}
                                            onChange={(v) => updateGroupItem(groupIdx, idx, 'quantity', Number(v ?? 0))}
                                            disabled={!isEditable || submitted}
                                            size='small'
                                        />
                                    </Form.Item>
                                    <Form.Item label='单位' style={{ width: 80, marginBottom: 0 }}>
                                        <Input
                                            value={item.unit}
                                            onChange={(e) => updateGroupItem(groupIdx, idx, 'unit', e.target.value)}
                                            disabled={!isEditable || submitted}
                                            size='small'
                                        />
                                    </Form.Item>
                                    <Form.Item label='单价' style={{ width: 100, marginBottom: 0 }}>
                                        <InputNumber
                                            min={0}
                                            step={0.01}
                                            value={item.unit_price}
                                            style={{ width: '100%' }}
                                            onChange={(v) => updateGroupItem(groupIdx, idx, 'unit_price', v)}
                                            disabled={!isEditable || submitted}
                                            size='small'
                                        />
                                    </Form.Item>
                                    {isEditable && !submitted ? (
                                        <Button
                                            danger
                                            size='small'
                                            icon={<DeleteOutlined />}
                                            onClick={() => removeGroupItem(groupIdx, idx)}
                                        />
                                    ) : null}
                                </div>
                            );
                        })}
                    </div>
                )}
            </Card>
        );
    };

    // ── Count submission progress ───────────────────────────
    const submittedGroupCount = editGroups
        ? editGroups.filter(isGroupSubmitted).length
        : 0;
    const totalGroupCount = editGroups?.length ?? 0;
    const allGroupsSubmitted = totalGroupCount > 0 && submittedGroupCount >= totalGroupCount;

    return (
        <div>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <Space>
                    <Button icon={<ArrowLeftOutlined />} onClick={() => router.push('/tasks')}>返回</Button>
                    <Title level={3} style={{ margin: 0 }}>任务详情</Title>
                    <Tag color={statusConfig?.color}>{statusConfig?.label ?? task.status}</Tag>
                    {totalGroupCount > 0 && (
                        <Tag color={allGroupsSubmitted ? 'green' : 'blue'}>
                            {submittedGroupCount}/{totalGroupCount} 组已提交
                        </Tag>
                    )}
                </Space>
                {isEditable ? (
                    <Space>
                        <Button loading={submitting === 'all'} onClick={() => void handleSave()}>保存</Button>
                        {editGroups?.length ? (
                            <Popconfirm
                                title={`确认提交全部 ${totalGroupCount - submittedGroupCount} 个未提交组？`}
                                onConfirm={() => void handleConfirmAll()}
                            >
                                <Button
                                    type='primary'
                                    icon={<CheckOutlined />}
                                    loading={submitting === 'all'}
                                    disabled={allGroupsSubmitted}
                                >
                                    全部确认下单
                                </Button>
                            </Popconfirm>
                        ) : (
                            <Popconfirm title='确认下单？' onConfirm={() => void handleConfirmAll()}>
                                <Button type='primary' icon={<CheckOutlined />} loading={submitting === 'all'}>
                                    确认下单
                                </Button>
                            </Popconfirm>
                        )}
                    </Space>
                ) : null}
            </div>

            <Divider />

            <Row gutter={24}>
                <Col xs={24} lg={8} style={{
                    position: 'sticky',
                    top: 0,
                    maxHeight: 'calc(100vh - 120px)',
                    overflowY: 'auto',
                    alignSelf: 'flex-start',
                    paddingBottom: 20
                }}>
                    <Card title='基本信息' size='small'>
                        <Descriptions column={1} size='small'>
                            <Descriptions.Item label='任务ID'><Text code copyable>{task.id}</Text></Descriptions.Item>
                            <Descriptions.Item label='事件ID'><Text code copyable>{task.source_event_id}</Text></Descriptions.Item>
                            <Descriptions.Item label='群ID'>{task.group_id}</Descriptions.Item>
                            <Descriptions.Item label='用户ID'>{task.user_id}</Descriptions.Item>
                            <Descriptions.Item label='创建时间'>{dayjs(task.created_at).format('YYYY-MM-DD HH:mm:ss')}</Descriptions.Item>
                            <Descriptions.Item label='观麦单号'>{formatOpenapiOrderId(task.openapi_order_id)}</Descriptions.Item>
                            {task.error_message ? (
                                <Descriptions.Item label='错误信息'><Text type='danger'>{task.error_message}</Text></Descriptions.Item>
                            ) : null}
                        </Descriptions>

                        {task.raw_media_url ? (
                            <>
                                <Divider plain>原始图片</Divider>
                                <Image
                                    src={task.raw_media_url.startsWith('/') ? `http://localhost:8000${task.raw_media_url}` : task.raw_media_url}
                                    alt='raw'
                                    style={{ maxWidth: '100%' }}
                                />
                            </>
                        ) : null}

                        {displayRawText ? (
                            <>
                                <Divider plain>原始消息</Divider>
                                <div style={{ background: '#fafafa', padding: 12, borderRadius: 8, whiteSpace: 'pre-wrap', fontSize: 13, maxHeight: 300, overflow: 'auto' }}>
                                    {displayRawText}
                                </div>
                            </>
                        ) : null}
                    </Card>
                </Col>

                <Col xs={24} lg={16}>
                    {/* ── Multi-date/multi-store groups ────────────────── */}
                    {editGroups?.length ? (
                        <div>
                            <div style={{ marginBottom: 12, display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                                <Title level={5} style={{ margin: 0 }}>
                                    订单分组 ({editGroups.length} 组)
                                </Title>
                            </div>
                            {editGroups.map((group, idx) => renderGroupCard(group, idx))}

                            {/* AI detail per group */}
                            {task.ai_result_json?.date_groups?.length ? (
                                <>
                                    <Divider />
                                    <Text strong>AI 识别详情</Text>
                                    <div style={{ marginTop: 12, display: 'grid', gap: 12 }}>
                                        {task.ai_result_json.date_groups.map((g, i) => (
                                            <Card
                                                key={`ai-${i}`}
                                                type='inner'
                                                size='small'
                                                title={`${g.receive_date ?? '未知日期'} · ${g.store_name}`}
                                            >
                                                <Table<ParsedItem>
                                                    rowKey={(r, idx2) => `ai-${i}-${r.raw_name}-${idx2}`}
                                                    columns={aiDetailColumns}
                                                    dataSource={g.items}
                                                    pagination={false}
                                                    size='small'
                                                    scroll={{ x: 700 }}
                                                />
                                            </Card>
                                        ))}
                                    </div>
                                </>
                            ) : null}
                        </div>
                    ) : (
                        /* ── Legacy single-store items ──────────────────── */
                        <Card
                            title='订单商品'
                            size='small'
                            extra={
                                isEditable ? (
                                    <Button
                                        size='small'
                                        icon={<PlusOutlined />}
                                        onClick={() =>
                                            setEditItems((prev) => [
                                                ...prev,
                                                {
                                                    sku_id: '',
                                                    sku_name: '',
                                                    quantity: 1,
                                                    unit: '斤',
                                                    unit_price: null,
                                                    note: null,
                                                },
                                            ])
                                        }
                                    >
                                        添加商品
                                    </Button>
                                ) : null
                            }
                        >
                            {editItems.length === 0 ? (
                                <Empty description='暂无商品' />
                            ) : (
                                <Form layout='vertical'>
                                    {editItems.map((item, idx) => {
                                        const unmatched = !item.sku_id;
                                        return (
                                            <div
                                                key={idx}
                                                style={{
                                                    display: 'flex',
                                                    gap: 8,
                                                    marginBottom: 12,
                                                    padding: 12,
                                                    background: unmatched ? '#fff1f0' : '#fafafa',
                                                    borderRadius: 8,
                                                    alignItems: 'flex-end',
                                                    border: unmatched ? '1px solid #ffa39e' : 'none',
                                                }}
                                            >
                                                <Form.Item label={<>{unmatched && <WarningOutlined style={{ color: '#ff4d4f', marginRight: 4 }} />}SKU ID</>} style={{ flex: 1, marginBottom: 0 }}>
                                                    <Input
                                                        value={item.sku_id}
                                                        onChange={(e) => updateSingleItem(idx, 'sku_id', e.target.value)}
                                                        disabled={!isEditable}
                                                        status={unmatched ? 'error' : undefined}
                                                    />
                                                </Form.Item>
                                                <Form.Item label='商品名' style={{ flex: 2, marginBottom: 0 }}>
                                                    <Input
                                                        value={item.sku_name}
                                                        onChange={(e) => updateSingleItem(idx, 'sku_name', e.target.value)}
                                                        disabled={!isEditable}
                                                    />
                                                </Form.Item>
                                                <Form.Item label='数量' style={{ width: 110, marginBottom: 0 }}>
                                                    <InputNumber
                                                        min={0.01}
                                                        value={item.quantity}
                                                        style={{ width: '100%' }}
                                                        onChange={(v) => updateSingleItem(idx, 'quantity', Number(v ?? 0))}
                                                        disabled={!isEditable}
                                                    />
                                                </Form.Item>
                                                <Form.Item label='单位' style={{ width: 90, marginBottom: 0 }}>
                                                    <Input
                                                        value={item.unit}
                                                        onChange={(e) => updateSingleItem(idx, 'unit', e.target.value)}
                                                        disabled={!isEditable}
                                                    />
                                                </Form.Item>
                                                <Form.Item label='单价' style={{ width: 120, marginBottom: 0 }}>
                                                    <InputNumber
                                                        min={0}
                                                        step={0.01}
                                                        value={item.unit_price}
                                                        style={{ width: '100%' }}
                                                        onChange={(v) => updateSingleItem(idx, 'unit_price', v)}
                                                        disabled={!isEditable}
                                                    />
                                                </Form.Item>
                                                {isEditable ? (
                                                    <Button
                                                        danger
                                                        icon={<DeleteOutlined />}
                                                        onClick={() => setEditItems((prev) => prev.filter((_, i) => i !== idx))}
                                                    />
                                                ) : null}
                                            </div>
                                        );
                                    })}
                                </Form>
                            )}
                        </Card>
                    )}
                </Col>
            </Row>

            {task.status === TaskStatus.PENDING_MANUAL_SKU ? (
                <ManualSkuDialog
                    open={skuDialogOpen}
                    onClose={() => setSkuDialogOpen(false)}
                    onSuccess={() => {
                        void loadTask();
                    }}
                    initialSkuName={activeSkuName}
                    taskId={taskId}
                />
            ) : null}

            {task.status === TaskStatus.PENDING_MANUAL_SKU ? (
                <div style={{ marginTop: 16 }}>
                    <Button
                        type='primary'
                        danger
                        onClick={() => {
                            const missing = editItems.find((i) => !i.sku_id);
                            setActiveSkuName(missing?.sku_name ?? '');
                            setSkuDialogOpen(true);
                        }}
                    >
                        去建品
                    </Button>
                </div>
            ) : null}
        </div>
    );
}
