'use client';

import React, { useCallback, useEffect, useState } from 'react';
import {
    Card,
    Table,
    Tag,
    Space,
    Button,
    App,
    Typography,
    Input,
    Tooltip,
    Statistic,
    Row,
    Col,
    Select,
} from 'antd';
import {
    SyncOutlined,
    TeamOutlined,
    ShoppingOutlined,
    LinkOutlined,
    SearchOutlined,
    CheckCircleOutlined,
} from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';

const { Title, Text } = Typography;
const { Search } = Input;

const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:8000/api/v1';

interface GMCustomer {
    customer_id: string;
    customer_name: string;
    address: string;
    phone: string;
    bound_group: string | null;
    sku_synced_count: number;
}

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
    const token = typeof window !== 'undefined' ? localStorage.getItem('guanmai_token') : null;
    const headers: Record<string, string> = { 'Content-Type': 'application/json' };
    if (token) headers['Authorization'] = `Bearer ${token}`;
    const res = await fetch(`${API_BASE}${path}`, { ...init, headers: { ...headers, ...init?.headers } });
    if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        const detail = typeof body === 'object' && body !== null && 'detail' in body
            ? String((body as Record<string, unknown>).detail)
            : `HTTP ${res.status}`;
        throw new Error(detail);
    }
    return res.json();
}

