#!/usr/bin/env python3
"""完全なスタンドアロン HTML5 を A4 の PDF に書き出す。

使い方:
  python3 export_pdf.py <入力.html> <出力.pdf> [--browser auto|chromium|chrome] [--scale 1.0]

前提:
  Python の playwright と、Playwright の Chromium または Google Chrome が入っていること。
  余白は HTML 内の @page(reference/print.css) をそのまま使う。
"""
import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright


def launch_browser(p, browser_mode: str):
    if browser_mode == "chromium":
        return p.chromium.launch()
    if browser_mode == "chrome":
        return p.chromium.launch(channel="chrome")
    # auto: Playwright 同梱 Chromium を優先し、無ければシステム Chrome を使う
    try:
        return p.chromium.launch()
    except Exception:
        return p.chromium.launch(channel="chrome")


def main() -> None:
    parser = argparse.ArgumentParser(description="スタンドアロン HTML を A4 PDF に書き出す")
    parser.add_argument("src", help="入力 HTML ファイルのパス")
    parser.add_argument("out", help="出力 PDF ファイルのパス")
    parser.add_argument(
        "--browser",
        choices=("auto", "chromium", "chrome"),
        default="auto",
        help="使うブラウザ (既定: auto)",
    )
    parser.add_argument(
        "--scale",
        type=float,
        default=1.0,
        help="印刷倍率 0.1〜2.0 (既定: 1.0)",
    )
    args = parser.parse_args()

    src_path = Path(args.src).resolve()
    out_path = Path(args.out).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = launch_browser(p, args.browser)
        try:
            pg = browser.new_page()
            pg.emulate_media(media="print", color_scheme="light")
            pg.goto(src_path.as_uri(), wait_until="load")
            pg.evaluate("document.fonts ? document.fonts.ready : Promise.resolve()")
            pg.pdf(
                path=str(out_path),
                format="A4",
                print_background=True,
                prefer_css_page_size=True,
                scale=args.scale,
            )
        finally:
            browser.close()


if __name__ == "__main__":
    main()
