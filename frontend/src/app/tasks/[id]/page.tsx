'use client';

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { useParams, useRouter } from 'next/navigation';
import {
    App,
    Badge,
    Button,
    Card,
    Col,
    DatePicker,
    Descriptions,
    Divider,
    Empty,
    Form,
    Input,
    InputNumber,
    Popconfirm,
    Row,
    Select,
    Space,
    Spin,
    Tag,
    TimePicker,
    Tooltip,
    Typography,
} from 'antd';
import { ArrowLeftOutlined, CheckOutlined, ClockCircleOutlined, DeleteOutlined, PlusOutlined, CalendarOutlined, EditOutlined, ShopOutlined, WarningOutlined, ThunderboltOutlined } from '@ant-design/icons';
import dayjs from 'dayjs';

import type { HumanEditItem, HumanDateGroup, OrderTask, ParsedItem, ParsedDateGroup } from '@/types';
import { TaskStatus } from '@/types';
import type { GroupBindingInfo } from '@/types/auth';
import { confirmTask, fetchTask, updateTask, fetchGroupBindings, searchSkus } from '@/services/api';
import type { SKUSearchItem } from '@/services/api';
import { ManualSkuDialog } from '../components/ManualSkuDialog';
import { ImageViewer } from '../components/ImageViewer';

const { Title, Text } = Typography;

const STATUS_TAG: Record<TaskStatus, { color: string; label: string }> = {
    [TaskStatus.PENDING]: { color: 'gold', label: '待处理' },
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
        raw_name: item.raw_name,
        sku_id: item.suggest_sku_id ?? '',
        sku_name: item.suggest_sku_name ?? item.raw_name,
        quantity: item.quantity ?? 0,
        unit: item.unit ?? '斤',
        unit_price: item.unit_price ?? null,
        sale_unit: item.sale_unit ?? null,
        unit_warning: item.unit_warning ?? false,
        note: item.note ?? null,
    };
}

