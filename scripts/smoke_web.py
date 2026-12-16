"""Run with: python3 scripts/smoke_web.py (from repository root)."""
import threading
import time
from pathlib import Path

import uvicorn
from playwright.sync_api import sync_playwright

from claimguard.webapp import create_app

root = Path(__file__).resolve().parents[1]
app = create_app(root / "build" / "browser-smoke")
config = uvicorn.Config(app, host="127.0.0.1", port=8765, log_level="warning")
server = uvicorn.Server(config)
thread = threading.Thread(target=server.run, daemon=True)
thread.start()
while not server.started:
    time.sleep(0.05)
try:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1050}, device_scale_factor=1)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto("http://127.0.0.1:8765", wait_until="networkidle")
        page.screenshot(path=str(root / "build" / "browser-smoke" / "01-intake.png"), full_page=True)
        page.get_by_role("button", name="填入合成示例").click()
        page.get_by_label("我已核对以上核赔事实与材料").check()
        page.get_by_role("button", name="运行核验").click()
        page.get_by_text("核定赔付").wait_for()
        page.screenshot(path=str(root / "build" / "browser-smoke" / "02-result.png"), full_page=True)
        page.get_by_role("button", name="案件与结果").click()
        page.locator("#cases-table tbody tr").first.wait_for()
        assert page.locator("#cases-table tbody tr").count() == 1
        page.screenshot(path=str(root / "build" / "browser-smoke" / "03-cases.png"), full_page=True)
        page.get_by_role("link", name="底稿").click()
        page.get_by_role("dialog").wait_for()
        page.get_by_role("button", name="关闭").click()
        page.get_by_role("button", name="条款与规则").click()
        page.locator("#rules-table tbody tr").first.wait_for()
        assert page.locator("#rules-table tbody tr").count() == 14
        page.get_by_role("button", name="语义资产与血缘").click()
        page.locator("#artifact-list a").first.wait_for()
        assert page.locator("#artifact-list a").count() == 4
        page.screenshot(path=str(root / "build" / "browser-smoke" / "04-semantic.png"), full_page=True)
        page.get_by_role("button", name="运行与评测").click()
        page.locator(".metric").first.wait_for()
        assert page.locator(".metric").count() == 4
        mobile = browser.new_page(viewport={"width": 390, "height": 844})
        mobile.goto("http://127.0.0.1:8765", wait_until="networkidle")
        mobile.screenshot(path=str(root / "build" / "browser-smoke" / "05-mobile.png"), full_page=True)
        assert not errors, errors
        print("Browser smoke passed: intake -> adjudication -> case query -> dossier -> rules -> lineage -> metrics")
        browser.close()
finally:
    server.should_exit = True
    thread.join()