export default function CustomersPage() {
    const { message } = App.useApp();

    const [customers, setCustomers] = useState<GMCustomer[]>([]);
    const [loading, setLoading] = useState(false);
    const [searchText, setSearchText] = useState('');
    const [syncingIds, setSyncingIds] = useState<Set<string>>(new Set());

    const [syncFilter, setSyncFilter] = useState<'all' | 'synced' | 'unsynced'>('all');
    const [boundFilter, setBoundFilter] = useState<'all' | 'bound' | 'unbound'>('all');

    const loadCustomers = useCallback(async () => {
        setLoading(true);
        try {
            const data = await apiFetch<{ customers: GMCustomer[]; total: number }>('/sku/gm-customers');
            setCustomers(data.customers);
        } catch (err) {
            const errorMsg = err instanceof Error ? err.message : '加载客户列表失败';
            void message.error(errorMsg);
        } finally {
            setLoading(false);
        }
    }, [message]);

    useEffect(() => {
        void loadCustomers();
    }, [loadCustomers]);

    const handleSyncSku = async (customerId: string) => {
        setSyncingIds((prev) => new Set(prev).add(customerId));
        try {
            const data = await apiFetch<{ synced: number; message: string }>(
                `/sku/sync?customer_id=${encodeURIComponent(customerId)}`,
                { method: 'POST' }
            );
            void message.success(`同步完成: ${data.synced} 个 SKU`);
            await loadCustomers();
        } catch (err) {
            const errorMsg = err instanceof Error ? err.message : '同步失败';
            void message.error(errorMsg);
        } finally {
            setSyncingIds((prev) => {
                const next = new Set(prev);
                next.delete(customerId);
                return next;
            });
        }
    };

    let filtered = customers;

    if (searchText) {
        const lowerSearch = searchText.toLowerCase();
        filtered = filtered.filter((c) =>
            c.customer_name.toLowerCase().includes(lowerSearch) ||
            c.customer_id.includes(searchText) ||
            c.address.toLowerCase().includes(lowerSearch) ||
            c.phone.includes(searchText)
        );
    }

    if (syncFilter !== 'all') {
        filtered = filtered.filter((c) => syncFilter === 'synced' ? c.sku_synced_count > 0 : c.sku_synced_count === 0);
    }

    if (boundFilter !== 'all') {
        filtered = filtered.filter((c) => boundFilter === 'bound' ? !!c.bound_group : !c.bound_group);
    }

    const boundCount = customers.filter((c) => c.bound_group).length;
    const syncedCount = customers.filter((c) => c.sku_synced_count > 0).length;

    const columns: ColumnsType<GMCustomer> = [
        {
            title: '客户 ID',
            dataIndex: 'customer_id',
            width: 120,
            render: (id: string) => <Text code style={{ fontSize: 12 }}>{id}</Text>,
        },
        {
            title: '客户名称',
            dataIndex: 'customer_name',
            width: 200,
            render: (name: string) => <Text strong>{name}</Text>,
        },
        {
            title: '地址',
            dataIndex: 'address',
            width: 200,
            ellipsis: { showTitle: false },
            render: (addr: string) => (
                <Tooltip title={addr}>
                    <Text type="secondary">{addr || '-'}</Text>
                </Tooltip>
            ),
        },
        {
            title: '电话',
            dataIndex: 'phone',
            width: 130,
            render: (phone: string) => phone || '-',
        },
        {
            title: '群绑定',
            dataIndex: 'bound_group',
            width: 150,
            render: (group: string | null) =>
                group ? (
                    <Tag icon={<LinkOutlined />} color="blue">{group}</Tag>
                ) : (
                    <Text type="secondary">未绑定</Text>
                ),
        },
        {
            title: 'SKU 同步',
            dataIndex: 'sku_synced_count',
            width: 120,
            render: (count: number) =>
                count > 0 ? (
                    <Tag icon={<CheckCircleOutlined />} color="green">{count} 个</Tag>
                ) : (
                    <Tag color="default">未同步</Tag>
                ),
        },
        {
            title: '操作',
            key: 'actions',
            width: 120,
            render: (_: unknown, record: GMCustomer) => (
                <Button
                    size="small"
                    type="primary"
                    ghost
                    icon={<SyncOutlined spin={syncingIds.has(record.customer_id)} />}
                    loading={syncingIds.has(record.customer_id)}
                    onClick={() => void handleSyncSku(record.customer_id)}
                >
                    同步 SKU
                </Button>
            ),
        },
    ];

    return (
        <div>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 24 }}>
                <Title level={3} style={{ margin: 0 }}>
                    <TeamOutlined style={{ marginRight: 8 }} />
                    客户管理
                </Title>
                <Button
                    icon={<SyncOutlined spin={loading} />}
                    onClick={() => void loadCustomers()}
                    loading={loading}
                >
                    刷新列表
                </Button>
            </div>

            {/* Stats Row */}
            <Row gutter={16} style={{ marginBottom: 24 }}>
                <Col span={6}>
                    <Card size="small">
                        <Statistic
                            title="总客户数"
                            value={customers.length}
                            prefix={<TeamOutlined />}
                        />
                    </Card>
                </Col>
                <Col span={6}>
                    <Card size="small">
                        <Statistic
                            title="已绑群"
                            value={boundCount}
                            prefix={<LinkOutlined />}
                            styles={{ content: { color: '#1677ff' } }}
                        />
                    </Card>
                </Col>
                <Col span={6}>
                    <Card size="small">
                        <Statistic
                            title="已同步 SKU"
                            value={syncedCount}
                            prefix={<ShoppingOutlined />}
                            styles={{ content: { color: '#52c41a' } }}
                        />
                    </Card>
                </Col>
                <Col span={6}>
                    <Card size="small">
                        <Statistic
                            title="待同步"
                            value={customers.length - syncedCount}
                            styles={{ content: { color: customers.length - syncedCount > 0 ? '#faad14' : '#52c41a' } }}
                        />
                    </Card>
                </Col>
            </Row>

            {/* Search and Filters */}
            <Card size="small" style={{ marginBottom: 16 }}>
                <Space wrap>
                    <Search
                        placeholder="搜索客户名称、ID、地址或电话..."
                        allowClear
                        onSearch={(v) => setSearchText(v)}
                        onChange={(e) => { if (!e.target.value) setSearchText(''); }}
                        style={{ width: 300 }}
                        prefix={<SearchOutlined />}
                    />
                    <Select
                        value={syncFilter}
                        onChange={setSyncFilter}
                        style={{ width: 140 }}
                        options={[
                            { value: 'all', label: '全部同步状态' },
                            { value: 'synced', label: '已同步 SKU' },
                            { value: 'unsynced', label: '未同步 SKU' },
                        ]}
                    />
                    <Select
                        value={boundFilter}
                        onChange={setBoundFilter}
                        style={{ width: 140 }}
                        options={[
                            { value: 'all', label: '全部群绑定状态' },
                            { value: 'bound', label: '已绑定群' },
                            { value: 'unbound', label: '未绑定群' },
                        ]}
                    />
                </Space>
            </Card>

            {/* Table */}
            <Table
                columns={columns}
                dataSource={filtered}
                rowKey="customer_id"
                loading={loading}
                size="small"
                pagination={{
                    pageSize: 20,
                    showSizeChanger: false,
                    showQuickJumper: true,
                    showTotal: (t) => `共 ${t} 个客户`,
                }}
            />
        </div>
    );
}
