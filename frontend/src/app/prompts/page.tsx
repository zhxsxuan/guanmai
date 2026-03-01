'use client';

import React, { useCallback, useEffect, useState } from 'react';
import {
    App,
    Button,
    Card,
    Col,
    Divider,
    Empty,
    Form,
    Input,
    Modal,
    Popconfirm,
    Row,
    Select,
    Space,
    Spin,
    Switch,
    Table,
    Tag,
    Typography,
} from 'antd';
import {
    CodeOutlined,
    DeleteOutlined,
    EditOutlined,
    ExperimentOutlined,
    PlusOutlined,
    ThunderboltOutlined,
} from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import dayjs from 'dayjs';

import type { GroupBindingInfo } from '@/types/auth';
import {
    createPromptTemplate,
    deletePromptTemplate,
    fetchGroupBindings,
    fetchPromptTemplates,
    testPrompt,
    updatePromptTemplate,
} from '@/services/api';
import type { PromptTemplateInfo, PromptTestResult } from '@/services/api';

const { Title, Text, Paragraph } = Typography;
const { TextArea } = Input;

type FormValues = {
    name: string;
    prompt_type: string;
    group_binding_id?: string;
    content: string;
    is_active: boolean;
};

const PROMPT_TYPE_OPTIONS = [
    { value: 'parsing', label: '订单解析（文本/图片识别）' },
    { value: 'agent', label: '聊天代理（微信互动）' },
];

const PROMPT_TYPE_CONFIG: Record<string, { color: string; label: string }> = {
    parsing: { color: 'blue', label: '订单解析' },
    agent: { color: 'green', label: '聊天代理' },
};

