'use client';

import React, { useEffect } from 'react';
import { Modal, Form, Input, InputNumber, Switch, message, Divider } from 'antd';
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
                form.setFieldsValue({ is_active: true });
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
                {!isEdit && (
                    <>
                        <Divider plain>初始管理员账号</Divider>
                        <Form.Item
                            name="admin_username"
                            label="管理员账号"
                            rules={[{ required: true, message: '请输入初始管理员登录账号' }]}
                        >
                            <Input placeholder="例如：admin" />
                        </Form.Item>
                        <Form.Item
                            name="admin_password"
                            label="登录密码"
                            rules={[{ required: true, message: '请输入初始管理员密码', min: 6 }]}
                        >
                            <Input.Password placeholder="最少6位密码" />
                        </Form.Item>
                        <Form.Item
                            name="admin_display_name"
                            label="管理员姓名"
                            rules={[{ required: true, message: '请输入管理员姓名' }]}
                        >
                            <Input placeholder="例如：系统管理员" />
                        </Form.Item>
                        <Divider plain>高级配置</Divider>
                    </>
                )}
                <Form.Item name="gm_station_id" label="观麦 Station ID">
                    <Input placeholder="可选" />
                </Form.Item>
                <Form.Item name="gm_group_id" label="观麦 Group ID (Partner ID)">
                    <Input placeholder="SSO 关联键，可选" />
                </Form.Item>
                <Form.Item name="gm_appid" label="观麦 OpenAPI AppID">
                    <Input placeholder="商户的 AppID" />
                </Form.Item>
                <Form.Item name="gm_secret" label="观麦 OpenAPI Secret">
                    <Input.Password placeholder="商户的 Secret" />
                </Form.Item>
                <Form.Item name="yjy_access_key" label="有机云账号 (accessKey)">
                    <Input placeholder="有机云后台的登录账号" />
                </Form.Item>
                <Form.Item name="yjy_access_secret" label="有机云密码 (accessSecret)">
                    <Input.Password placeholder="有机云后台的登录密码" />
                </Form.Item>
                <Form.Item name="yjy_robot_key" label="有机云机器人 Key (robotKey)">
                    <Input placeholder="要使用的机器人的 robotKey" />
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
