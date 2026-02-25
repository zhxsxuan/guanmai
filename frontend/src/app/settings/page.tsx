'use client';

import React, { useCallback, useEffect, useState } from 'react';
import {
    App,
    Button,
    Card,
    Divider,
    Empty,
    Form,
    Input,
    Modal,
    Popconfirm,
    Space,
    Table,
    Tag,
    Typography,
    Select,
} from 'antd';
import { DeleteOutlined, LinkOutlined, PlusOutlined, TeamOutlined } from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';

import type { GroupBindingInfo, OperatorInfo } from '@/types/auth';
import {
    createGroupBinding,
    createOperator,
    deleteGroupBinding,
    deleteOperator,
    fetchGroupBindings,
    fetchOperators,
} from '@/services/api';

const { Text } = Typography;

type GroupForm = {
    wx_group_id: string;
    wx_group_name: string;
    gm_customer_id?: string;
    gm_customer_name?: string;
    salemenu_ids?: string[];
    store_mappings_text?: string;
};

function parseStoreMappings(input?: string): Record<string, string> | undefined {
    const s = (input ?? '').trim();
    if (!s) return undefined;
    const parsed = JSON.parse(s) as unknown;
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
        throw new Error('门店映射必须是 JSON 对象，例如 {"柠檬":"S12345"}');
    }

    const out: Record<string, string> = {};
    for (const [k, v] of Object.entries(parsed as Record<string, unknown>)) {
        const key = String(k).trim();
        const value = String(v ?? '').trim();
        if (!key || !value) continue;
        out[key] = value;
    }
    return Object.keys(out).length ? out : undefined;
}

