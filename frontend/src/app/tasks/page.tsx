'use client';

import React, { useCallback, useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import {
    Table,
    Tag,
    Typography,
    Select,
    Space,
    Button,
    App,
} from 'antd';
import { ReloadOutlined, EyeOutlined } from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import dayjs from 'dayjs';

import type { OrderTask, TaskListResponse } from '@/types';
import { TaskStatus } from '@/types';
import { fetchTasks } from '@/services/api';

const { Title } = Typography;

const STATUS_TAG_CONFIG: Record<TaskStatus, { color: string; label: string }> = {
    [TaskStatus.PENDING]: { color: 'gold', label: '待审核' },
    [TaskStatus.REVIEWING]: { color: 'blue', label: '审核中' },
    [TaskStatus.DONE]: { color: 'green', label: '已完成' },
    [TaskStatus.FAILED]: { color: 'red', label: '失败' },
};

export default function TaskListPage() {
    const router = useRouter();
    const { message } = App.useApp();

    const [data, setData] = useState<TaskListResponse | null>(null);
    const [loading, setLoading] = useState(false);
    const [statusFilter, setStatusFilter] = useState<TaskStatus | undefined>();
    const [page, setPage] = useState(1);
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
            const errorMsg = err instanceof Error ? err.message : '加载失败';
            void message.error(errorMsg);
        } finally {
            setLoading(false);
        }
    }, [statusFilter, page, message]);

    useEffect(() => {
        void loadTasks();
    }, [loadTasks]);

    const columns: ColumnsType<OrderTask> = [
        {
            title: '状态',
            dataIndex: 'status',
            key: 'status',
            width: 100,
            render: (status: TaskStatus) => {
                const config = STATUS_TAG_CONFIG[status];
                return <Tag color={config.color}>{config.label}</Tag>;
            },
        },
        {
            title: '消息类型',
            dataIndex: 'message_type',
            key: 'message_type',
            width: 100,
            render: (type: string) => (
                <Tag>{type === 'image' ? '图片' : '文本'}</Tag>
            ),
        },
        {
            title: '群组 ID',
            dataIndex: 'group_id',
            key: 'group_id',
            width: 150,
            ellipsis: true,
        },
        {
            title: '原始文本',
            dataIndex: 'raw_text',
            key: 'raw_text',
            ellipsis: true,
            render: (text: string | null) => text ?? '-',
        },
        {
            title: 'AI 识别商品数',
            key: 'ai_items_count',
            width: 140,
            render: (_: unknown, record: OrderTask) =>
                record.ai_result_json?.items?.length ?? '-',
        },
        {
            title: '观麦订单号',
            dataIndex: 'openapi_order_id',
            key: 'openapi_order_id',
            width: 140,
            render: (v: string | null) => v ?? '-',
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
                <Button
                    type="link"
                    icon={<EyeOutlined />}
                    onClick={() => router.push(`/tasks/${record.id}`)}
                >
                    查看
                </Button>
            ),
        },
    ];

    return (
        <div>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <Title level={3} style={{ margin: 0 }}>审核任务列表</Title>
                <Space>
                    <Select
                        placeholder="按状态筛选"
                        allowClear
                        style={{ width: 140 }}
                        value={statusFilter}
                        onChange={(v: TaskStatus | undefined) => {
                            setStatusFilter(v);
                            setPage(1);
                        }}
                        options={Object.entries(STATUS_TAG_CONFIG).map(([value, { label }]) => ({
                            value,
                            label,
                        }))}
                    />
                    <Button
                        icon={<ReloadOutlined />}
                        onClick={() => void loadTasks()}
                    >
                        刷新
                    </Button>
                </Space>
            </div>

            <Table<OrderTask>
                style={{ marginTop: 16 }}
                columns={columns}
                dataSource={data?.items ?? []}
                rowKey="id"
                loading={loading}
                scroll={{ x: 1100 }}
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