export default function PromptsPage() {
    const { message } = App.useApp();

    const [templates, setTemplates] = useState<PromptTemplateInfo[]>([]);
    const [groups, setGroups] = useState<GroupBindingInfo[]>([]);
    const [loading, setLoading] = useState(false);

    // Modal state
    const [modalOpen, setModalOpen] = useState(false);
    const [editingId, setEditingId] = useState<string | null>(null);
    const [form] = Form.useForm<FormValues>();

    // Test panel state
    const [testPanelOpen, setTestPanelOpen] = useState(false);
    const [testContent, setTestContent] = useState('');
    const [testText, setTestText] = useState('');
    const [testResult, setTestResult] = useState<PromptTestResult | null>(null);
    const [testing, setTesting] = useState(false);

    const loadTemplates = useCallback(async () => {
        setLoading(true);
        try {
            const [tpls, grps] = await Promise.all([
                fetchPromptTemplates(),
                fetchGroupBindings(),
            ]);
            setTemplates(tpls);
            setGroups(grps);
        } catch (err) {
            void message.error(err instanceof Error ? err.message : '加载模板失败');
        } finally {
            setLoading(false);
        }
    }, [message]);

    useEffect(() => {
        void loadTemplates();
    }, [loadTemplates]);

    const handleOpenCreate = () => {
        setEditingId(null);
        form.resetFields();
        form.setFieldsValue({ prompt_type: 'parsing', is_active: true, content: '' });
        setModalOpen(true);
    };

    const handleOpenEdit = (record: PromptTemplateInfo) => {
        setEditingId(record.id);
        form.setFieldsValue({
            name: record.name,
            prompt_type: record.prompt_type,
            group_binding_id: record.group_binding_id ?? undefined,
            content: record.content,
            is_active: record.is_active,
        });
        setModalOpen(true);
    };

    const handleOpenTest = (record?: PromptTemplateInfo) => {
        setTestContent(record?.content ?? '');
        setTestResult(null);
        setTestText('');
        setTestPanelOpen(true);
    };

    const handleSave = async () => {
        try {
            const values = await form.validateFields();
            if (editingId) {
                await updatePromptTemplate(editingId, {
                    name: values.name,
                    content: values.content,
                    group_binding_id: values.group_binding_id || null,
                    is_active: values.is_active,
                });
                void message.success('模板已更新');
            } else {
                await createPromptTemplate({
                    name: values.name,
                    prompt_type: values.prompt_type,
                    group_binding_id: values.group_binding_id || null,
                    content: values.content,
                    is_active: values.is_active,
                });
                void message.success('模板已创建');
            }
            setModalOpen(false);
            form.resetFields();
            void loadTemplates();
        } catch (err) {
            if (err instanceof Error) void message.error(err.message);
        }
    };

    const handleTest = async () => {
        if (!testText.trim()) {
            void message.warning('请输入测试文本');
            return;
        }
        setTesting(true);
        setTestResult(null);
        try {
            const result = await testPrompt({
                prompt_content: testContent,
                test_text: testText,
            });
            setTestResult(result);
        } catch (err) {
            void message.error(err instanceof Error ? err.message : '测试失败');
        } finally {
            setTesting(false);
        }
    };

    const handleToggleActive = async (record: PromptTemplateInfo) => {
        try {
            await updatePromptTemplate(record.id, { is_active: !record.is_active });
            void message.success(record.is_active ? '已禁用' : '已启用');
            void loadTemplates();
        } catch (err) {
            void message.error(err instanceof Error ? err.message : '操作失败');
        }
    };

    const columns: ColumnsType<PromptTemplateInfo> = [
        {
            title: '模板名称',
            dataIndex: 'name',
            key: 'name',
            width: 200,
            render: (name: string) => <Text strong>{name}</Text>,
        },
        {
            title: '类型',
            dataIndex: 'prompt_type',
            key: 'prompt_type',
            width: 130,
            render: (type: string) => {
                const config = PROMPT_TYPE_CONFIG[type];
                return config ? <Tag color={config.color}>{config.label}</Tag> : <Tag>{type}</Tag>;
            },
        },
        {
            title: '绑定群组',
            key: 'group_name',
            width: 180,
            render: (_: unknown, record: PromptTemplateInfo) =>
                record.group_name ? (
                    <Tag color="purple">{record.group_name}</Tag>
                ) : (
                    <Text type="secondary">商户默认</Text>
                ),
        },
        {
            title: '状态',
            dataIndex: 'is_active',
            key: 'is_active',
            width: 100,
            render: (active: boolean, record: PromptTemplateInfo) => (
                <Switch
                    checked={active}
                    size="small"
                    onChange={() => void handleToggleActive(record)}
                    checkedChildren="启用"
                    unCheckedChildren="禁用"
                />
            ),
        },
        {
            title: 'Prompt 预览',
            dataIndex: 'content',
            key: 'content',
            ellipsis: true,
            render: (content: string) => (
                <Text type="secondary" style={{ fontFamily: 'monospace', fontSize: 12 }}>
                    {content.slice(0, 80)}{content.length > 80 ? '...' : ''}
                </Text>
            ),
        },
        {
            title: '更新时间',
            dataIndex: 'updated_at',
            key: 'updated_at',
            width: 170,
            render: (v: string) => dayjs(v).format('YYYY-MM-DD HH:mm'),
        },
        {
            title: '操作',
            key: 'action',
            width: 200,
            fixed: 'right',
            render: (_: unknown, record: PromptTemplateInfo) => (
                <Space size="small">
                    <Button type="link" size="small" icon={<EditOutlined />} onClick={() => handleOpenEdit(record)}>
                        编辑
                    </Button>
                    <Button type="link" size="small" icon={<ExperimentOutlined />} onClick={() => handleOpenTest(record)}>
                        测试
                    </Button>
                    <Popconfirm
                        title="确认删除该模板？"
                        onConfirm={() => void deletePromptTemplate(record.id).then(loadTemplates)}
                    >
                        <Button type="link" size="small" danger icon={<DeleteOutlined />}>
                            删除
                        </Button>
                    </Popconfirm>
                </Space>
            ),
        },
    ];

    return (
        <div>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
                <Space>
                    <CodeOutlined style={{ fontSize: 24, color: '#1677ff' }} />
                    <Title level={3} style={{ margin: 0 }}>Prompt 管理</Title>
                </Space>
                <Space>
                    <Button icon={<ExperimentOutlined />} onClick={() => handleOpenTest()}>
                        快速测试
                    </Button>
                    <Button type="primary" icon={<PlusOutlined />} onClick={handleOpenCreate}>
                        新建模板
                    </Button>
                </Space>
            </div>

            <Paragraph type="secondary" style={{ marginBottom: 16 }}>
                为不同类型的客户群组设置自定义 Prompt 追加内容，提升 AI 对不同订单格式的识别准确率。
                自定义内容将以补丁形式拼接到系统基础 Prompt 之后。
            </Paragraph>

            {templates.length === 0 && !loading ? (
                <Card>
                    <Empty
                        image={Empty.PRESENTED_IMAGE_SIMPLE}
                        description="暂无 Prompt 模板"
                    >
                        <Button type="primary" icon={<PlusOutlined />} onClick={handleOpenCreate}>
                            创建第一个模板
                        </Button>
                    </Empty>
                </Card>
            ) : (
                <Table<PromptTemplateInfo>
                    columns={columns}
                    dataSource={templates}
                    rowKey="id"
                    loading={loading}
                    scroll={{ x: 1100 }}
                    pagination={false}
                />
            )}

            {/* ── Create/Edit Modal ── */}
            <Modal
                title={editingId ? '编辑 Prompt 模板' : '新建 Prompt 模板'}
                open={modalOpen}
                onOk={() => void handleSave()}
                onCancel={() => {
                    setModalOpen(false);
                    form.resetFields();
                }}
                width={800}
                okText="保存"
            >
                <Form form={form} layout="vertical">
                    <Row gutter={16}>
                        <Col span={12}>
                            <Form.Item name="name" label="模板名称" rules={[{ required: true, message: '请输入模板名称' }]}>
                                <Input placeholder="例如：李总-生鲜订单格式" />
                            </Form.Item>
                        </Col>
                        <Col span={12}>
                            <Form.Item name="prompt_type" label="模板类型" rules={[{ required: true }]}>
                                <Select options={PROMPT_TYPE_OPTIONS} disabled={!!editingId} />
                            </Form.Item>
                        </Col>
                    </Row>
                    <Row gutter={16}>
                        <Col span={12}>
                            <Form.Item
                                name="group_binding_id"
                                label="绑定微信群"
                                extra="留空则作为商户级默认模板"
                            >
                                <Select
                                    allowClear
                                    placeholder="选择要绑定的群"
                                    options={groups.map((g) => ({
                                        value: g.id,
                                        label: `${g.wx_group_name || g.wx_group_id}`,
                                    }))}
                                />
                            </Form.Item>
                        </Col>
                        <Col span={12}>
                            <Form.Item name="is_active" label="启用状态" valuePropName="checked">
                                <Switch checkedChildren="启用" unCheckedChildren="禁用" />
                            </Form.Item>
                        </Col>
                    </Row>
                    <Form.Item
                        name="content"
                        label="自定义追加 Prompt"
                        rules={[{ required: true, message: '请输入 Prompt 内容' }]}
                        extra="此内容将追加到系统基础 Prompt 之后，不会覆盖核心解析逻辑"
                    >
                        <TextArea
                            rows={12}
                            placeholder={`例如：\n# 该客户特殊规则\n1. "大白" 指 "大白菜"，不是 "大白兔"\n2. 数量单位默认为"斤"\n3. 该客户习惯用 "×" 表示数量`}
                            style={{
                                fontFamily: "'SFMono-Regular', Consolas, 'Liberation Mono', Menlo, monospace",
                                fontSize: 13,
                                lineHeight: 1.6,
                            }}
                        />
                    </Form.Item>
                </Form>
            </Modal>

            {/* ── Test Panel Modal ── */}
            <Modal
                title={
                    <Space>
                        <ThunderboltOutlined style={{ color: '#faad14' }} />
                        <span>Prompt 实时测试</span>
                    </Space>
                }
                open={testPanelOpen}
                onCancel={() => setTestPanelOpen(false)}
                footer={null}
                width={960}
            >
                <Row gutter={16}>
                    <Col span={12}>
                        <div style={{ marginBottom: 12 }}>
                            <Text strong>自定义追加 Prompt：</Text>
                        </div>
                        <TextArea
                            rows={8}
                            value={testContent}
                            onChange={(e) => setTestContent(e.target.value)}
                            placeholder="输入要追加的自定义 Prompt 内容..."
                            style={{
                                fontFamily: "'SFMono-Regular', Consolas, monospace",
                                fontSize: 13,
                            }}
                        />
                        <Divider style={{ margin: '12px 0' }} />
                        <div style={{ marginBottom: 8 }}>
                            <Text strong>测试输入（模拟订单消息）：</Text>
                        </div>
                        <TextArea
                            rows={4}
                            value={testText}
                            onChange={(e) => setTestText(e.target.value)}
                            placeholder="例如：大白3颗 土豆5斤 明天送"
                        />
                        <Button
                            type="primary"
                            icon={<ExperimentOutlined />}
                            style={{ marginTop: 12, width: '100%' }}
                            loading={testing}
                            onClick={() => void handleTest()}
                        >
                            运行测试
                        </Button>
                    </Col>
                    <Col span={12}>
                        <div style={{ marginBottom: 12 }}>
                            <Text strong>解析结果：</Text>
                        </div>
                        {testing ? (
                            <div style={{ textAlign: 'center', padding: 40 }}>
                                <Spin size="large" />
                                <div style={{ marginTop: 12 }}>
                                    <Text type="secondary">正在调用 LLM 解析...</Text>
                                </div>
                            </div>
                        ) : testResult ? (
                            <div>
                                <div
                                    style={{
                                        background: '#f6f8fa',
                                        borderRadius: 8,
                                        padding: 16,
                                        maxHeight: 320,
                                        overflow: 'auto',
                                        fontFamily: "'SFMono-Regular', Consolas, monospace",
                                        fontSize: 12,
                                        lineHeight: 1.6,
                                        whiteSpace: 'pre-wrap',
                                        wordBreak: 'break-all',
                                    }}
                                >
                                    {JSON.stringify(testResult.result, null, 2)}
                                </div>
                            </div>
                        ) : (
                            <div
                                style={{
                                    background: '#f6f8fa',
                                    borderRadius: 8,
                                    padding: 40,
                                    textAlign: 'center',
                                }}
                            >
                                <ExperimentOutlined style={{ fontSize: 32, color: '#bbb' }} />
                                <div style={{ marginTop: 8 }}>
                                    <Text type="secondary">输入测试文本后点击"运行测试"</Text>
                                </div>
                            </div>
                        )}
                    </Col>
                </Row>
            </Modal>
        </div>
    );
}
