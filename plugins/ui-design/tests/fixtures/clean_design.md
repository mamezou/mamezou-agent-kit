---
name: Order Console
description: 部品受発注・在庫確認のための業務Webアプリケーション
colors:
  primary: "#18181B"
  primary-hover: "#27272A"
  on-primary: "#FFFFFF"
  background: "#FFFFFF"
  surface-subtle: "#F8FAFC"
  foreground: "#0F172A"
  foreground-muted: "#475569"
  border: "#CBD5E1"
  border-input: "#64748B"
  danger: "#B91C1C"
  on-danger: "#FFFFFF"
  warning-bg: "#FEF3C7"
  warning-text: "#92400E"
typography:
  page-title:
    fontFamily: "system-ui, -apple-system, 'Segoe UI', sans-serif"
    fontSize: "20px"
    fontWeight: 600
    lineHeight: 1.4
  section-title:
    fontFamily: "system-ui, -apple-system, 'Segoe UI', sans-serif"
    fontSize: "16px"
    fontWeight: 600
    lineHeight: 1.5
  body:
    fontFamily: "system-ui, -apple-system, 'Segoe UI', sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.6
  caption:
    fontFamily: "system-ui, -apple-system, 'Segoe UI', sans-serif"
    fontSize: "12px"
    fontWeight: 500
    lineHeight: 1.5
spacing:
  xs: "4px"
  sm: "8px"
  md: "16px"
  lg: "24px"
  xl: "32px"
  2xl: "48px"
rounded:
  sm: "6px"
  md: "8px"
components:
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.on-primary}"
    typography: "{typography.body}"
    rounded: "{rounded.sm}"
    padding: "8px 16px"
    height: "36px"
  button-danger:
    backgroundColor: "{colors.danger}"
    textColor: "{colors.on-danger}"
    typography: "{typography.body}"
    rounded: "{rounded.sm}"
    padding: "8px 16px"
    height: "36px"
  badge-warning:
    backgroundColor: "{colors.warning-bg}"
    textColor: "{colors.warning-text}"
    typography: "{typography.caption}"
    rounded: "{rounded.sm}"
    padding: "2px 8px"
---

## Overview

受発注担当者が日次で操作する業務画面（Surface Mode: `Operate`、骨格: 系統2 標準 SaaS）。

## Colors

背景は白と極薄グレーの2層に抑え、例外状態のみ有彩色を用いる。

## Typography

4段階の文字サイズで階層を示し、数値列には `tabular-nums` を適用する。

## Layout

12カラム（`max-width: 1280px`）、`8px` リズムの間隔スケールに統一する。
