'use client';

import React, { useEffect } from 'react';
import { Modal, Form, Input, InputNumber, Switch, message } from 'antd';
import type { AdminMerchantInfo, AdminMerchantCreate, AdminMerchantUpdate } from '@/types/auth';
import { createAdminMerchant, updateAdminMerchant } from '@/services/api';

interface Props {
    open: boolean;
    merchant: AdminMerchantInfo | null;
    onClose: () => void;
    onSuccess: () => void;
}

export default function AdminMerchantModal({ open, merchant, onClose, onSuccess }: Props) {
    const [form] = Form.useForm();
    const isEdit = !!merchant;

    useEffect(() => {
        if (open) {
            if (merchant) {
                form.setFieldsValue(merchant);
            } else {
                form.resetFields();
                form.setFieldsValue({ total_quota: 1000, is_active: true });
            }
        }
    }, [open, merchant, form]);

    const handleOk = async () => {
        try {
            const values = await form.validateFields();
            if (isEdit && merchant) {
                await updateAdminMerchant(merchant.id, values as AdminMerchantUpdate);
                message.success('更新成功');
            } else {
                await createAdminMerchant(values as AdminMerchantCreate);
                message.success('创建成功');
            }
            onSuccess();
            onClose();
        } catch (error) {
            if (error instanceof Error) {
                message.error(error.message);
            }
        }
    };

    return (
        <Modal
            title={isEdit ? '编辑商户' : '新增商户'}
            open={open}
            onOk={handleOk}
            onCancel={onClose}
            destroyOnClose
        >
            <Form form={form} layout="vertical">
                <Form.Item
                    name="name"
                    label="商户名称"
                    rules={[{ required: true, message: '请输入商户名称' }]}
                >
                    <Input placeholder="例如：观麦互联" />
                </Form.Item>
                <Form.Item name="gm_station_id" label="观麦 Station ID">
                    <Input placeholder="可选" />
                </Form.Item>
                <Form.Item name="gm_group_id" label="观麦 Group ID (Partner ID)">
                    <Input placeholder="SSO 关联键，可选" />
                </Form.Item>
                <Form.Item
                    name="total_quota"
                    label="总额度 (AI 订单条目)"
                    rules={[{ required: true, message: '请输入总额度' }]}
                >
                    <InputNumber min={0} style={{ width: '100%' }} />
                </Form.Item>
                {isEdit && (
                    <Form.Item name="is_active" label="账号状态" valuePropName="checked">
                        <Switch checkedChildren="启用" unCheckedChildren="禁用" />
                    </Form.Item>
                )}
            </Form>
        </Modal>
    );
}
