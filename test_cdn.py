import sys, io, os, time
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
from playwright.sync_api import sync_playwright

pdf_path = os.path.abspath('data/cdn_ddr_ctrl_ug_v1.10.pdf')
size_mb = os.path.getsize(pdf_path) / (1024*1024)

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page()
    page.set_default_timeout(120000)
    page.goto('http://localhost:8080')
    page.wait_for_load_state('networkidle')
    page.wait_for_timeout(3000)

    # Reset state
    try:
        btn = page.locator('button:has-text("重置全部状态")')
        if btn.count() > 0:
            btn.first.click()
            page.wait_for_timeout(2000)
    except: pass

    # === STEP 1: Upload & Extract ===
    print(f'=== STEP 1: Upload CDN DDR PDF ({size_mb:.1f} MB) ===')
    page.locator('input[type="file"]').first.set_input_files(pdf_path)
    page.wait_for_timeout(5000)
    page.locator('button:has-text("开始提取")').first.click()
    print('Extraction started...')

    t0 = time.time()
    for i in range(60):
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
                elapsed = time.time() - t0
                print(f'  [{elapsed:.0f}s] {l[:100]}')
                break
    else:
        print('  Timed out')

    # === STEP 2: TOC ===
    print('\n=== STEP 2: Parse TOC ===')
    tabs = page.locator('button[role="tab"]').all()
    tabs[1].click()
    page.wait_for_timeout(2000)
    page.locator('button:has-text("解析章节目录")').first.click()

    for i in range(10):
        page.wait_for_timeout(2000)
        body = page.inner_text('body')
        if '已完成' in body or '解析完成' in body:
            for line in body.split('\n'):
                l = line.strip()
                if '章节' in l:
                    print(f'  {l[:120]}')
            break

    for line in body.split('\n'):
        l = line.strip()
        if l.startswith('#') and any(c.isdigit() for c in l[1:4]):
            print(f'  {l[:100]}')

    # === STEP 3: Generate ===
    print('\n=== STEP 3: Parallel Generation ===')
    tabs = page.locator('button[role="tab"]').all()
    tabs[2].click()
    page.wait_for_timeout(2000)

    gen_btn = page.locator('button:has-text("生成全部章节")')
    if gen_btn.count() > 0 and not gen_btn.first.is_disabled():
        gen_btn.first.click()
        t0 = time.time()
        for i in range(80):
            page.wait_for_timeout(5000)
            body = page.inner_text('body')
            if '全部章节生成完成' in body:
                for line in body.split('\n'):
                    l = line.strip()
                    if any(w in l for w in ['成功生成', '生成完成', 'KB', '耗时']):
                        print(f'  {l[:130]}')
                break
            for line in body.split('\n'):
                l = line.strip()
                if '总进度' in l:
                    elapsed = time.time() - t0
                    print(f'  [{elapsed:.0f}s] {l[:100]}')
                    break
        else:
            # Check if done via sidebar
            body = page.inner_text('body')
            if '文档生成: ✅' in body:
                print('  Done (from sidebar)')

    browser.close()
    print('\n=== TEST COMPLETE ===')
