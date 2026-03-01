'use client';

import React, { useEffect, useState } from 'react';
import { useSearchParams, useRouter } from 'next/navigation';
import { Card, Spin, Typography, Button, Space, Result } from 'antd';
import { LoadingOutlined, LoginOutlined } from '@ant-design/icons';

import { gmSsoLogin, setToken } from '@/services/api';
import { useAuth } from '@/contexts/AuthContext';

const { Title, Text, Paragraph } = Typography;

export default function SsoPage() {
    const searchParams = useSearchParams();
    const router = useRouter();
    const { refreshUser } = useAuth();

    const [status, setStatus] = useState<'loading' | 'error'>('loading');
    const [errorMsg, setErrorMsg] = useState('');

    useEffect(() => {
        const code = searchParams.get('code');
        if (!code) {
            setStatus('error');
            setErrorMsg('缺少认证码参数 (code)，请从观麦后台重新跳转。');
            return;
        }

        (async () => {
            try {
                const res = await gmSsoLogin(code);
                setToken(res.access_token);
                await refreshUser();
                // AuthContext will redirect to /tasks automatically
            } catch (err) {
                setStatus('error');
                setErrorMsg(err instanceof Error ? err.message : 'SSO 登录失败');
            }
        })();
    }, [searchParams, refreshUser, router]);

    if (status === 'error') {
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
                <Card style={{ width: 480, borderRadius: 12, boxShadow: '0 8px 32px rgba(0,0,0,0.1)' }}>
                    <Result
                        status="warning"
                        title="SSO 登录失败"
                        subTitle={errorMsg}
                        extra={
                            <Space direction="vertical" style={{ width: '100%' }}>
                                <Button
                                    type="primary"
                                    icon={<LoginOutlined />}
                                    onClick={() => router.push('/login')}
                                    block
                                >
                                    使用账号密码登录
                                </Button>
                                <Text type="secondary" style={{ textAlign: 'center', display: 'block' }}>
                                    如需开通 SSO 权限，请联系管理员
                                </Text>
                            </Space>
                        }
                    />
                </Card>
            </div>
        );
    }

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
            <Card style={{ width: 400, borderRadius: 12, textAlign: 'center', boxShadow: '0 8px 32px rgba(0,0,0,0.1)' }}>
                <Space direction="vertical" size="large" style={{ width: '100%' }}>
                    <Spin indicator={<LoadingOutlined style={{ fontSize: 48 }} spin />} />
                    <Title level={4} style={{ margin: 0 }}>正在验证身份…</Title>
                    <Text type="secondary">正在与观麦平台通信，请稍候</Text>
                </Space>
            </Card>
        </div>
    );
}
