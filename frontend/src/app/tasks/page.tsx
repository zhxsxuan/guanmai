'use client';

import React, { useCallback, useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { App, Button, Card, Col, DatePicker, Row, Select, Space, Statistic, Table, Tag, Typography } from 'antd';
import { EyeOutlined, ReloadOutlined, SearchOutlined, ThunderboltOutlined } from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import dayjs from 'dayjs';

import type { OrderTask, TaskListResponse } from '@/types';
import { TaskStatus } from '@/types';
import { fetchQuota, fetchTasks, fetchGroupBindings, fetchAuditors, updateTask } from '@/services/api';
import type { GroupBindingInfo, OperatorInfo } from '@/types/auth';

const { Title } = Typography;
const { RangePicker } = DatePicker;

const STATUS_TAG_CONFIG: Record<TaskStatus, { color: string; label: string }> = {
    [TaskStatus.PENDING]: { color: 'gold', label: '待处理' },
    [TaskStatus.DONE]: { color: 'green', label: '已完成' },
    [TaskStatus.FAILED]: { color: 'red', label: '失败' },
};

function formatOpenapiOrderId(v: OrderTask['openapi_order_id']): string {
    if (!v) return '-';
    if (typeof v === 'string') return v;
    if (Array.isArray(v)) return v.join(', ');
    return Object.entries(v).map(([k, val]) => `${k}:${val}`).join(' | ');
}

export default function TaskListPage() {
    const router = useRouter();
    const { message } = App.useApp();

    const [data, setData] = useState<TaskListResponse | null>(null);
    const [loading, setLoading] = useState(false);
    const [page, setPage] = useState(1);
    const [availableQuota, setAvailableQuota] = useState<number | null>(null);
    const pageSize = 20;

    // Filter states
    const [statusFilter, setStatusFilter] = useState<TaskStatus | undefined>();
    const [dateRange, setDateRange] = useState<[dayjs.Dayjs, dayjs.Dayjs] | null>(null);
    const [receiveDate, setReceiveDate] = useState<dayjs.Dayjs | null>(null);
    const [groupFilter, setGroupFilter] = useState<string | undefined>();
    const [auditorFilter, setAuditorFilter] = useState<string | undefined>();

    // Options for dropdowns
    const [groupOptions, setGroupOptions] = useState<{ label: string; value: string }[]>([]);
    const [auditorOptions, setAuditorOptions] = useState<{ label: string; value: string }[]>([]);

    const loadTasks = useCallback(async () => {
        setLoading(true);
        try {
            const result = await fetchTasks({
                status: statusFilter,
                created_after: dateRange?.[0]?.startOf('day').toISOString(),
                created_before: dateRange?.[1]?.endOf('day').toISOString(),
                receive_date: receiveDate?.format('YYYY-MM-DD'),
                group_id: groupFilter,
                assignee_id: auditorFilter,
                page,
                page_size: pageSize,
            });
            setData(result);
        } catch (err) {
            void message.error(err instanceof Error ? err.message : '加载任务失败');
        } finally {
            setLoading(false);
        }
    }, [message, page, statusFilter, dateRange, receiveDate, groupFilter, auditorFilter]);

    useEffect(() => {
        void loadTasks();
    }, [loadTasks]);

    useEffect(() => {
        fetchQuota().then(q => setAvailableQuota(q.available_quota)).catch(() => { });
    }, []);

    // Load group bindings for the filter dropdown
    useEffect(() => {
        fetchGroupBindings()
            .then((bindings: GroupBindingInfo[]) => {
                setGroupOptions(
                    bindings.map(b => ({
                        label: b.wx_group_name || b.wx_group_id,
                        value: b.wx_group_id,
                    }))
                );
            })
            .catch(() => { });
    }, []);

    // Load auditors for the assignee filter
    useEffect(() => {
        fetchAuditors()
            .then((auditors: OperatorInfo[]) => {
                setAuditorOptions(
                    auditors.map(a => ({
                        label: a.display_name || a.username,
                        value: a.id,
                    }))
                );
            })
            .catch(() => { });
    }, []);

    const handleResetFilters = () => {
        setStatusFilter(undefined);
        setDateRange(null);
        setReceiveDate(null);
        setGroupFilter(undefined);
        setAuditorFilter(undefined);
        setPage(1);
    };

    const columns: ColumnsType<OrderTask> = [
        {
            title: '状态',
            dataIndex: 'status',
            key: 'status',
            width: 130,
            render: (status: TaskStatus) => {
                const config = STATUS_TAG_CONFIG[status];
                return <Tag color={config?.color}>{config?.label ?? status}</Tag>;
            },
        },
        {
            title: '类型',
            dataIndex: 'message_type',
            key: 'message_type',
            width: 100,
            render: (type: string) => <Tag>{type === 'image' ? '图片' : '文本'}</Tag>,
        },
        {
            title: '接单群',
            dataIndex: 'group_id',
            key: 'group_id',
            width: 180,
            ellipsis: true,
            render: (gid: string) => {
                const match = groupOptions.find(g => g.value === gid);
                return match ? match.label : gid;
            },
        },
        { title: '原文', dataIndex: 'raw_text', key: 'raw_text', ellipsis: true },
        {
            title: '识别商品数',
            key: 'ai_items_count',
            width: 120,
            render: (_: unknown, record: OrderTask) => record.ai_result_json?.items?.length ?? '-',
        },
        {
            title: '观麦单号',
            dataIndex: 'openapi_order_id',
            key: 'openapi_order_id',
            width: 260,
            render: (v: OrderTask['openapi_order_id']) => formatOpenapiOrderId(v),
        },
        {
            title: '创建时间',
            dataIndex: 'created_at',
            key: 'created_at',
            width: 180,
            render: (v: string) => dayjs(v).format('YYYY-MM-DD HH:mm:ss'),
        },
        {
            title: '审核员',
            dataIndex: 'assignee_id',
            key: 'assignee_id',
            width: 140,
            render: (assignee_id: string, record: OrderTask) => {
                const match = auditorOptions.find(a => a.value === assignee_id);
                const displayName = match ? match.label : (assignee_id ? '未知' : '未分配');
                return (
                    <Select
                        size="small"
                        bordered={false}
                        value={assignee_id}
                        placeholder="未分配"
                        allowClear
                        options={auditorOptions}
                        onChange={async (newId) => {
                            try {
                                setLoading(true);
                                await updateTask(record.id, { assignee_id: newId || null });
                                message.success('修改审核员成功');
                                void loadTasks();
                            } catch (e) {
                                message.error('修改审核员失败');
                                setLoading(false);
                            }
                        }}
                        style={{ width: '100%' }}
                    />
                );
            },
        },
        {
            title: '操作',
            key: 'action',
            width: 100,
            fixed: 'right',
            render: (_: unknown, record: OrderTask) => (
                <Button type='link' icon={<EyeOutlined />} onClick={() => router.push(`/tasks/${record.id}`)}>
                    查看
                </Button>
            ),
        },
    ];

    return (
        <div>
            {availableQuota !== null && (
                <Row gutter={16} style={{ marginBottom: 16 }}>
                    <Col span={8}>
                        <Card size="small">
                            <Statistic
                                title="剩余录单额度"
                                value={availableQuota}
                                prefix={<ThunderboltOutlined style={{ color: availableQuota > 0 ? '#52c41a' : '#ff4d4f' }} />}
                                suffix="条"
                                valueStyle={{ color: availableQuota > 0 ? '#52c41a' : '#ff4d4f' }}
                            />
                        </Card>
                    </Col>
                </Row>
            )}

            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
                <Title level={3} style={{ margin: 0 }}>审核任务列表</Title>
                <Button icon={<ReloadOutlined />} onClick={() => void loadTasks()}>刷新</Button>
            </div>

            {/* Filter bar */}
            <Card size="small" style={{ marginBottom: 16 }}>
                <Space wrap size="middle">
                    <Space size={4}>
                        <span style={{ fontSize: 13, color: '#666' }}>状态:</span>
                        <Select
                            placeholder='全部状态'
                            allowClear
                            style={{ width: 140 }}
                            value={statusFilter}
                            onChange={(v: TaskStatus | undefined) => {
                                setStatusFilter(v);
                                setPage(1);
                            }}
                            options={Object.entries(STATUS_TAG_CONFIG).map(([value, cfg]) => ({ value, label: cfg.label }))}
                        />
                    </Space>

                    <Space size={4}>
                        <span style={{ fontSize: 13, color: '#666' }}>下单日期:</span>
                        <RangePicker
                            size="middle"
                            value={dateRange}
                            onChange={(dates) => {
                                setDateRange(dates as [dayjs.Dayjs, dayjs.Dayjs] | null);
                                setPage(1);
                            }}
                            style={{ width: 240 }}
                        />
                    </Space>

                    <Space size={4}>
                        <span style={{ fontSize: 13, color: '#666' }}>配送日期:</span>
                        <DatePicker
                            value={receiveDate}
                            onChange={(d) => {
                                setReceiveDate(d);
                                setPage(1);
                            }}
                            placeholder="选择配送日期"
                            style={{ width: 140 }}
                        />
                    </Space>

                    <Space size={4}>
                        <span style={{ fontSize: 13, color: '#666' }}>接单群:</span>
                        <Select
                            placeholder='全部群组'
                            allowClear
                            showSearch
                            optionFilterProp="label"
                            style={{ width: 180 }}
                            value={groupFilter}
                            onChange={(v: string | undefined) => {
                                setGroupFilter(v);
                                setPage(1);
                            }}
                            options={groupOptions}
                        />
                    </Space>

                    <Space size={4}>
                        <span style={{ fontSize: 13, color: '#666' }}>审核员:</span>
                        <Select
                            placeholder='全部操作员'
                            allowClear
                            showSearch
                            optionFilterProp="label"
                            style={{ width: 140 }}
                            value={auditorFilter}
                            onChange={(v: string | undefined) => {
                                setAuditorFilter(v);
                                setPage(1);
                            }}
                            options={auditorOptions}
                        />
                    </Space>

                    <Button onClick={handleResetFilters}>重置</Button>
                </Space>
            </Card>

            <Table<OrderTask>
                columns={columns}
                dataSource={data?.items ?? []}
                rowKey='id'
                loading={loading}
                scroll={{ x: 1200 }}
                pagination={{
                    current: page,
                    pageSize,
                    total: data?.total ?? 0,
                    showTotal: (total) => `共 ${total} 条`,
                    onChange: (p) => setPage(p),
                }}
            />
        </div>
    );
}
