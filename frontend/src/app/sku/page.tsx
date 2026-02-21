'use client';

import React, { useCallback, useEffect, useState } from 'react';
import {
    Card,
    Input,
    Table,
    Tag,
    Space,
    Button,
    App,
    Typography,
    Tabs,
    Modal,
    Badge,
} from 'antd';
import {
    SearchOutlined,
    ExperimentOutlined,
    SyncOutlined,
    PlusCircleOutlined,
} from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';

const { Title, Text } = Typography;
const { Search } = Input;

const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:8000/api/v1';

interface SKU {
    gm_sku_id: string;
    name: string;
    aliases: string[] | null;
    category_1: string | null;
    category_2: string | null;
    std_unit: string | null;
    sale_unit: string | null;
    sale_price: number | null;
    std_sale_price: number | null;
    sale_num_least: number | null;
    is_active: boolean;
}

interface MatchResult {
    raw_name: string;
    gm_sku_id: string | null;
    sku_name: string | null;
    confidence: number;
}

interface CustomerInfo {
    customer_id: string;
    sku_count: number;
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

export default function SKUPage() {
    const { message } = App.useApp();

    // Customer tabs
    const [customers, setCustomers] = useState<CustomerInfo[]>([]);
    const [unassignedCount, setUnassignedCount] = useState(0);
    const [activeCustomer, setActiveCustomer] = useState<string>('__all__');

    // SKU table
    const [skus, setSkus] = useState<SKU[]>([]);
    const [total, setTotal] = useState(0);
    const [loading, setLoading] = useState(false);
    const [query, setQuery] = useState('');
    const [page, setPage] = useState(1);
    const pageSize = 20;

    // Sync
    const [syncing, setSyncing] = useState(false);
    const [syncModalOpen, setSyncModalOpen] = useState(false);
    const [newCustomerId, setNewCustomerId] = useState('');
    const [addSyncing, setAddSyncing] = useState(false);

    // Match testing
    const [testInput, setTestInput] = useState('');
    const [testResults, setTestResults] = useState<MatchResult[]>([]);
    const [testing, setTesting] = useState(false);

    const loadCustomers = useCallback(async () => {
        try {
            const data = await apiFetch<{ customers: CustomerInfo[]; unassigned_count: number }>('/sku/customers');
            setCustomers(data.customers);
            setUnassignedCount(data.unassigned_count);
        } catch {
            // silent - customers endpoint may not exist yet
        }
    }, []);

    const loadSkus = useCallback(async () => {
        setLoading(true);
        try {
            let url = `/sku/list?q=${encodeURIComponent(query)}&page=${page}&page_size=${pageSize}`;
            if (activeCustomer && activeCustomer !== '__all__' && activeCustomer !== '__unassigned__') {
                url += `&customer_id=${encodeURIComponent(activeCustomer)}`;
            }
            const data = await apiFetch<{ items: SKU[]; total: number }>(url);
            setSkus(data.items);
            setTotal(data.total);
        } catch {
            void message.error('加载 SKU 列表失败');
        } finally {
            setLoading(false);
        }
    }, [query, page, activeCustomer, message]);

    useEffect(() => {
        void loadCustomers();
    }, [loadCustomers]);

    useEffect(() => {
        void loadSkus();
    }, [loadSkus]);

    const handleSearch = (value: string) => {
        setQuery(value);
        setPage(1);
    };

    const handleSync = async (customerId?: string) => {
        const targetId = customerId || (activeCustomer !== '__all__' && activeCustomer !== '__unassigned__' ? activeCustomer : '');
        if (!targetId) {
            void message.warning('请选择一个客户后再同步，或输入客户 ID');
            return;
        }
        setSyncing(true);
        try {
            const data = await apiFetch<{ synced: number; message: string }>(
                `/sku/sync?customer_id=${encodeURIComponent(targetId)}`,
                { method: 'POST' }
            );
            void message.success(`同步完成: ${data.synced} 个 SKU (${data.message})`);
            await loadCustomers();
            await loadSkus();
        } catch (err) {
            const errorMsg = err instanceof Error ? err.message : '同步失败';
            void message.error(errorMsg);
        } finally {
            setSyncing(false);
        }
    };

    const handleAddCustomerSync = async () => {
        if (!newCustomerId.trim()) {
            void message.warning('请输入客户 ID');
            return;
        }
        setAddSyncing(true);
        try {
            const data = await apiFetch<{ synced: number; message: string }>(
                `/sku/sync?customer_id=${encodeURIComponent(newCustomerId.trim())}`,
                { method: 'POST' }
            );
            void message.success(`同步完成: ${data.synced} 个 SKU`);
            setNewCustomerId('');
            setSyncModalOpen(false);
            await loadCustomers();
            setActiveCustomer(newCustomerId.trim());
        } catch (err) {
            const errorMsg = err instanceof Error ? err.message : '同步失败';
            void message.error(errorMsg);
        } finally {
            setAddSyncing(false);
        }
    };

    const handleTestMatch = async () => {
        if (!testInput.trim()) return;
        setTesting(true);
        try {
            const names = testInput.split(/[,，\n]/).map((s) => s.trim()).filter(Boolean);
            const data = await apiFetch<{ results: MatchResult[] }>(
                '/sku/match',
                { method: 'POST', body: JSON.stringify({ names }) }
            );
            setTestResults(data.results);
        } catch {
            void message.error('匹配测试失败');
        } finally {
            setTesting(false);
        }
    };

    const columns: ColumnsType<SKU> = [
        {
            title: 'SKU ID',
            dataIndex: 'gm_sku_id',
            width: 120,
            render: (id: string) => <Text code style={{ fontSize: 12 }}>{id}</Text>,
        },
        {
            title: '商品名',
            dataIndex: 'name',
            width: 200,
            render: (name: string) => <Text strong>{name}</Text>,
        },
        {
            title: '单位',
            dataIndex: 'std_unit',
            width: 80,
            render: (unit: string | null, record: SKU) => {
                if (record.sale_unit && record.sale_unit !== unit) {
                    return `${unit || '-'} / ${record.sale_unit}`;
                }
                return unit || '-';
            },
        },
        {
            title: '单价',
            dataIndex: 'sale_price',
            width: 100,
            render: (price: number | null) => (
                price != null && price > 0
                    ? <Text type="success" strong>¥{price.toFixed(2)}</Text>
                    : <Text type="secondary">-</Text>
            ),
        },
        {
            title: '起订量',
            dataIndex: 'sale_num_least',
            width: 80,
            render: (v: number | null) => v != null ? v : '-',
        },
        {
            title: '状态',
            dataIndex: 'is_active',
            width: 60,
            render: (active: boolean) => (
                <Tag color={active ? 'green' : 'default'}>{active ? '启用' : '停用'}</Tag>
            ),
        },
    ];

    // Build tab items
    const tabItems = [
        {
            key: '__all__',
            label: (
                <span>全部</span>
            ),
        },
        ...customers.map((c) => ({
            key: c.customer_id,
            label: (
                <span>
                    客户 {c.customer_id}
                    <Badge
                        count={c.sku_count}
                        style={{ marginLeft: 6, backgroundColor: '#52c41a' }}
                        overflowCount={99999}
                    />
                </span>
            ),
        })),
        ...(unassignedCount > 0 ? [{
            key: '__unassigned__',
            label: (
                <span>
                    未分配
                    <Badge count={unassignedCount} style={{ marginLeft: 6 }} overflowCount={99999} />
                </span>
            ),
        }] : []),
    ];

    const showSyncButton = activeCustomer !== '__all__' && activeCustomer !== '__unassigned__';

    return (
        <div>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
                <Title level={3} style={{ margin: 0 }}>SKU 商品管理</Title>
                <Space>
                    <Button
                        icon={<PlusCircleOutlined />}
                        onClick={() => setSyncModalOpen(true)}
                    >
                        添加客户并同步
                    </Button>
                    {showSyncButton && (
                        <Button
                            type="primary"
                            icon={<SyncOutlined spin={syncing} />}
                            loading={syncing}
                            onClick={() => void handleSync()}
                        >
                            从观麦同步
                        </Button>
                    )}
                </Space>
            </div>

            {/* Customer Tabs */}
            {(customers.length > 0 || unassignedCount > 0) && (
                <Tabs
                    activeKey={activeCustomer}
                    onChange={(key) => {
                        setActiveCustomer(key);
                        setPage(1);
                        setQuery('');
                    }}
                    items={tabItems}
                    style={{ marginBottom: 16 }}
                />
            )}

            <Space direction="vertical" size="middle" style={{ width: '100%' }}>
                {/* Search + Match Test */}
                <Card size="small">
                    <Space style={{ width: '100%', justifyContent: 'space-between' }} wrap>
                        <Space>
                            <Search
                                placeholder="搜索商品名..."
                                allowClear
                                onSearch={handleSearch}
                                style={{ width: 300 }}
                                prefix={<SearchOutlined />}
                            />
                            <Text type="secondary">共 {total} 个商品</Text>
                        </Space>
                        <Space>
                            <Input
                                placeholder="输入测试名称（逗号分隔）"
                                value={testInput}
                                onChange={(e) => setTestInput(e.target.value)}
                                onPressEnter={() => void handleTestMatch()}
                                style={{ width: 250 }}
                            />
                            <Button
                                icon={<ExperimentOutlined />}
                                onClick={() => void handleTestMatch()}
                                loading={testing}
                            >
                                测试匹配
                            </Button>
                        </Space>
                    </Space>

                    {testResults.length > 0 && (
                        <div style={{ marginTop: 12, padding: 12, background: '#fafafa', borderRadius: 8 }}>
                            <Text strong style={{ marginBottom: 8, display: 'block' }}>匹配结果：</Text>
                            {testResults.map((r, i) => (
                                <div key={i} style={{ display: 'flex', justifyContent: 'space-between', padding: '4px 0' }}>
                                    <span>{r.raw_name}</span>
                                    <span>
                                        → {r.sku_name || '无匹配'}{' '}
                                        <Tag color={r.confidence >= 0.85 ? 'green' : r.confidence >= 0.6 ? 'orange' : 'red'}>
                                            {(r.confidence * 100).toFixed(0)}%
                                        </Tag>
                                    </span>
                                </div>
                            ))}
                        </div>
                    )}
                </Card>

                {/* SKU Table */}
                <Table
                    columns={columns}
                    dataSource={skus}
                    rowKey="gm_sku_id"
                    loading={loading}
                    size="small"
                    pagination={{
                        current: page,
                        pageSize,
                        total,
                        showSizeChanger: false,
                        showQuickJumper: true,
                        showTotal: (t) => `共 ${t} 个`,
                        onChange: (p) => setPage(p),
                    }}
                />
            </Space>

            {/* Add Customer + Sync Modal */}
            <Modal
                title="添加客户并同步 SKU"
                open={syncModalOpen}
                onCancel={() => setSyncModalOpen(false)}
                onOk={() => void handleAddCustomerSync()}
                confirmLoading={addSyncing}
                okText="同步"
            >
                <div style={{ marginBottom: 16 }}>
                    <Text type="secondary">
                        输入观麦客户 ID（sid），将从该客户的报价单同步 SKU 目录（包含单价信息）。
                        可以在观麦后台的客户管理中找到客户 ID。
                    </Text>
                </div>
                <Input
                    placeholder="客户 ID (sid)"
                    value={newCustomerId}
                    onChange={(e) => setNewCustomerId(e.target.value)}
                    onPressEnter={() => void handleAddCustomerSync()}
                    size="large"
                />
            </Modal>
        </div>
    );
}
