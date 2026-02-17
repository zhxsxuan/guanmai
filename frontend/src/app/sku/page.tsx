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
} from 'antd';
import {
    SearchOutlined,
    ExperimentOutlined,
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

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
    const token = typeof window !== 'undefined' ? localStorage.getItem('auth_token') : null;
    const headers: Record<string, string> = { 'Content-Type': 'application/json' };
    if (token) headers['Authorization'] = `Bearer ${token}`;
    const res = await fetch(`${API_BASE}${path}`, { ...init, headers: { ...headers, ...init?.headers } });
    if (!res.ok) throw new Error(`API error: ${res.status}`);
    return res.json();
}

export default function SKUPage() {
    const { message } = App.useApp();
    const [skus, setSkus] = useState<SKU[]>([]);
    const [total, setTotal] = useState(0);
    const [loading, setLoading] = useState(false);
    const [query, setQuery] = useState('');
    const [page, setPage] = useState(1);
    const pageSize = 20;

    // Match testing
    const [testInput, setTestInput] = useState('');
    const [testResults, setTestResults] = useState<MatchResult[]>([]);
    const [testing, setTesting] = useState(false);

    const loadSkus = useCallback(async () => {
        setLoading(true);
        try {
            const data = await apiFetch<{ items: SKU[]; total: number }>(
                `/sku/list?q=${encodeURIComponent(query)}&page=${page}&page_size=${pageSize}`
            );
            setSkus(data.items);
            setTotal(data.total);
        } catch {
            void message.error('加载 SKU 列表失败');
        } finally {
            setLoading(false);
        }
    }, [query, page, message]);

    useEffect(() => {
        void loadSkus();
    }, [loadSkus]);

    const handleSearch = (value: string) => {
        setQuery(value);
        setPage(1);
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
            width: 60,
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
            width: 80,
            render: (price: number | null) => price != null ? `¥${price.toFixed(2)}` : '-',
        },
        {
            title: '起订量',
            dataIndex: 'sale_num_least',
            width: 70,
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

    return (
        <div>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
                <Title level={3} style={{ margin: 0 }}>SKU 商品管理</Title>
                <Text type="secondary">共 {total} 个商品</Text>
            </div>

            <Space orientation="vertical" size="middle" style={{ width: '100%' }}>
                {/* Search + Match Test */}
                <Card size="small">
                    <Space style={{ width: '100%', justifyContent: 'space-between' }} wrap>
                        <Search
                            placeholder="搜索商品名..."
                            allowClear
                            onSearch={handleSearch}
                            style={{ width: 300 }}
                            prefix={<SearchOutlined />}
                        />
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
        </div>
    );
}
