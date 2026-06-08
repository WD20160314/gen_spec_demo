import sys, io, os
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
from playwright.sync_api import sync_playwright

pdf_path = os.path.abspath('data/NCB-PCI_Express_Base_7.0-2025-06-05.pdf')
size_mb = os.path.getsize(pdf_path) / (1024*1024)

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page()
    page.on('pageerror', lambda err: print(f'PAGE ERROR: {err}'))
    page.goto('http://localhost:8080', timeout=60000)
    page.wait_for_load_state('networkidle')
    page.wait_for_timeout(3000)

    # === STEP 1: Upload & Extract ===
    print(f'=== STEP 1: Upload PCIe PDF ({size_mb:.0f} MB) ===')
    page.locator('input[type="file"]').first.set_input_files(pdf_path)
    page.wait_for_timeout(8000)
    page.locator('button:has-text("开始提取")').first.click()
    print('Extraction started...')

    for i in range(120):
        page.wait_for_timeout(5000)
        body = page.inner_text('body')
        if '提取完成' in body:
            for line in body.split('\n'):
                l = line.strip()
                if any(w in l for w in ['耗时', '页', '字符']):
                    print(f'  {l[:130]}')
            break
        for line in body.split('\n'):
            l = line.strip()
            if '正在提取第' in l:
                print(f'  [{(i+1)*5}s] {l[:100]}')
                break
    else:
        print('  Timed out')

    # === STEP 2: Parse TOC ===
    print('\n=== STEP 2: Parse TOC ===')
    tabs = page.locator('button[role="tab"]').all()
    tabs[1].click()
    page.wait_for_timeout(2000)
    page.locator('button:has-text("解析章节目录")').first.click()
    for i in range(15):
        page.wait_for_timeout(2000)
        body = page.inner_text('body')
        if '已完成' in body:
            for line in body.split('\n'):
                l = line.strip()
                if '章节' in l and any(c.isdigit() for c in l):
                    print(f'  {l[:120]}')
            break
    for line in body.split('\n'):
        l = line.strip()
        if l.startswith('#') and any(c.isdigit() for c in l[1:3]):
            print(f'  {l[:100]}')

    # === STEP 3: Generate ===
    print('\n=== STEP 3: Parallel Generation ===')
    tabs = page.locator('button[role="tab"]').all()
    tabs[2].click()
    page.wait_for_timeout(2000)
    gen_btn = page.locator('button:has-text("生成全部章节")')
    if gen_btn.count() > 0 and not gen_btn.first.is_disabled():
        gen_btn.first.click()
        for i in range(60):
            page.wait_for_timeout(5000)
            body = page.inner_text('body')
            if '全部章节生成完成' in body:
                print(f'  DONE @ {(i+1)*5}s!')
                for line in body.split('\n'):
                    l = line.strip()
                    if any(w in l for w in ['成功生成', '生成完成', '文件', 'KB', '耗时']):
                        print(f'  {l[:130]}')
                break
            for line in body.split('\n'):
                l = line.strip()
                if '总进度' in l or '并行' in l:
                    print(f'  [{(i+1)*5}s] {l[:100]}')
                    break
        else:
            print('  Timed out')
    else:
        print('  Button unavailable')

    browser.close()
    print('\n=== DONE ===')
