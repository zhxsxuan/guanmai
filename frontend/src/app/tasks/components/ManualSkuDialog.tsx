import React, { useState, useEffect } from 'react';
import { Modal, Form, Input, InputNumber, Select, message, Spin, Row, Col } from 'antd';
import { fetchSalemenuList, createSpu, createSku, retryTask } from '@/services/api';

interface ManualSkuDialogProps {
    open: boolean;
    onClose: () => void;
    onSuccess: () => void;
    initialSkuName?: string;
    taskId?: string;
}

export const ManualSkuDialog: React.FC<ManualSkuDialogProps> = ({
    open,
    onClose,
    onSuccess,
    initialSkuName = '',
    taskId,
}) => {
    const [form] = Form.useForm();
    const [submitting, setSubmitting] = useState(false);
    const [menus, setMenus] = useState<{ id: string; name: string }[]>([]);
    const [loadingMenus, setLoadingMenus] = useState(false);

    useEffect(() => {
        if (open) {
            form.setFieldsValue({
                sku_name: initialSkuName,
                sale_unit_name: '斤',
                sale_price: 1.0,
                pinlei_id: 'C10001', // Example default generic category, real app might fetch this
            });
            void loadMenus();
        }
    }, [open, initialSkuName, form]);

    const loadMenus = async () => {
        setLoadingMenus(true);
        try {
            const list = await fetchSalemenuList();
            setMenus(list);
            if (list.length > 0) {
                form.setFieldsValue({ salemenu_id: list[0].id });
            }
        } catch (err) {
            void message.error('获取报价单失败');
        } finally {
            setLoadingMenus(false);
        }
    };

    const handleOk = async () => {
        try {
            const values = await form.validateFields();
            setSubmitting(true);

            // Step 1: Create SKU (will auto-create SPU if spu_id is null/omitted)
            await createSku({
                salemenu_id: values.salemenu_id,
                sku_name: values.sku_name,
                sale_price: values.sale_price,
                sale_unit_name: values.sale_unit_name,
                pinlei_id: values.pinlei_id,
            });

            void message.success('商品添加成功');

            // Step 2: If we have a taskId, trigger a retry parsing
            if (taskId) {
                await retryTask(taskId);
                void message.success('已通知后台重新解析订单');
            }

            onSuccess();
            onClose();
        } catch (err: unknown) {
            // Form validation error or API error
            if (err instanceof Error) {
                void message.error(err.message || '添加商品失败');
            } else if (typeof err === 'object' && err !== null && 'errorFields' in err) {
                // Form validation failed, simply stop
            } else {
                void message.error('添加商品失败');
            }
        } finally {
            setSubmitting(false);
        }
    };

    return (
        <Modal
            title="手动建品并加入报价单"
            open={open}
            onOk={handleOk}
            onCancel={onClose}
            confirmLoading={submitting}
            destroyOnClose
            width={600}
        >
            <Spin spinning={loadingMenus}>
                <Form layout="vertical" form={form}>
                    <Row gutter={16}>
                        <Col span={24}>
                            <Form.Item
                                name="salemenu_id"
                                label="目标报价单"
                                rules={[{ required: true, message: '请选择要加入的报价单' }]}
                            >
                                <Select
                                    placeholder="选择报价单"
                                    options={menus.map((m) => ({ label: m.name, value: m.id }))}
                                    showSearch
                                    optionFilterProp="label"
                                />
                            </Form.Item>
                        </Col>

                        <Col span={12}>
                            <Form.Item
                                name="sku_name"
                                label="商品销售名称"
                                rules={[{ required: true, message: '请输入商品名称' }]}
                            >
                                <Input placeholder="例：大白菜" />
                            </Form.Item>
                        </Col>
                        <Col span={12}>
                            <Form.Item
                                name="pinlei_id"
                                label="所属品类 ID"
                                rules={[{ required: true, message: '请输入对应的观麦品类 ID' }]}
                                tooltip="若没有绑定的 SPU 时会自动在观麦后台建 SPU，需要品类 ID (例如 C00101)。建议后续在观麦完善真实树状选择"
                            >
                                <Input placeholder="用于建 SPU" />
                            </Form.Item>
                        </Col>

                        <Col span={12}>
                            <Form.Item
                                name="sale_price"
                                label="销售单价"
                                rules={[{ required: true, message: '请输入商品单价' }]}
                            >
                                <InputNumber
                                    min={0.01}
                                    step={0.1}
                                    prefix="¥"
                                    style={{ width: '100%' }}
                                />
                            </Form.Item>
                        </Col>
                        <Col span={12}>
                            <Form.Item
                                name="sale_unit_name"
                                label="销售单位"
                                rules={[{ required: true, message: '请输入商品销售单位' }]}
                            >
                                <Input placeholder="例：斤" />
                            </Form.Item>
                        </Col>
                    </Row>
                </Form>
            </Spin>
        </Modal>
    );
};
