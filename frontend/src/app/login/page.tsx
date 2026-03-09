'use client';

import React, { useState } from 'react';
import { Button, Card, Form, Input, Typography, App } from 'antd';
import { UserOutlined, LockOutlined, ShopOutlined } from '@ant-design/icons';


import { login, setToken } from '@/services/api';
import { useAuth } from '@/contexts/AuthContext';

const { Title, Text } = Typography;

export default function LoginPage() {
    const { refreshUser } = useAuth();
    const { message } = App.useApp();
    const [loading, setLoading] = useState(false);

    const onFinish = async (values: { merchant_name: string; username: string; password: string }) => {
        setLoading(true);
        try {
            const res = await login(values);
            setToken(res.access_token);
            await refreshUser();
        } catch (err) {
            const errorMsg = err instanceof Error ? err.message : '登录失败';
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
                style={{ width: 400, borderRadius: 12, boxShadow: '0 8px 32px rgba(0,0,0,0.1)' }}
            >
                <div style={{ textAlign: 'center', marginBottom: 32 }}>
                    <Title level={3} style={{ marginBottom: 4 }}>观麦 AI 智能订单助手</Title>
                    <Text type="secondary">登录审核后台</Text>
                </div>

                <Form layout="vertical" onFinish={(values) => void onFinish(values)} autoComplete="off">
                    <Form.Item
                        name="merchant_name"
                        rules={[{ required: true, message: '请输入商户名/代号' }]}
                    >
                        <Input
                            prefix={<ShopOutlined />}
                            placeholder="商户名/代号"
                            size="large"
                        />
                    </Form.Item>

                    <Form.Item
                        name="username"
                        rules={[{ required: true, message: '请输入用户名' }]}
                    >
                        <Input
                            prefix={<UserOutlined />}
                            placeholder="用户名"
                            size="large"
                        />
                    </Form.Item>

                    <Form.Item
                        name="password"
                        rules={[{ required: true, message: '请输入密码' }]}
                    >
                        <Input.Password
                            prefix={<LockOutlined />}
                            placeholder="密码"
                            size="large"
                        />
                    </Form.Item>

                    <Form.Item>
                        <Button type="primary" htmlType="submit" loading={loading} block size="large">
                            登录
                        </Button>
                    </Form.Item>
                </Form>


            </Card>
        </div>
    );
}
