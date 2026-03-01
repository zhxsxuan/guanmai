'use client';

import React, { useCallback, useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { App, Button, Card, Col, Row, Select, Space, Statistic, Table, Tag, Typography } from 'antd';
import { EyeOutlined, ReloadOutlined, ThunderboltOutlined } from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import dayjs from 'dayjs';

import type { OrderTask, TaskListResponse } from '@/types';
import { TaskStatus } from '@/types';
import { fetchQuota, fetchTasks } from '@/services/api';

const { Title } = Typography;

const STATUS_TAG_CONFIG: Record<TaskStatus, { color: string; label: string }> = {
    [TaskStatus.PENDING]: { color: 'gold', label: '待审核' },
    [TaskStatus.PENDING_MANUAL_SKU]: { color: 'purple', label: '待补商品' },
    [TaskStatus.PENDING_MANUAL_STORE]: { color: 'magenta', label: '待补门店映射' },
    [TaskStatus.REVIEWING]: { color: 'blue', label: '审核中' },
    [TaskStatus.SUBMITTED]: { color: 'cyan', label: '已提交' },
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
    const [statusFilter, setStatusFilter] = useState<TaskStatus | undefined>();
    const [page, setPage] = useState(1);
    const [quotaUsed, setQuotaUsed] = useState<number | null>(null);
    const pageSize = 20;

    const loadTasks = useCallback(async () => {
        setLoading(true);
        try {
            const result = await fetchTasks({
                status: statusFilter,
                page,
                page_size: pageSize,
            });
            setData(result);
        } catch (err) {
            void message.error(err instanceof Error ? err.message : '加载任务失败');
        } finally {
            setLoading(false);
        }
    }, [message, page, statusFilter]);

    useEffect(() => {
        void loadTasks();
    }, [loadTasks]);

    useEffect(() => {
        fetchQuota().then(q => setQuotaUsed(q.used)).catch(() => { });
    }, []);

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
        { title: '群ID', dataIndex: 'group_id', key: 'group_id', width: 180, ellipsis: true },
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
            {quotaUsed !== null && (
                <Row gutter={16} style={{ marginBottom: 16 }}>
                    <Col span={8}>
                        <Card size="small">
                            <Statistic
                                title="AI 订单条目消耗"
                                value={quotaUsed}
                                prefix={<ThunderboltOutlined style={{ color: '#faad14' }} />}
                                suffix="条"
                            />
                        </Card>
                    </Col>
                </Row>
            )}

            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <Title level={3} style={{ margin: 0 }}>审核任务列表</Title>
                <Space>
                    <Select
                        placeholder='按状态筛选'
                        allowClear
                        style={{ width: 180 }}
                        value={statusFilter}
                        onChange={(v: TaskStatus | undefined) => {
                            setStatusFilter(v);
                            setPage(1);
                        }}
                        options={Object.entries(STATUS_TAG_CONFIG).map(([value, cfg]) => ({ value, label: cfg.label }))}
                    />
                    <Button icon={<ReloadOutlined />} onClick={() => void loadTasks()}>刷新</Button>
                </Space>
            </div>

            <Table<OrderTask>
                style={{ marginTop: 16 }}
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