function parsedGroupToHumanGroup(g: ParsedDateGroup): HumanDateGroup {
    // Propagate store_warning from any item to group-level unmatched_store
    const hasStoreWarning = g.unmatched_store || g.items.some((item: ParsedItem & { store_warning?: boolean }) => item.store_warning);
    return {
        receive_date: g.receive_date,
        store_name: g.store_name,
        items: g.items.map(mapParsedToHumanItem),
        unmatched_store: hasStoreWarning || undefined,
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
    const [storeOptions, setStoreOptions] = useState<string[]>([]);
    const [customerInfo, setCustomerInfo] = useState<{ id: string; name: string } | null>(null);
    // Per-group delivery time: key = groupIdx, value = [beginTime, endTime]
    const [groupReceiveTimes, setGroupReceiveTimes] = useState<Record<number, [dayjs.Dayjs, dayjs.Dayjs]>>({});

    // SKU search
    const [skuSearchOptions, setSkuSearchOptions] = useState<SKUSearchItem[]>([]);
    const [skuSearchLoading, setSkuSearchLoading] = useState(false);
    const skuSearchTimerRef = React.useRef<ReturnType<typeof setTimeout> | null>(null);

    const handleSkuSearch = (keyword: string) => {
        if (skuSearchTimerRef.current) clearTimeout(skuSearchTimerRef.current);
        if (!keyword.trim()) {
            setSkuSearchOptions([]);
            return;
        }
        skuSearchTimerRef.current = setTimeout(async () => {
            setSkuSearchLoading(true);
            try {
                const res = await searchSkus({ q: keyword, customer_id: customerInfo?.id, page_size: 20 });
                setSkuSearchOptions(res.items);
            } catch {
                setSkuSearchOptions([]);
            } finally {
                setSkuSearchLoading(false);
            }
        }, 300);
    };

    const handleSkuSelect = (value: string, groupIdx: number, itemIdx: number) => {
        const sku = skuSearchOptions.find((s) => s.gm_sku_id === value);
        if (sku) {
            setEditGroups((prev) => {
                if (!prev) return prev;
                return prev.map((g, gi) => {
                    if (gi !== groupIdx) return g;
                    return {
                        ...g,
                        items: g.items.map((item, ii) =>
                            ii === itemIdx
                                ? {
                                    ...item,
                                    sku_id: sku.gm_sku_id,
                                    sku_name: sku.name,
                                    unit_price: sku.sale_price ?? item.unit_price,
                                    unit: sku.sale_unit ?? item.unit,
                                    sale_unit: sku.sale_unit ?? item.sale_unit,
                                    unit_warning: false,
                                }
                                : item,
                        ),
                    };
                });
            });
        }
        setSkuSearchOptions([]);
    };

    const isEditable = task?.status === TaskStatus.PENDING;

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

    // Fetch store options from group binding
    useEffect(() => {
        if (!task?.group_id) return;
        fetchGroupBindings()
            .then((bindings: GroupBindingInfo[]) => {
                const binding = bindings.find(b => b.wx_group_id === task.group_id);
                if (binding?.gm_customer_id) {
                    setCustomerInfo({
                        id: binding.gm_customer_id,
                        name: binding.gm_customer_name || binding.gm_customer_id,
                    });
                }
                if (binding?.store_mappings) {
                    const stores = Object.keys(binding.store_mappings);
                    setStoreOptions(stores);
                    // Auto-replace '默认' with the first real store name
                    if (stores.length > 0) {
                        setEditGroups(prev => {
                            if (!prev) return prev;
                            const defaultStore = stores[0];
                            return prev.map(g =>
                                g.store_name === '默认' ? { ...g, store_name: defaultStore } : g
                            );
                        });
                    }
                }
            })
            .catch(() => { /* ignore */ });
    }, [task?.group_id]);

    // Check if a specific group has been submitted already
    const isGroupSubmitted = useCallback((group: HumanDateGroup): boolean => {
        const orderMap = task?.openapi_order_id;
        if (!orderMap || typeof orderMap !== 'object' || Array.isArray(orderMap)) return false;
        const key = `${group.receive_date ?? ''}/${group.store_name || '默认'}`;
        return key in orderMap;
    }, [task]);

    // ── Group editing ────────────────────────────────────
    const updateGroupField = (groupIdx: number, field: 'receive_date' | 'store_name', value: string | null) => {
        setEditGroups(prev => {
            if (!prev) return prev;
            return prev.map((g, gi) => (gi === groupIdx ? { ...g, [field]: value } : g));
        });
    };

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
                status: TaskStatus.PENDING,
            });
            setTask(result);
            void message.success('已保存');
        } catch (err) {
            void message.error(err instanceof Error ? err.message : '保存失败');
        } finally {
            setSubmitting(null);
        }
    };

    // ── Helper: get receive times for a group ────────────────
    const getGroupReceiveTime = (groupIdx: number, group: HumanDateGroup) => {
        const targetDate = group.receive_date || dayjs().add(1, 'day').format('YYYY-MM-DD');
        const times = groupReceiveTimes[groupIdx];
        const beginTime = times ? times[0].format('HH:mm:ss') : '06:00:00';
        const endTime = times ? times[1].format('HH:mm:ss') : '22:00:00';
        return {
            receive_begin_time: `${targetDate} ${beginTime}`,
            receive_end_time: `${targetDate} ${endTime}`,
        };
    };

    // ── Confirm single group ────────────────────────────────
    const handleConfirmGroup = async (groupIndex: number) => {
        if (!task || !editGroups) return;
        setSubmitting(groupIndex);
        try {
            const group = editGroups[groupIndex];
            const { receive_begin_time, receive_end_time } = getGroupReceiveTime(groupIndex, group);

            const result = await confirmTask(task.id, {
                human_result: { items: [], date_groups: editGroups },
                receive_begin_time,
                receive_end_time,
                group_index: groupIndex,
            });
            setTask(result);

            if (result.status === TaskStatus.DONE) {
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

            if (result.status === TaskStatus.DONE) {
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

    const statusConfig = STATUS_TAG[task.status];

    // ── Lookup AI confidence for an item ──────────────────────
    const getAiConfidence = (groupIdx: number, itemIdx: number): number | null => {
        const aiGroups = task.ai_result_json?.date_groups;
        if (!aiGroups || !aiGroups[groupIdx]) return null;
        const aiItem = aiGroups[groupIdx].items?.[itemIdx];
        return aiItem?.confidence ?? null;
    };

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
                title={
                    <Space wrap size='small' style={{ width: '100%' }}>
                        {customerInfo && groupIdx === 0 && (
                            <Tag color='blue' style={{ fontSize: 13, padding: '2px 8px' }}>
                                下单客户: {customerInfo.name} ({customerInfo.id})
                            </Tag>
                        )}
                        <CalendarOutlined />
                        {isEditable && !submitted ? (
                            <DatePicker
                                size='small'
                                value={group.receive_date ? dayjs(group.receive_date) : null}
                                onChange={(d) => updateGroupField(groupIdx, 'receive_date', d ? d.format('YYYY-MM-DD') : null)}
                                placeholder='选择日期'
                                allowClear
                                style={{ width: 130 }}
                            />
                        ) : (
                            <span>{group.receive_date ?? '未指定日期'}</span>
                        )}
                        <ShopOutlined />
                        {isEditable && !submitted ? (
                            <Tooltip title={group.unmatched_store ? '该门店未在系统中找到，请重新选择' : undefined}>
                                <Select
                                    size='small'
                                    value={group.store_name}
                                    onChange={(v) => updateGroupField(groupIdx, 'store_name', v)}
                                    style={{ minWidth: 140 }}
                                    status={group.unmatched_store ? 'error' : undefined}
                                    showSearch
                                    placeholder='选择门店'
                                    options={[
                                        ...storeOptions.map(s => ({ label: s, value: s })),
                                        // If current store is not in options, show it as a warning option
                                        ...(!storeOptions.includes(group.store_name) && group.store_name
                                            ? [{ label: `⚠ ${group.store_name} (未找到)`, value: group.store_name }]
                                            : []),
                                    ]}
                                />
                            </Tooltip>
                        ) : (
                            group.unmatched_store ? (
                                <Tag color='error' icon={<WarningOutlined />}>
                                    {group.store_name} (未绑定)
                                </Tag>
                            ) : (
                                <Tag>{group.store_name}</Tag>
                            )
                        )}
                        <Text type='secondary'>({group.items.length} 项)</Text>
                        <ClockCircleOutlined style={{ marginLeft: 8 }} />
                        {isEditable && !submitted ? (
                            <TimePicker.RangePicker
                                size='small'
                                format='HH:mm'
                                minuteStep={30}
                                value={groupReceiveTimes[groupIdx] ?? [dayjs('06:00', 'HH:mm'), dayjs('22:00', 'HH:mm')]}
                                onChange={(times) => {
                                    if (times && times[0] && times[1]) {
                                        setGroupReceiveTimes(prev => ({ ...prev, [groupIdx]: [times[0]!, times[1]!] }));
                                    }
                                }}
                                placeholder={['送货开始', '送货结束']}
                                style={{ width: 160 }}
                            />
                        ) : (
                            <Text type='secondary' style={{ fontSize: 12 }}>
                                {(groupReceiveTimes[groupIdx]?.[0] ?? dayjs('06:00', 'HH:mm')).format('HH:mm')}
                                ~{(groupReceiveTimes[groupIdx]?.[1] ?? dayjs('22:00', 'HH:mm')).format('HH:mm')}
                            </Text>
                        )}
                        {submitted && <Badge status='success' text={`已提交: ${orderId ?? ''}`} />}
                    </Space>
                }
                style={{
                    marginBottom: 16,
                    border: group.unmatched_store ? '1px solid #ff4d4f' : undefined
                }}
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
                                        padding: 10,
                                        background: submitted ? '#f6ffed' : unmatched ? '#fff1f0' : '#fafafa',
                                        borderRadius: 8,
                                        opacity: submitted ? 0.7 : 1,
                                        border: unmatched ? '1px solid #ffa39e' : '1px solid #f0f0f0',
                                    }}
                                >
                                    {/* Row 1: 序号 + 原始名 → 匹配商品名 + 置信度 + 操作 */}
                                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6 }}>
                                        <Tag color='default' style={{ fontWeight: 700, margin: 0 }}>{idx + 1}</Tag>
                                        {item.raw_name && (
                                            <Text style={{ fontSize: 13 }}>
                                                <Text type='secondary'>{item.raw_name}</Text>
                                                {item.raw_name !== item.sku_name && (
                                                    <> → <Text strong>{item.sku_name || '未匹配'}</Text></>
                                                )}
                                            </Text>
                                        )}
                                        {!item.raw_name && <Text strong>{item.sku_name || '未匹配'}</Text>}
                                        {(() => {
                                            const conf = getAiConfidence(groupIdx, idx);
                                            if (conf == null) return null;
                                            return <Tag color={confidenceColor(conf)}>{Math.round(conf * 100)}%</Tag>;
                                        })()}
                                        <div style={{ flex: 1 }} />
                                        {isEditable && unmatched && !submitted ? (
                                            <Button
                                                size='small'
                                                type='dashed'
                                                icon={<ThunderboltOutlined />}
                                                onClick={() => {
                                                    setActiveSkuName(item.sku_name || '');
                                                    setSkuDialogOpen(true);
                                                }}
                                            >
                                                快捷建品
                                            </Button>
                                        ) : null}
                                        {isEditable && !submitted ? (
                                            <Button
                                                danger
                                                size='small'
                                                icon={<DeleteOutlined />}
                                                onClick={() => removeGroupItem(groupIdx, idx)}
                                            />
                                        ) : null}
                                    </div>
                                    {/* Row 2: 可编辑字段 */}
                                    <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'flex-end' }}>
                                        <Form.Item label={<>{unmatched && <WarningOutlined style={{ color: '#ff4d4f', marginRight: 4 }} />}SKU ID</>} style={{ flex: 2, minWidth: 140, marginBottom: 0 }}>
                                            <Input
                                                value={item.sku_id}
                                                onChange={(e) => updateGroupItem(groupIdx, idx, 'sku_id', e.target.value)}
                                                disabled={!isEditable || submitted}
                                                size='small'
                                                status={unmatched ? 'error' : undefined}
                                            />
                                        </Form.Item>
                                        <Form.Item label='商品名' style={{ flex: 3, minWidth: 160, marginBottom: 0 }}>
                                            <Select
                                                showSearch
                                                value={item.sku_name || undefined}
                                                placeholder='搜索商品库...'
                                                filterOption={false}
                                                onSearch={handleSkuSearch}
                                                onSelect={(value: string) => handleSkuSelect(value, groupIdx, idx)}
                                                onChange={(value: string) => {
                                                    if (!value) updateGroupItem(groupIdx, idx, 'sku_name', '');
                                                }}
                                                onBlur={() => setSkuSearchOptions([])}
                                                loading={skuSearchLoading}
                                                disabled={!isEditable || submitted}
                                                size='small'
                                                allowClear
                                                notFoundContent={skuSearchLoading ? <Spin size='small' /> : '无匹配商品'}
                                                options={skuSearchOptions.map((s) => ({
                                                    value: s.gm_sku_id,
                                                    label: `${s.name}${s.sale_price != null ? ` ¥${s.sale_price}` : ''}${s.sale_unit ? `/${s.sale_unit}` : ''}`,
                                                }))}
                                            />
                                        </Form.Item>
                                        <Form.Item label='数量' style={{ width: 90, marginBottom: 0 }}>
                                            <InputNumber
                                                min={0.01}
                                                value={item.quantity}
                                                style={{ width: '100%' }}
                                                onChange={(v) => updateGroupItem(groupIdx, idx, 'quantity', Number(v ?? 0))}
                                                disabled={!isEditable || submitted}
                                                size='small'
                                            />
                                        </Form.Item>
                                        <Form.Item label='单位' style={{ width: 70, marginBottom: 0 }}>
                                            <Tooltip title={item.unit_warning ? `⚠ 系统单位: ${item.sale_unit}` : undefined} color='orange' open={item.unit_warning ? undefined : false}>
                                                <Input
                                                    value={item.unit}
                                                    onChange={(e) => updateGroupItem(groupIdx, idx, 'unit', e.target.value)}
                                                    disabled={!isEditable || submitted}
                                                    size='small'
                                                    status={item.unit_warning ? 'warning' : undefined}
                                                />
                                            </Tooltip>
                                        </Form.Item>
                                        {item.unit_warning && (
                                            <Tag color='orange' style={{ fontSize: 11, lineHeight: '20px', height: 22, alignSelf: 'center' }}>
                                                ⚠ 系统: {item.sale_unit}
                                            </Tag>
                                        )}
                                        <Form.Item label='单价' style={{ width: 90, marginBottom: 0 }}>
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
                                    </div>
                                    {/* Row 3: 备注（单独一行） */}
                                    {(item.note || (isEditable && !submitted)) && (
                                        <div style={{ display: 'flex', gap: 8, alignItems: 'flex-end' }}>
                                            <Form.Item label='备注' style={{ flex: 1, marginBottom: 0 }}>
                                                <Input
                                                    value={item.note || ''}
                                                    onChange={(e) => updateGroupItem(groupIdx, idx, 'note', e.target.value || null)}
                                                    disabled={!isEditable || submitted}
                                                    size='small'
                                                    placeholder='无'
                                                />
                                            </Form.Item>
                                        </div>
                                    )}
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
                        <Button
                            icon={<PlusOutlined />}
                            onClick={() => {
                                setActiveSkuName('');
                                setSkuDialogOpen(true);
                            }}
                        >
                            新增系统商品
                        </Button>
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
                                <ImageViewer
                                    src={task.raw_media_url.startsWith('/') ? `http://localhost:8000${task.raw_media_url}` : task.raw_media_url}
                                    alt='raw'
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
                                                <div style={{ width: 28, textAlign: 'center', fontWeight: 600, color: '#999', flexShrink: 0, paddingBottom: 4 }}>
                                                    {idx + 1}
                                                </div>
                                                {item.raw_name && item.raw_name !== item.sku_name && (
                                                    <Form.Item label='原始名' style={{ flex: 1, marginBottom: 0 }}>
                                                        <Text type='secondary' style={{ fontSize: 12, lineHeight: '32px' }}>{item.raw_name}</Text>
                                                    </Form.Item>
                                                )}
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
                                                    <Tooltip title={item.unit_warning ? `⚠ 系统单位: ${item.sale_unit}` : undefined} color='orange' open={item.unit_warning ? undefined : false}>
                                                        <Input
                                                            value={item.unit}
                                                            onChange={(e) => updateSingleItem(idx, 'unit', e.target.value)}
                                                            disabled={!isEditable}
                                                            status={item.unit_warning ? 'warning' : undefined}
                                                        />
                                                    </Tooltip>
                                                </Form.Item>
                                                {item.unit_warning && (
                                                    <Tag color='orange' style={{ fontSize: 11, lineHeight: '20px', height: 22, alignSelf: 'center' }}>
                                                        ⚠ 系统: {item.sale_unit}
                                                    </Tag>
                                                )}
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
                                                {isEditable && unmatched ? (
                                                    <Button
                                                        type='dashed'
                                                        icon={<ThunderboltOutlined />}
                                                        onClick={() => {
                                                            setActiveSkuName(item.sku_name || '');
                                                            setSkuDialogOpen(true);
                                                        }}
                                                    >
                                                        快捷建品
                                                    </Button>
                                                ) : null}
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

            <ManualSkuDialog
                open={skuDialogOpen}
                onClose={() => setSkuDialogOpen(false)}
                onSuccess={() => {
                    void loadTask();
                }}
                initialSkuName={activeSkuName}
                taskId={taskId}
            />
        </div>
    );
}
