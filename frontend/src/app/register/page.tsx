'use client';

import React, { useState } from 'react';
import { Button, Card, Form, Input, Typography, Space, App } from 'antd';
import { UserOutlined, LockOutlined, ShopOutlined, IdcardOutlined } from '@ant-design/icons';
import Link from 'next/link';

import { register, setToken } from '@/services/api';
import { useAuth } from '@/contexts/AuthContext';

const { Title, Text } = Typography;

export default function RegisterPage() {
    const { refreshUser } = useAuth();
    const { message } = App.useApp();
    const [loading, setLoading] = useState(false);

    const onFinish = async (values: {
        merchant_name: string;
        username: string;
        password: string;
        display_name: string;
    }) => {
        setLoading(true);
        try {
            const res = await register(values);
            setToken(res.access_token);
            void message.success('注册成功！');
            await refreshUser();
        } catch (err) {
            const errorMsg = err instanceof Error ? err.message : '注册失败';
            void message.error(errorMsg);
        } finally {
            setLoading(false);
        }
    };

    return (
        <div
            style={{
                display: 'flex',
                justifyContent: 'center',
                alignItems: 'center',
                minHeight: '100vh',
                background: 'linear-gradient(135deg, #667eea 0%, #764ba2 100%)',
            }}
        >
            <Card
                style={{ width: 440, borderRadius: 12, boxShadow: '0 8px 32px rgba(0,0,0,0.1)' }}
            >
                <div style={{ textAlign: 'center', marginBottom: 32 }}>
                    <Title level={3} style={{ marginBottom: 4 }}>注册商户</Title>
                    <Text type="secondary">创建您的审核后台账号</Text>
                </div>

                <Form layout="vertical" onFinish={(values) => void onFinish(values)} autoComplete="off">
                    <Form.Item
                        name="merchant_name"
                        label="商户名称"
                        rules={[{ required: true, message: '请输入商户名称' }]}
                    >
                        <Input
                            prefix={<ShopOutlined />}
                            placeholder="如：张记蔬菜配送"
                            size="large"
                        />
                    </Form.Item>

                    <Form.Item
                        name="display_name"
                        label="您的姓名"
                        rules={[{ required: true, message: '请输入姓名' }]}
                    >
                        <Input
                            prefix={<IdcardOutlined />}
                            placeholder="显示名称"
                            size="large"
                        />
                    </Form.Item>

                    <Form.Item
                        name="username"
                        label="登录用户名"
                        rules={[{ required: true, message: '请输入用户名' }, { min: 2, message: '至少 2 个字符' }]}
                    >
                        <Input
                            prefix={<UserOutlined />}
                            placeholder="用户名"
                            size="large"
                        />
                    </Form.Item>

                    <Form.Item
                        name="password"
                        label="密码"
                        rules={[{ required: true, message: '请输入密码' }, { min: 6, message: '至少 6 个字符' }]}
                    >
                        <Input.Password
                            prefix={<LockOutlined />}
                            placeholder="密码"
                            size="large"
                        />
                    </Form.Item>

                    <Form.Item>
                        <Button type="primary" htmlType="submit" loading={loading} block size="large">
                            注册
                        </Button>
                    </Form.Item>
                </Form>

                <div style={{ textAlign: 'center' }}>
                    <Space>
                        <Text type="secondary">已有账号？</Text>
                        <Link href="/login">去登录</Link>
                    </Space>
                </div>
            </Card>
        </div>
    );
}
