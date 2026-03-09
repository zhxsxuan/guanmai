'use client';

import React from 'react';
import { ConfigProvider, App as AntdApp, Layout, Menu, theme, Button, Typography, Space } from 'antd';
import {
  FileSearchOutlined,
  DashboardOutlined,
  SettingOutlined,
  LogoutOutlined,
  ShoppingOutlined,
  TeamOutlined,
  MessageOutlined,
  CodeOutlined,
} from '@ant-design/icons';
import { useRouter, usePathname } from 'next/navigation';
import zhCN from 'antd/locale/zh_CN';

import { AuthProvider, useAuth } from '@/contexts/AuthContext';

const { Header, Sider, Content } = Layout;
const { Text } = Typography;

const PUBLIC_PATHS = ['/login'];

function AppShell({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const { user, logout } = useAuth();

  // Public pages — render without layout
  if (PUBLIC_PATHS.includes(pathname) || !user) {
    return <>{children}</>;
  }

  const menuItems = [
    {
      key: '/',
      icon: <DashboardOutlined />,
      label: '仪表盘',
    },
    {
      key: '/tasks',
      icon: <FileSearchOutlined />,
      label: '审核任务',
    },
    ...(user.role !== 'super_admin'
      ? [
        {
          key: '/test-agent',
          icon: <MessageOutlined />,
          label: '手动录单',
        },
      ]
      : []),
    {
      key: '/customers',
      icon: <TeamOutlined />,
      label: '客户管理',
    },
    {
      key: '/sku',
      icon: <ShoppingOutlined />,
      label: '报价单明细',
    },
    {
      key: '/prompts',
      icon: <CodeOutlined />,
      label: 'Prompt 管理',
    },
    ...(user.role === 'admin'
      ? [
        {
          key: '/settings',
          icon: <SettingOutlined />,
          label: '商户设置',
        },
      ]
      : []),
    ...(user.role === 'super_admin'
      ? [
        {
          key: '/admin',
          icon: <SettingOutlined />,
          label: '超级管理',
        },
      ]
      : []),
  ];

  return (
    <Layout style={{ minHeight: '100vh' }}>
      <Sider
        breakpoint="lg"
        collapsedWidth="60"
        style={{ background: '#001529' }}
      >
        <div
          style={{
            height: 64,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            color: '#fff',
            fontWeight: 700,
            fontSize: 16,
          }}
        >
          观麦 AI
        </div>
        <Menu
          theme="dark"
          mode="inline"
          selectedKeys={[pathname]}
          items={menuItems}
          onClick={({ key }) => router.push(key)}
        />
      </Sider>
      <Layout>
        <Header
          style={{
            background: '#fff',
            padding: '0 24px',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            borderBottom: '1px solid #f0f0f0',
          }}
        >
          <Text strong style={{ fontSize: 16 }}>
            {user.merchant_name} — 审核后台
          </Text>
          <Space>
            <Text type="secondary">{user.display_name}</Text>
            <Button
              type="text"
              icon={<LogoutOutlined />}
              onClick={logout}
            >
              退出
            </Button>
          </Space>
        </Header>
        <Content
          style={{
            margin: 24,
            padding: 24,
            background: '#fff',
            borderRadius: 8,
            minHeight: 280,
          }}
        >
          {children}
        </Content>
      </Layout>
    </Layout>
  );
}

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="zh-CN" suppressHydrationWarning>
      <head>
        <title>观麦 AI 智能订单助手</title>
        <meta name="description" content="AI 订单结构化处理与人工审核系统" />
      </head>
      <body style={{ margin: 0 }} suppressHydrationWarning>
        <ConfigProvider
          locale={zhCN}
          theme={{
            algorithm: theme.defaultAlgorithm,
            token: {
              colorPrimary: '#1677ff',
              borderRadius: 8,
            },
          }}
        >
          <AntdApp>
            <AuthProvider>
              <AppShell>{children}</AppShell>
            </AuthProvider>
          </AntdApp>
        </ConfigProvider>
      </body>
    </html>
  );
}
