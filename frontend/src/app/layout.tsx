'use client';

import React from 'react';
import { ConfigProvider, App as AntdApp, Layout, Menu, theme } from 'antd';
import {
  FileSearchOutlined,
  DashboardOutlined,
} from '@ant-design/icons';
import { useRouter, usePathname } from 'next/navigation';
import zhCN from 'antd/locale/zh_CN';

const { Header, Sider, Content } = Layout;

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const router = useRouter();
  const pathname = usePathname();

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
  ];

  return (
    <html lang="zh-CN">
      <head>
        <title>观麦 AI 智能订单助手</title>
        <meta name="description" content="AI 订单结构化处理与人工审核系统" />
      </head>
      <body style={{ margin: 0 }}>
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
            <Layout style={{ minHeight: '100vh' }}>
              <Sider
                breakpoint="lg"
                collapsedWidth="60"
                style={{
                  background: '#001529',
                }}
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
                    fontWeight: 600,
                    fontSize: 18,
                    borderBottom: '1px solid #f0f0f0',
                  }}
                >
                  AI 智能订单助手 — 审核后台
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
          </AntdApp>
        </ConfigProvider>
      </body>
    </html>
  );
}
