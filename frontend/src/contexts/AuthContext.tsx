'use client';

import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { useRouter, usePathname } from 'next/navigation';
import { Spin } from 'antd';

import type { UserInfo } from '@/types/auth';
import { fetchMe, getToken, clearToken } from '@/services/api';

interface AuthContextValue {
    user: UserInfo | null;
    loading: boolean;
    logout: () => void;
    refreshUser: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue>({
    user: null,
    loading: true,
    logout: () => { },
    refreshUser: async () => { },
});

export function useAuth(): AuthContextValue {
    return useContext(AuthContext);
}

const PUBLIC_PATHS = ['/login', '/register', '/sso'];

export function AuthProvider({ children }: { children: React.ReactNode }) {
    const router = useRouter();
    const pathname = usePathname();

    const [user, setUser] = useState<UserInfo | null>(null);
    const [loading, setLoading] = useState(true);

    const refreshUser = useCallback(async () => {
        const token = getToken();
        if (!token) {
            setUser(null);
            setLoading(false);
            return;
        }
        try {
            const info = await fetchMe();
            setUser(info);
        } catch {
            setUser(null);
            clearToken();
        } finally {
            setLoading(false);
        }
    }, []);

    useEffect(() => {
        void refreshUser();
    }, [refreshUser]);

    useEffect(() => {
        if (loading) return;
        const isPublic = PUBLIC_PATHS.includes(pathname);

        if (!user && !isPublic) {
            router.replace('/login');
        } else if (user && isPublic) {
            router.replace('/');
        }
    }, [user, loading, pathname, router]);

    const logout = useCallback(() => {
        clearToken();
        setUser(null);
        router.replace('/login');
    }, [router]);

    if (loading) {
        return (
            <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', height: '100vh' }}>
                <Spin size="large" />
            </div>
        );
    }

    return (
        <AuthContext.Provider value={{ user, loading, logout, refreshUser }}>
            {children}
        </AuthContext.Provider>
    );
}
