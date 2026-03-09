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
import { DeleteOutlined, EditOutlined, LinkOutlined, MinusCircleOutlined, PlusOutlined, TeamOutlined, RobotOutlined } from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';

import type { GroupBindingInfo, OperatorInfo } from '@/types/auth';
import {
    createGroupBinding,
    createOperator,
    deleteGroupBinding,
    deleteOperator,
    fetchGroupBindings,
    fetchOperators,
    updateGroupBinding,
    apiFetch,
} from '@/services/api';

const { Text } = Typography;

/* ────────────── Types ────────────── */

type GroupForm = {
    wx_group_id: string;
    wx_group_name: string;
    gm_customer_id?: string;
    gm_customer_name?: string;
    salemenu_ids?: string[];
    store_rows?: { alias: string; customer_id: string }[];
    reviewer_user_ids?: string[];
};

type SalemenuOption = { id: string; name: string };
type GMCustomer = { customer_id: string; customer_name: string };
type WxGroupOption = { wxid: string; nickname: string; member_count: number };

/* ────────────── Component ────────────── */

export default function SettingsPage() {
    const { message } = App.useApp();

    /* ── Operator state ── */
    const [operators, setOperators] = useState<OperatorInfo[]>([]);
    const [opLoading, setOpLoading] = useState(false);
    const [opModalOpen, setOpModalOpen] = useState(false);
    const [opForm] = Form.useForm<{ username: string; password: string; display_name: string }>();

    /* ── Group binding state ── */
    const [groups, setGroups] = useState<GroupBindingInfo[]>([]);
    const [grpLoading, setGrpLoading] = useState(false);
    const [grpModalOpen, setGrpModalOpen] = useState(false);
    const [editingBinding, setEditingBinding] = useState<GroupBindingInfo | null>(null);
    const [grpForm] = Form.useForm<GroupForm>();

    /* ── Selector options ── */
    const [salemenus, setSalemenus] = useState<SalemenuOption[]>([]);
    const [gmCustomers, setGmCustomers] = useState<GMCustomer[]>([]);
    const [optionsLoading, setOptionsLoading] = useState(false);

    /* -- WeChat group options from Youjiyun -- */
    const [wxGroups, setWxGroups] = useState<WxGroupOption[]>([]);
    const [wxGroupsLoading, setWxGroupsLoading] = useState(false);

    /* -- YJY config -- */
    const [yjyForm] = Form.useForm<{ yjy_access_key: string; yjy_access_secret: string; yjy_robot_key: string }>();
    const [yjySaving, setYjySaving] = useState(false);
    const [yjySecretSet, setYjySecretSet] = useState(false);

    /* ────────────── Data loading ────────────── */

    const loadOperators = useCallback(async () => {
        setOpLoading(true);
        try { setOperators(await fetchOperators()); }
        catch (err) { void message.error(err instanceof Error ? err.message : '加载操作员失败'); }
        finally { setOpLoading(false); }
    }, [message]);

    const loadGroups = useCallback(async () => {
        setGrpLoading(true);
        try { setGroups(await fetchGroupBindings()); }
        catch (err) { void message.error(err instanceof Error ? err.message : '加载群绑定失败'); }
        finally { setGrpLoading(false); }
    }, [message]);

    const loadOptions = useCallback(async () => {
        setOptionsLoading(true);
        try {
            const [smRes, custRes] = await Promise.all([
                apiFetch<{ data: SalemenuOption[] }>('/product/salemenus').catch(() => ({ data: [] })),
                apiFetch<{ customers: GMCustomer[]; total: number }>('/sku/gm-customers').catch(() => ({ customers: [], total: 0 })),
            ]);
            setSalemenus(smRes.data || []);
            setGmCustomers(custRes.customers || []);
        } catch { /* ignore */ }
        finally { setOptionsLoading(false); }
    }, []);

    useEffect(() => {
        void loadOperators();
        void loadGroups();
        void loadOptions();
        // Load WeChat groups from Youjiyun
        (async () => {
            setWxGroupsLoading(true);
            try {
                const data = await apiFetch<WxGroupOption[]>('/merchant/wx-groups');
                setWxGroups(Array.isArray(data) ? data : []);
            } catch { setWxGroups([]); }
            finally { setWxGroupsLoading(false); }
        })();
        // Load YJY config
        (async () => {
            try {
                const cfg = await apiFetch<{ yjy_access_key: string; yjy_access_secret_set: boolean; yjy_robot_key: string }>('/merchant/yjy-config');
                yjyForm.setFieldsValue({ yjy_access_key: cfg.yjy_access_key, yjy_robot_key: cfg.yjy_robot_key, yjy_access_secret: '' });
                setYjySecretSet(cfg.yjy_access_secret_set);
            } catch { /* not configured yet */ }
        })();
    }, [loadOperators, loadGroups, loadOptions, yjyForm]);

    /* ────────────── Handlers ────────────── */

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

    const handleSaveYjy = async () => {
        try {
            const values = await yjyForm.validateFields();
            const payload: Record<string, string> = {};
            if (values.yjy_access_key) payload.yjy_access_key = values.yjy_access_key;
            if (values.yjy_access_secret) payload.yjy_access_secret = values.yjy_access_secret;
            if (values.yjy_robot_key) payload.yjy_robot_key = values.yjy_robot_key;
            setYjySaving(true);
            await apiFetch('/merchant/yjy-config', { method: 'PATCH', body: JSON.stringify(payload), headers: { 'Content-Type': 'application/json' } });
            void message.success('有机云配置已保存，重启后生效');
            yjyForm.setFieldValue('yjy_access_secret', '');
            setYjySecretSet(true);
        } catch (err) {
            if (err instanceof Error) void message.error(err.message);
        } finally {
            setYjySaving(false);
        }
    };

    const openCreateGroup = () => {
        setEditingBinding(null);
        grpForm.resetFields();
        setGrpModalOpen(true);
    };

    const openEditGroup = (record: GroupBindingInfo) => {
        setEditingBinding(record);
        const storeRows = record.store_mappings
            ? Object.entries(record.store_mappings).map(([alias, cid]) => ({ alias, customer_id: cid }))
            : [];
        grpForm.setFieldsValue({
            wx_group_id: record.wx_group_id,
            wx_group_name: record.wx_group_name,
            gm_customer_id: record.gm_customer_id || undefined,
            gm_customer_name: record.gm_customer_name || undefined,
            salemenu_ids: record.salemenu_ids || [],
            store_rows: storeRows.length > 0 ? storeRows : undefined,
            reviewer_user_ids: record.reviewer_user_ids || [],
        });
        setGrpModalOpen(true);
    };

    const buildStoreMappings = (rows?: { alias: string; customer_id: string }[]): Record<string, string> | undefined => {
        if (!rows || rows.length === 0) return undefined;
        const out: Record<string, string> = {};
        for (const r of rows) {
            const a = r.alias?.trim();
            const c = r.customer_id?.trim();
            if (a && c) out[a] = c;
        }
        return Object.keys(out).length > 0 ? out : undefined;
    };

    const handleSaveGroup = async () => {
        try {
            const values = await grpForm.validateFields();
            const store_mappings = buildStoreMappings(values.store_rows);

            if (editingBinding) {
                // Update
                await updateGroupBinding(editingBinding.id, {
                    wx_group_name: values.wx_group_name,
                    gm_customer_id: values.gm_customer_id || null,
                    gm_customer_name: values.gm_customer_name || null,
                    salemenu_ids: values.salemenu_ids || [],
                    store_mappings: store_mappings || {},
                    reviewer_user_ids: values.reviewer_user_ids || [],
                });
                void message.success('群绑定更新成功');
            } else {
                // Create
                await createGroupBinding({
                    wx_group_id: values.wx_group_id,
                    wx_group_name: values.wx_group_name,
                    gm_customer_id: values.gm_customer_id,
                    gm_customer_name: values.gm_customer_name,
                    salemenu_ids: values.salemenu_ids,
                    store_mappings,
                    reviewer_user_ids: values.reviewer_user_ids,
                });
                void message.success('群绑定创建成功');
            }
            setGrpModalOpen(false);
            grpForm.resetFields();
            setEditingBinding(null);
            void loadGroups();
        } catch (err) {
            if (err instanceof Error) void message.error(err.message);
        }
    };

    /* ────────────── Table columns ────────────── */

    const operatorColumns: ColumnsType<OperatorInfo> = [
        { title: '用户名', dataIndex: 'username', key: 'username' },
        { title: '显示名', dataIndex: 'display_name', key: 'display_name' },
        {
            title: '角色', dataIndex: 'role', key: 'role',
            render: (role: string) => <Tag color={role === 'admin' ? 'blue' : 'default'}>{role}</Tag>,
        },
        {
            title: '状态', dataIndex: 'is_active', key: 'is_active',
            render: (active: boolean) => <Tag color={active ? 'green' : 'red'}>{active ? '启用' : '禁用'}</Tag>,
        },
        {
            title: '操作', key: 'action',
            render: (_: unknown, record: OperatorInfo) =>
                record.role !== 'admin' ? (
                    <Popconfirm title="确认删除该操作员？" onConfirm={() => void deleteOperator(record.id).then(loadOperators)}>
                        <Button type="link" danger icon={<DeleteOutlined />}>删除</Button>
                    </Popconfirm>
                ) : null,
        },
    ];

    const salemenuNameMap: Record<string, string> = {};
    for (const s of salemenus) salemenuNameMap[s.id] = s.name;

    const customerNameMap: Record<string, string> = {};
    for (const c of gmCustomers) customerNameMap[c.customer_id] = c.customer_name;

    const groupColumns: ColumnsType<GroupBindingInfo> = [
        { title: '微信群 ID', dataIndex: 'wx_group_id', key: 'wx_group_id', ellipsis: true, width: 180 },
        { title: '群名称', dataIndex: 'wx_group_name', key: 'wx_group_name', width: 120 },
        {
            title: '默认客户', key: 'gm_customer',
            render: (_: unknown, record: GroupBindingInfo) => {
                if (!record.gm_customer_id) return '-';
                const name = record.gm_customer_name || customerNameMap[record.gm_customer_id] || '';
                return name ? `${name} (${record.gm_customer_id})` : record.gm_customer_id;
            },
            width: 160,
        },
        {
            title: '报价单', dataIndex: 'salemenu_ids', key: 'salemenu_ids',
            render: (v?: string[]) => v && v.length ? (
                <Space size={[0, 4]} wrap>
                    {v.map((id) => {
                        const name = salemenuNameMap[id];
                        return <Tag key={id} color="blue">{name ? `${name}` : id}</Tag>;
                    })}
                </Space>
            ) : '-',
        },
        {
            title: '门店映射', dataIndex: 'store_mappings', key: 'store_mappings',
            render: (v?: Record<string, string>) => {
                if (!v || !Object.keys(v).length) return '-';
                return (
                    <Space size={[0, 4]} wrap>
                        {Object.entries(v).map(([alias, cid]) => {
                            const name = customerNameMap[cid];
                            return <Tag color="purple" key={`${alias}-${cid}`}>{alias}→{name || cid}</Tag>;
                        })}
                    </Space>
                );
            },
        },
        {
            title: '操作', key: 'action', width: 140,
            render: (_: unknown, record: GroupBindingInfo) => (
                <Space>
                    <Button type="link" icon={<EditOutlined />} onClick={() => openEditGroup(record)}>编辑</Button>
                    <Popconfirm title="确认解绑该微信群？" onConfirm={() => void deleteGroupBinding(record.id).then(loadGroups)}>
                        <Button type="link" danger icon={<DeleteOutlined />}>解绑</Button>
                    </Popconfirm>
                </Space>
            ),
        },
    ];

    /* ────────────── Select options ────────────── */

    const salemenuOptions = salemenus.map((s) => ({
        label: `${s.name} (${s.id})`,
        value: s.id,
    }));

    const customerOptions = gmCustomers.map((c) => ({
        label: `${c.customer_name} (${c.customer_id})`,
        value: c.customer_id,
    }));

    /* ────────────── Render ────────────── */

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

            <Card title={<Space><RobotOutlined /><span>微信机器人配置（有机云）</span></Space>}>
                <Form form={yjyForm} layout="vertical" style={{ maxWidth: 500 }}>
                    <Form.Item name="yjy_access_key" label="有机云账号 (accessKey)">
                        <Input placeholder="有机云后台的登录账号" />
                    </Form.Item>
                    <Form.Item
                        name="yjy_access_secret"
                        label="有机云密码 (accessSecret)"
                        extra={yjySecretSet ? <Text type="success">已设置，留空则不修改</Text> : undefined}
                    >
                        <Input.Password placeholder={yjySecretSet ? '已设置，留空不修改' : '有机云后台的登录密码'} />
                    </Form.Item>
                    <Form.Item name="yjy_robot_key" label="机器人 Key (robotKey)">
                        <Input placeholder="要使用的机器人的 robotKey" />
                    </Form.Item>
                    <Form.Item>
                        <Button type="primary" loading={yjySaving} onClick={() => void handleSaveYjy()}>保存配置</Button>
                    </Form.Item>
                </Form>
            </Card>

            <Divider />

            <Card
                title={<Space><LinkOutlined /><span>微信群绑定</span></Space>}
                extra={<Button icon={<PlusOutlined />} type="primary" onClick={openCreateGroup}>新增群绑定</Button>}
            >
                {groups.length === 0 && !grpLoading ? (
                    <Empty description="暂无群绑定" />
                ) : (
                    <Table columns={groupColumns} dataSource={groups} rowKey="id" loading={grpLoading} pagination={false} />
                )}
            </Card>

            {/* ── Operator Modal ── */}
            <Modal
                title="新增操作员"
                open={opModalOpen}
                onOk={() => void handleCreateOperator()}
                onCancel={() => { setOpModalOpen(false); opForm.resetFields(); }}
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

            {/* ── Group Binding Modal (Create / Edit) ── */}
            <Modal
                title={editingBinding ? '编辑群绑定' : '新增群绑定'}
                open={grpModalOpen}
                onOk={() => void handleSaveGroup()}
                onCancel={() => { setGrpModalOpen(false); grpForm.resetFields(); setEditingBinding(null); }}
                width={800}
                destroyOnClose
            >
                <Form form={grpForm} layout="vertical">
                    <Form.Item name="wx_group_id" label="微信群" rules={[{ required: true, message: '请选择微信群' }]}>
                        {wxGroups.length > 0 ? (
                            <Select
                                showSearch
                                placeholder="选择微信群"
                                loading={wxGroupsLoading}
                                disabled={!!editingBinding}
                                options={wxGroups.map((g) => ({
                                    label: `${g.nickname} (${g.member_count}人)`,
                                    value: g.wxid,
                                }))}
                                filterOption={(input, option) =>
                                    (option?.label ?? '').toLowerCase().includes(input.toLowerCase())
                                }
                                onChange={(wxid: string) => {
                                    const found = wxGroups.find((g) => g.wxid === wxid);
                                    if (found) grpForm.setFieldValue('wx_group_name', found.nickname);
                                }}
                            />
                        ) : (
                            <Input placeholder="微信群 wxid（如 123456@chatroom）" disabled={!!editingBinding} />
                        )}
                    </Form.Item>
                    <Form.Item name="wx_group_name" label="群名称（展示用）">
                        <Input placeholder="选择群后自动填入" />
                    </Form.Item>

                    <Divider plain>默认客户（单门店场景）</Divider>

                    <Form.Item name="gm_customer_id" label="默认观麦客户">
                        <Select
                            showSearch
                            allowClear
                            placeholder="选择客户"
                            loading={optionsLoading}
                            options={customerOptions}
                            filterOption={(input, option) =>
                                (option?.label ?? '').toLowerCase().includes(input.toLowerCase())
                            }
                        />
                    </Form.Item>
                    <Form.Item name="gm_customer_name" label="默认客户名称（显示用）">
                        <Input placeholder="可选，用于界面显示" />
                    </Form.Item>

                    <Divider plain>报价单</Divider>

                    <Form.Item name="salemenu_ids" label="绑定报价单">
                        <Select
                            mode="multiple"
                            showSearch
                            allowClear
                            placeholder="选择报价单（可多选）"
                            loading={optionsLoading}
                            options={salemenuOptions}
                            filterOption={(input, option) =>
                                (option?.label ?? '').toLowerCase().includes(input.toLowerCase())
                            }
                        />
                    </Form.Item>

                    <Divider plain>审核员分配</Divider>

                    <Form.Item name="reviewer_user_ids" label="指定审核员"
                        extra="留空则所有操作员均可看到该群的订单"
                    >
                        <Select
                            mode="multiple"
                            showSearch
                            allowClear
                            placeholder="选择审核员（可多选，留空=所有人可见）"
                            options={operators.filter(o => o.role !== 'admin').map(o => ({
                                label: `${o.display_name} (${o.username})`,
                                value: o.id,
                            }))}
                            filterOption={(input, option) =>
                                (option?.label ?? '').toLowerCase().includes(input.toLowerCase())
                            }
                        />
                    </Form.Item>

                    <Divider plain>门店映射（多门店/矩阵拆单）</Divider>

                    <Form.List name="store_rows">
                        {(fields, { add, remove }) => (
                            <>
                                {fields.map(({ key, name, ...restField }) => (
                                    <Space key={key} style={{ display: 'flex', marginBottom: 8 }} align="baseline">
                                        <Form.Item
                                            {...restField}
                                            name={[name, 'alias']}
                                            rules={[{ required: true, message: '输入门店别名' }]}
                                            style={{ width: 200 }}
                                        >
                                            <Input placeholder="门店别名 (如：柠檬)" />
                                        </Form.Item>
                                        <Text style={{ margin: '0 4px' }}>→</Text>
                                        <Form.Item
                                            {...restField}
                                            name={[name, 'customer_id']}
                                            rules={[{ required: true, message: '选择客户' }]}
                                            style={{ width: 300 }}
                                        >
                                            <Select
                                                showSearch
                                                placeholder="选择观麦客户"
                                                options={customerOptions}
                                                filterOption={(input, option) =>
                                                    (option?.label ?? '').toLowerCase().includes(input.toLowerCase())
                                                }
                                            />
                                        </Form.Item>
                                        <MinusCircleOutlined onClick={() => remove(name)} style={{ color: '#ff4d4f' }} />
                                    </Space>
                                ))}
                                <Form.Item>
                                    <Button type="dashed" onClick={() => add()} block icon={<PlusOutlined />}>
                                        添加门店映射
                                    </Button>
                                </Form.Item>
                            </>
                        )}
                    </Form.List>
                </Form>
            </Modal>
        </div>
    );
}
