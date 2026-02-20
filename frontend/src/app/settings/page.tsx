'use client';

import React, { useCallback, useEffect, useState } from 'react';
import {
    Button,
    Card,
    Divider,
    Form,
    Input,
    Modal,
    Popconfirm,
    Space,
    Table,
    Tag,
    Typography,
    App,
    Empty,
} from 'antd';
import {
    DeleteOutlined,
    PlusOutlined,
    TeamOutlined,
    LinkOutlined,
} from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';

import type { OperatorInfo, GroupBindingInfo } from '@/types/auth';
import {
    fetchOperators,
    createOperator,
    deleteOperator,
    fetchGroupBindings,
    createGroupBinding,
    deleteGroupBinding,
} from '@/services/api';

const { Title } = Typography;

export default function SettingsPage() {
    const { message } = App.useApp();

    // ── Operators ──────────────────────────────────────────────────────
    const [operators, setOperators] = useState<OperatorInfo[]>([]);
    const [opLoading, setOpLoading] = useState(false);
    const [opModalOpen, setOpModalOpen] = useState(false);
    const [opForm] = Form.useForm<{ username: string; password: string; display_name: string }>();

    const loadOperators = useCallback(async () => {
        setOpLoading(true);
        try {
            setOperators(await fetchOperators());
        } catch (err) {
            void message.error(err instanceof Error ? err.message : '加载失败');
        } finally {
            setOpLoading(false);
        }
    }, [message]);

    useEffect(() => {
        void loadOperators();
    }, [loadOperators]);

    const handleCreateOperator = async () => {
        try {
            const values = await opForm.validateFields();
            await createOperator(values);
            void message.success('操作员创建成功');
            setOpModalOpen(false);
            opForm.resetFields();
            void loadOperators();
        } catch (err) {
            if (err instanceof Error) void message.error(err.message);
        }
    };

    const handleDeleteOperator = async (id: string) => {
        try {
            await deleteOperator(id);
            void message.success('已删除');
            void loadOperators();
        } catch (err) {
            void message.error(err instanceof Error ? err.message : '删除失败');
        }
    };

    const operatorColumns: ColumnsType<OperatorInfo> = [
        { title: '用户名', dataIndex: 'username', key: 'username' },
        { title: '显示名', dataIndex: 'display_name', key: 'display_name' },
        {
            title: '角色',
            dataIndex: 'role',
            key: 'role',
            render: (role: string) => (
                <Tag color={role === 'admin' ? 'blue' : 'default'}>
                    {role === 'admin' ? '管理员' : '操作员'}
                </Tag>
            ),
        },
        {
            title: '状态',
            dataIndex: 'is_active',
            key: 'is_active',
            render: (active: boolean) => (
                <Tag color={active ? 'green' : 'red'}>{active ? '启用' : '已禁用'}</Tag>
            ),
        },
        {
            title: '操作',
            key: 'action',
            render: (_: unknown, record: OperatorInfo) =>
                record.role !== 'admin' && (
                    <Popconfirm title="确认删除？" onConfirm={() => void handleDeleteOperator(record.id)}>
                        <Button type="link" danger icon={<DeleteOutlined />}>删除</Button>
                    </Popconfirm>
                ),
        },
    ];

    // ── Group Bindings ─────────────────────────────────────────────────
    const [groups, setGroups] = useState<GroupBindingInfo[]>([]);
    const [grpLoading, setGrpLoading] = useState(false);
    const [grpModalOpen, setGrpModalOpen] = useState(false);
    const [grpForm] = Form.useForm<{
        wx_group_id: string;
        wx_group_name: string;
        gm_customer_id?: string;
        gm_customer_name?: string;
    }>();

    const loadGroups = useCallback(async () => {
        setGrpLoading(true);
        try {
            setGroups(await fetchGroupBindings());
        } catch (err) {
            void message.error(err instanceof Error ? err.message : '加载失败');
        } finally {
            setGrpLoading(false);
        }
    }, [message]);

    useEffect(() => {
        void loadGroups();
    }, [loadGroups]);

    const handleCreateGroup = async () => {
        try {
            const values = await grpForm.validateFields();
            await createGroupBinding(values);
            void message.success('微信群绑定成功');
            setGrpModalOpen(false);
            grpForm.resetFields();
            void loadGroups();
        } catch (err) {
            if (err instanceof Error) void message.error(err.message);
        }
    };

    const handleDeleteGroup = async (id: string) => {
        try {
            await deleteGroupBinding(id);
            void message.success('已解绑');
            void loadGroups();
        } catch (err) {
            void message.error(err instanceof Error ? err.message : '解绑失败');
        }
    };

    const groupColumns: ColumnsType<GroupBindingInfo> = [
        { title: '微信群 ID', dataIndex: 'wx_group_id', key: 'wx_group_id', ellipsis: true },
        { title: '群名称', dataIndex: 'wx_group_name', key: 'wx_group_name' },
        { title: '客户 ID', dataIndex: 'gm_customer_id', key: 'gm_customer_id', render: (v: string) => v || '-' },
        { title: '客户名称', dataIndex: 'gm_customer_name', key: 'gm_customer_name', render: (v: string) => v || '-' },
        {
            title: '操作',
            key: 'action',
            render: (_: unknown, record: GroupBindingInfo) => (
                <Popconfirm title="确认解绑？" onConfirm={() => void handleDeleteGroup(record.id)}>
                    <Button type="link" danger icon={<DeleteOutlined />}>解绑</Button>
                </Popconfirm>
            ),
        },
    ];

    return (
        <div>
            {/* Operator Management */}
            <Card
                title={
                    <Space>
                        <TeamOutlined />
                        <span>操作员管理</span>
                    </Space>
                }
                extra={
                    <Button icon={<PlusOutlined />} type="primary" onClick={() => setOpModalOpen(true)}>
                        添加操作员
                    </Button>
                }
            >
                {operators.length === 0 && !opLoading ? (
                    <Empty description="暂无操作员" />
                ) : (
                    <Table<OperatorInfo>
                        columns={operatorColumns}
                        dataSource={operators}
                        rowKey="id"
                        loading={opLoading}
                        pagination={false}
                    />
                )}
            </Card>

            <Divider />

            {/* Group Binding Management */}
            <Card
                title={
                    <Space>
                        <LinkOutlined />
                        <span>微信群绑定</span>
                    </Space>
                }
                extra={
                    <Button icon={<PlusOutlined />} type="primary" onClick={() => setGrpModalOpen(true)}>
                        绑定微信群
                    </Button>
                }
            >
                {groups.length === 0 && !grpLoading ? (
                    <Empty description="暂无绑定的微信群" />
                ) : (
                    <Table<GroupBindingInfo>
                        columns={groupColumns}
                        dataSource={groups}
                        rowKey="id"
                        loading={grpLoading}
                        pagination={false}
                    />
                )}
            </Card>

            {/* Add Operator Modal */}
            <Modal
                title="添加操作员"
                open={opModalOpen}
                onOk={() => void handleCreateOperator()}
                onCancel={() => {
                    setOpModalOpen(false);
                    opForm.resetFields();
                }}
            >
                <Form form={opForm} layout="vertical">
                    <Form.Item name="display_name" label="姓名" rules={[{ required: true }]}>
                        <Input placeholder="操作员姓名" />
                    </Form.Item>
                    <Form.Item name="username" label="用户名" rules={[{ required: true }, { min: 2 }]}>
                        <Input placeholder="登录用户名" />
                    </Form.Item>
                    <Form.Item name="password" label="密码" rules={[{ required: true }, { min: 6 }]}>
                        <Input.Password placeholder="至少 6 位" />
                    </Form.Item>
                </Form>
            </Modal>

            {/* Add Group Binding Modal */}
            <Modal
                title="绑定微信群"
                open={grpModalOpen}
                onOk={() => void handleCreateGroup()}
                onCancel={() => {
                    setGrpModalOpen(false);
                    grpForm.resetFields();
                }}
            >
                <Form form={grpForm} layout="vertical">
                    <Form.Item name="wx_group_id" label="微信群 ID" rules={[{ required: true }]}>
                        <Input placeholder="从消息推送中获取" />
                    </Form.Item>
                    <Form.Item name="wx_group_name" label="群名称">
                        <Input placeholder="方便辨认（可选）" />
                    </Form.Item>
                    <Form.Item name="gm_customer_id" label="观麦客户 ID">
                        <Input placeholder="观麦系统中的客户 sid（可选）" />
                    </Form.Item>
                    <Form.Item name="gm_customer_name" label="客户名称">
                        <Input placeholder="客户名称，方便辨认（可选）" />
                    </Form.Item>
                </Form>
            </Modal>
        </div>
    );
}
