'use client';

import React, { useEffect, useState } from 'react';
import { Table, Button, Space, Card, Statistic, Row, Col, Typography, Tag, Modal, message, Progress } from 'antd';
import { PlusOutlined, EditOutlined, DeleteOutlined, ShopOutlined, HistoryOutlined } from '@ant-design/icons';
import type { AdminMerchantInfo } from '@/types/auth';
import { fetchAdminMerchants, fetchAdminMerchantQuota, deleteAdminMerchant } from '@/services/api';
import AdminMerchantModal from '@/components/AdminMerchantModal';

const { Title, Text } = Typography;

export default function AdminPage() {
    const [merchants, setMerchants] = useState<AdminMerchantInfo[]>([]);
    const [loading, setLoading] = useState(true);
    const [modalOpen, setModalOpen] = useState(false);
    const [selectedMerchant, setSelectedMerchant] = useState<AdminMerchantInfo | null>(null);

    const [quotas, setQuotas] = useState<Record<string, { upstream_quota?: number | null, upstream_quota_error?: string | null, loading: boolean }>>({});

    const loadData = async () => {
        setLoading(true);
        try {
            const data = await fetchAdminMerchants();
            setMerchants(data);

            // Initialize loading states for all merchants
            const initialQuotas: Record<string, any> = {};
            data.forEach(m => {
                initialQuotas[m.id] = { loading: true };
            });
            setQuotas(initialQuotas);

            // Fetch quotas asynchronously
            data.forEach(async (m) => {
                try {
                    const quotaInfo = await fetchAdminMerchantQuota(m.id);
                    setQuotas(prev => ({
                        ...prev,
                        [m.id]: {
                            ...quotaInfo,
                            loading: false
                        }
                    }));
                } catch (error) {
                    setQuotas(prev => ({
                        ...prev,
                        [m.id]: {
                            upstream_quota_error: '无法连接服务: ' + (error instanceof Error ? error.message : String(error)),
                            loading: false
                        }
                    }));
                }
            });
        } catch (error) {
            if (error instanceof Error) {
                message.error('加载商户列表失败: ' + error.message);
            }
        } finally {
            setLoading(false);
        }
    };

    useEffect(() => {
        void loadData();
    }, []);

    const handleDelete = (merchant: AdminMerchantInfo) => {
        Modal.confirm({
            title: '删除商户',
            content: `确定要删除商户 "${merchant.name}" 吗？此操作会同时删除该商户下的所有用户和数据。`,
            okText: '确定',
            okType: 'danger',
            cancelText: '取消',
            onOk: async () => {
                try {
                    await deleteAdminMerchant(merchant.id);
                    message.success('商户已删除');
                    void loadData();
                } catch (error) {
                    if (error instanceof Error) {
                        message.error(error.message);
                    }
                }
            },
        });
    };

    const columns = [
        {
            title: '商户名称 / ID',
            key: 'name',
            width: 250,
            render: (_: any, record: AdminMerchantInfo) => (
                <Space direction="vertical" size={0}>
                    <Text strong>{record.name}</Text>
                    <Text type="secondary" style={{ fontSize: '12px' }}>{record.id}</Text>
                </Space>
            ),
        },
        {
            title: '观麦关联',
            key: 'gm',
            width: 200,
            render: (_: any, record: AdminMerchantInfo) => (
                <Space direction="vertical" size={2}>
                    {record.gm_station_id && <Tag color="blue">Station: {record.gm_station_id}</Tag>}
                    {record.gm_group_id && <Tag color="cyan">Group: {record.gm_group_id}</Tag>}
                    {!record.gm_station_id && !record.gm_group_id && <Text type="secondary">未绑定</Text>}
                </Space>
            ),
        },
        {
            title: '额度状态',
            key: 'quota',
            width: 300,
            render: (_: any, record: AdminMerchantInfo) => {
                const q = quotas[record.id];
                if (!q || q.loading) {
                    return <Text type="secondary" style={{ fontSize: 12 }}>加载中...</Text>;
                }

                if (q.upstream_quota_error) {
                    return (
                        <div style={{ width: '100%' }}>
                            <Text type="danger" style={{ fontSize: 12 }}>
                                {q.upstream_quota_error}
                            </Text>
                        </div>
                    );
                }

                if (q.upstream_quota !== undefined && q.upstream_quota !== null) {
                    return (
                        <div style={{ width: '100%' }}>
                            <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
                                <Text style={{ fontSize: 12 }}>剩余额度: {q.upstream_quota}</Text>
                            </div>
                            <Progress
                                percent={100} // Since we only know remaining, not total
                                size="small"
                                status="active"
                                showInfo={false}
                            />
                        </div>
                    );
                }

                return <Text type="secondary" style={{ fontSize: 12 }}>无数据</Text>;
            },
        },
        {
            title: '状态',
            dataIndex: 'is_active',
            key: 'status',
            render: (active: boolean) => (
                <Tag color={active ? 'green' : 'red'}>{active ? '正常' : '已禁用'}</Tag>
            ),
        },
        {
            title: '操作',
            key: 'action',
            render: (_: any, record: AdminMerchantInfo) => (
                <Space size="middle">
                    <Button
                        type="text"
                        icon={<EditOutlined />}
                        onClick={() => {
                            setSelectedMerchant(record);
                            setModalOpen(true);
                        }}
                    >
                        编辑
                    </Button>
                    <Button
                        type="text"
                        danger
                        icon={<DeleteOutlined />}
                        onClick={() => handleDelete(record)}
                    >
                        删除
                    </Button>
                </Space>
            ),
        },
    ];

    const totalStats = {
        merchants: merchants.length,
        active: merchants.filter(m => m.is_active).length,
        totalUsed: merchants.reduce((acc, m) => acc + m.quota_used, 0),
    };

    return (
        <div style={{ padding: '4px' }}>
            <Row gutter={16} style={{ marginBottom: 24 }}>
                <Col span={8}>
                    <Card bordered={false} className="stat-card">
                        <Statistic
                            title="总商户数"
                            value={totalStats.merchants}
                            prefix={<ShopOutlined />}
                        />
                    </Card>
                </Col>
                <Col span={8}>
                    <Card bordered={false} className="stat-card">
                        <Statistic
                            title="活跃商户"
                            value={totalStats.active}
                            valueStyle={{ color: '#3f8600' }}
                        />
                    </Card>
                </Col>
                <Col span={8}>
                    <Card bordered={false} className="stat-card">
                        <Statistic
                            title="全平台已消耗条目"
                            value={totalStats.totalUsed}
                            prefix={<HistoryOutlined />}
                        />
                    </Card>
                </Col>
            </Row>

            <Card
                title={
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                        <Title level={4} style={{ margin: 0 }}>商户列表</Title>
                        <Button
                            type="primary"
                            icon={<PlusOutlined />}
                            onClick={() => {
                                setSelectedMerchant(null);
                                setModalOpen(true);
                            }}
                        >
                            新增商户
                        </Button>
                    </div>
                }
            >
                <Table
                    columns={columns}
                    dataSource={merchants}
                    rowKey="id"
                    loading={loading}
                    pagination={{ pageSize: 10 }}
                />
            </Card>

            <AdminMerchantModal
                open={modalOpen}
                merchant={selectedMerchant}
                onClose={() => setModalOpen(false)}
                onSuccess={loadData}
            />
        </div>
    );
}
