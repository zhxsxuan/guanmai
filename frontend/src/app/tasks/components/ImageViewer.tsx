'use client';

import React, { useCallback, useRef, useState, useEffect } from 'react';
import { Button, Space, Tooltip } from 'antd';
import {
    ZoomInOutlined,
    ZoomOutOutlined,
    ExpandOutlined,
    DragOutlined,
} from '@ant-design/icons';

interface ImageViewerProps {
    src: string;
    alt?: string;
}

const MIN_SCALE = 0.5;
const MAX_SCALE = 8;
const ZOOM_STEP = 0.25;

/**
 * Interactive image viewer with in-place zoom (mouse wheel) and pan (click-drag).
 * Designed to replace Ant Design's <Image> for order review workflows where
 * users need to cross-reference the image with order items without opening a modal.
 */
export function ImageViewer({ src, alt = 'image' }: ImageViewerProps) {
    const containerRef = useRef<HTMLDivElement>(null);
    const [scale, setScale] = useState(1);
    const [position, setPosition] = useState({ x: 0, y: 0 });
    const [isDragging, setIsDragging] = useState(false);
    const [dragStart, setDragStart] = useState({ x: 0, y: 0 });
    const [posStart, setPosStart] = useState({ x: 0, y: 0 });
    const [imageLoaded, setImageLoaded] = useState(false);

    // ── Zoom via mouse wheel ────────────────────────────────
    const handleWheel = useCallback((e: React.WheelEvent) => {
        e.preventDefault();
        e.stopPropagation();
        setScale((prev) => {
            const delta = e.deltaY > 0 ? -ZOOM_STEP : ZOOM_STEP;
            return Math.min(MAX_SCALE, Math.max(MIN_SCALE, prev + delta));
        });
    }, []);

    // ── Drag to pan ─────────────────────────────────────────
    const handleMouseDown = useCallback((e: React.MouseEvent) => {
        if (e.button !== 0) return; // left button only
        e.preventDefault();
        setIsDragging(true);
        setDragStart({ x: e.clientX, y: e.clientY });
        setPosStart({ x: position.x, y: position.y });
    }, [position]);

    const handleMouseMove = useCallback((e: MouseEvent) => {
        if (!isDragging) return;
        const dx = e.clientX - dragStart.x;
        const dy = e.clientY - dragStart.y;
        setPosition({ x: posStart.x + dx, y: posStart.y + dy });
    }, [isDragging, dragStart, posStart]);

    const handleMouseUp = useCallback(() => {
        setIsDragging(false);
    }, []);

    useEffect(() => {
        if (isDragging) {
            window.addEventListener('mousemove', handleMouseMove);
            window.addEventListener('mouseup', handleMouseUp);
            return () => {
                window.removeEventListener('mousemove', handleMouseMove);
                window.removeEventListener('mouseup', handleMouseUp);
            };
        }
    }, [isDragging, handleMouseMove, handleMouseUp]);

    // ── Zoom controls ───────────────────────────────────────
    const zoomIn = () => setScale((s) => Math.min(MAX_SCALE, s + ZOOM_STEP));
    const zoomOut = () => setScale((s) => Math.max(MIN_SCALE, s - ZOOM_STEP));
    const resetView = () => {
        setScale(1);
        setPosition({ x: 0, y: 0 });
    };

    // ── Touch support (pinch zoom + drag) ───────────────────
    const [lastTouchDist, setLastTouchDist] = useState<number | null>(null);
    const [touchStart, setTouchStart] = useState<{ x: number; y: number } | null>(null);
    const [touchPosStart, setTouchPosStart] = useState<{ x: number; y: number } | null>(null);

    const getTouchDist = (touches: React.TouchList) => {
        if (touches.length < 2) return null;
        const dx = touches[0].clientX - touches[1].clientX;
        const dy = touches[0].clientY - touches[1].clientY;
        return Math.sqrt(dx * dx + dy * dy);
    };

    const handleTouchStart = useCallback((e: React.TouchEvent) => {
        if (e.touches.length === 2) {
            e.preventDefault();
            setLastTouchDist(getTouchDist(e.touches));
        } else if (e.touches.length === 1) {
            setTouchStart({ x: e.touches[0].clientX, y: e.touches[0].clientY });
            setTouchPosStart({ x: position.x, y: position.y });
        }
    }, [position]);

    const handleTouchMove = useCallback((e: React.TouchEvent) => {
        if (e.touches.length === 2 && lastTouchDist !== null) {
            e.preventDefault();
            const newDist = getTouchDist(e.touches);
            if (newDist !== null) {
                const ratio = newDist / lastTouchDist;
                setScale((s) => Math.min(MAX_SCALE, Math.max(MIN_SCALE, s * ratio)));
                setLastTouchDist(newDist);
            }
        } else if (e.touches.length === 1 && touchStart && touchPosStart) {
            const dx = e.touches[0].clientX - touchStart.x;
            const dy = e.touches[0].clientY - touchStart.y;
            setPosition({ x: touchPosStart.x + dx, y: touchPosStart.y + dy });
        }
    }, [lastTouchDist, touchStart, touchPosStart]);

    const handleTouchEnd = useCallback(() => {
        setLastTouchDist(null);
        setTouchStart(null);
        setTouchPosStart(null);
    }, []);

    return (
        <div style={{ position: 'relative' }}>
            {/* Viewport */}
            <div
                ref={containerRef}
                onWheel={handleWheel}
                onMouseDown={handleMouseDown}
                onTouchStart={handleTouchStart}
                onTouchMove={handleTouchMove}
                onTouchEnd={handleTouchEnd}
                style={{
                    width: '100%',
                    height: 420,
                    overflow: 'hidden',
                    borderRadius: 8,
                    border: '1px solid #e8e8e8',
                    background: '#f5f5f5',
                    cursor: isDragging ? 'grabbing' : 'grab',
                    position: 'relative',
                    userSelect: 'none',
                    touchAction: 'none',
                }}
            >
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                    src={src}
                    alt={alt}
                    draggable={false}
                    onLoad={() => setImageLoaded(true)}
                    style={{
                        position: 'absolute',
                        left: '50%',
                        top: '50%',
                        transform: `translate(calc(-50% + ${position.x}px), calc(-50% + ${position.y}px)) scale(${scale})`,
                        transformOrigin: 'center center',
                        maxWidth: 'none',
                        transition: isDragging ? 'none' : 'transform 0.15s ease-out',
                        display: imageLoaded ? 'block' : 'none',
                    }}
                />
                {!imageLoaded && (
                    <div style={{
                        position: 'absolute',
                        inset: 0,
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'center',
                        color: '#999',
                        fontSize: 14,
                    }}>
                        加载中...
                    </div>
                )}
            </div>

            {/* Controls bar */}
            <div style={{
                display: 'flex',
                justifyContent: 'center',
                alignItems: 'center',
                gap: 4,
                marginTop: 8,
            }}>
                <Space size={4}>
                    <Tooltip title="缩小">
                        <Button
                            size="small"
                            icon={<ZoomOutOutlined />}
                            onClick={zoomOut}
                            disabled={scale <= MIN_SCALE}
                        />
                    </Tooltip>
                    <span style={{
                        display: 'inline-block',
                        width: 48,
                        textAlign: 'center',
                        fontSize: 12,
                        color: '#666',
                        fontVariantNumeric: 'tabular-nums',
                    }}>
                        {Math.round(scale * 100)}%
                    </span>
                    <Tooltip title="放大">
                        <Button
                            size="small"
                            icon={<ZoomInOutlined />}
                            onClick={zoomIn}
                            disabled={scale >= MAX_SCALE}
                        />
                    </Tooltip>
                    <Tooltip title="重置">
                        <Button
                            size="small"
                            icon={<ExpandOutlined />}
                            onClick={resetView}
                        />
                    </Tooltip>
                </Space>
                <span style={{ fontSize: 11, color: '#aaa', marginLeft: 8 }}>
                    <DragOutlined /> 拖拽移动 · 滚轮缩放
                </span>
            </div>
        </div>
    );
}