export default function SettingsPage() {
    const { message } = App.useApp();

    const [operators, setOperators] = useState<OperatorInfo[]>([]);
    const [opLoading, setOpLoading] = useState(false);
    const [opModalOpen, setOpModalOpen] = useState(false);
    const [opForm] = Form.useForm<{ username: string; password: string; display_name: string }>();

    const [groups, setGroups] = useState<GroupBindingInfo[]>([]);
    const [grpLoading, setGrpLoading] = useState(false);
    const [grpModalOpen, setGrpModalOpen] = useState(false);
    const [grpForm] = Form.useForm<GroupForm>();

    const loadOperators = useCallback(async () => {
        setOpLoading(true);
        try {
            setOperators(await fetchOperators());
        } catch (err) {
            void message.error(err instanceof Error ? err.message : '加载操作员失败');
        } finally {
            setOpLoading(false);
        }
    }, [message]);

    const loadGroups = useCallback(async () => {
        setGrpLoading(true);
        try {
            setGroups(await fetchGroupBindings());
        } catch (err) {
            void message.error(err instanceof Error ? err.message : '加载群绑定失败');
        } finally {
            setGrpLoading(false);
        }
    }, [message]);

    useEffect(() => {
        void loadOperators();
        void loadGroups();
    }, [loadOperators, loadGroups]);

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

    const handleCreateGroup = async () => {
        try {
            const values = await grpForm.validateFields();
            const store_mappings = parseStoreMappings(values.store_mappings_text);
            await createGroupBinding({
                wx_group_id: values.wx_group_id,
                wx_group_name: values.wx_group_name,
                gm_customer_id: values.gm_customer_id,
                gm_customer_name: values.gm_customer_name,
                salemenu_ids: values.salemenu_ids,
                store_mappings,
            });
            void message.success('群绑定创建成功');
            setGrpModalOpen(false);
            grpForm.resetFields();
            void loadGroups();
        } catch (err) {
            if (err instanceof Error) void message.error(err.message);
        }
    };

    const operatorColumns: ColumnsType<OperatorInfo> = [
        { title: '用户名', dataIndex: 'username', key: 'username' },
        { title: '显示名', dataIndex: 'display_name', key: 'display_name' },
        {
            title: '角色',
            dataIndex: 'role',
            key: 'role',
            render: (role: string) => <Tag color={role === 'admin' ? 'blue' : 'default'}>{role}</Tag>,
        },
        {
            title: '状态',
            dataIndex: 'is_active',
            key: 'is_active',
            render: (active: boolean) => <Tag color={active ? 'green' : 'red'}>{active ? '启用' : '禁用'}</Tag>,
        },
        {
            title: '操作',
            key: 'action',
            render: (_: unknown, record: OperatorInfo) =>
                record.role !== 'admin' ? (
                    <Popconfirm title="确认删除该操作员？" onConfirm={() => void deleteOperator(record.id).then(loadOperators)}>
                        <Button type="link" danger icon={<DeleteOutlined />}>删除</Button>
                    </Popconfirm>
                ) : null,
        },
    ];

    const groupColumns: ColumnsType<GroupBindingInfo> = [
        { title: '微信群 ID', dataIndex: 'wx_group_id', key: 'wx_group_id', ellipsis: true },
        { title: '群名称', dataIndex: 'wx_group_name', key: 'wx_group_name' },
        { title: '默认客户ID', dataIndex: 'gm_customer_id', key: 'gm_customer_id', render: (v?: string) => v || '-' },
        {
            title: '报价单',
            dataIndex: 'salemenu_ids',
            key: 'salemenu_ids',
            render: (v?: string[]) => v && v.length ? <Space size={[0, 4]} wrap>{v.map((id) => <Tag key={id}>{id}</Tag>)}</Space> : '-',
        },
        {
            title: '门店映射',
            dataIndex: 'store_mappings',
            key: 'store_mappings',
            render: (v?: Record<string, string>) => {
                if (!v || !Object.keys(v).length) return '-';
                return (
                    <Space size={[0, 4]} wrap>
                        {Object.entries(v).map(([k, val]) => (
                            <Tag color="purple" key={`${k}-${val}`}>{`${k}→${val}`}</Tag>
                        ))}
                    </Space>
                );
            },
        },
        {
            title: '操作',
            key: 'action',
            render: (_: unknown, record: GroupBindingInfo) => (
                <Popconfirm title="确认解绑该微信群？" onConfirm={() => void deleteGroupBinding(record.id).then(loadGroups)}>
                    <Button type="link" danger icon={<DeleteOutlined />}>解绑</Button>
                </Popconfirm>
            ),
        },
    ];

    return (
        <div>
            <Card
                title={<Space><TeamOutlined /><span>操作员管理</span></Space>}
                extra={<Button icon={<PlusOutlined />} type="primary" onClick={() => setOpModalOpen(true)}>新增操作员</Button>}
            >
                {operators.length === 0 && !opLoading ? (
                    <Empty description="暂无操作员" />
                ) : (
                    <Table columns={operatorColumns} dataSource={operators} rowKey="id" loading={opLoading} pagination={false} />
                )}
            </Card>

            <Divider />

            <Card
                title={<Space><LinkOutlined /><span>微信群绑定</span></Space>}
                extra={<Button icon={<PlusOutlined />} type="primary" onClick={() => setGrpModalOpen(true)}>新增群绑定</Button>}
            >
                {groups.length === 0 && !grpLoading ? (
                    <Empty description="暂无群绑定" />
                ) : (
                    <Table columns={groupColumns} dataSource={groups} rowKey="id" loading={grpLoading} pagination={false} />
                )}
            </Card>

            <Modal
                title="新增操作员"
                open={opModalOpen}
                onOk={() => void handleCreateOperator()}
                onCancel={() => {
                    setOpModalOpen(false);
                    opForm.resetFields();
                }}
            >
                <Form form={opForm} layout="vertical">
                    <Form.Item name="display_name" label="姓名" rules={[{ required: true }]}>
                        <Input />
                    </Form.Item>
                    <Form.Item name="username" label="用户名" rules={[{ required: true }, { min: 2 }]}>
                        <Input />
                    </Form.Item>
                    <Form.Item name="password" label="密码" rules={[{ required: true }, { min: 6 }]}>
                        <Input.Password />
                    </Form.Item>
                </Form>
            </Modal>

            <Modal
                title="新增群绑定"
                open={grpModalOpen}
                onOk={() => void handleCreateGroup()}
                onCancel={() => {
                    setGrpModalOpen(false);
                    grpForm.resetFields();
                }}
                width={760}
            >
                <Form form={grpForm} layout="vertical">
                    <Form.Item name="wx_group_id" label="微信群ID" rules={[{ required: true }]}>
                        <Input placeholder="来自 webhook 的 session/group_id" />
                    </Form.Item>
                    <Form.Item name="wx_group_name" label="群名称">
                        <Input />
                    </Form.Item>
                    <Form.Item name="gm_customer_id" label="默认观麦客户ID">
                        <Input placeholder="单门店场景下使用" />
                    </Form.Item>
                    <Form.Item name="gm_customer_name" label="默认观麦客户名称">
                        <Input />
                    </Form.Item>
                    <Form.Item name="salemenu_ids" label="报价单ID列表">
                        <Select mode="tags" placeholder="输入后回车，可多个" style={{ width: '100%' }} />
                    </Form.Item>
                    <Form.Item
                        name="store_mappings_text"
                        label="门店别名映射(JSON)"
                        extra={<Text type="secondary">矩阵拆单使用，示例：{`{"柠檬":"S12345","前海HOP":"S56789"}`}</Text>}
                    >
                        <Input.TextArea rows={4} placeholder='{"柠檬":"S12345"}' />
                    </Form.Item>
                </Form>
            </Modal>
        </div>
    );
}
