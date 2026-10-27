import streamlit as st
import pandas as pd
import json
import os
import asyncio
import sys
import subprocess
import requests
import re
from playwright.async_api import async_playwright
import html


# --- セキュリティについて ---
# Filmarksの取得に使うPlaywrightは、常に「シークレットモード」と同様の
# クリーンな状態で起動されます。お使いのブラウザのCookieやGoogleアカウント情報には
# 一切アクセスしません。
# U-NEXTのマイリスト追加だけは、このアプリ専用のプロファイル（unext_profile フォルダ）に
# U-NEXTのログイン状態を保存して使います。ログアウトしたいときはこのフォルダを削除してください。

# --- 実行ボタン（再生ボタン）対応 ---
if not st.runtime.exists():
    print("Dashboard is launching...")
    subprocess.Popen([sys.executable, "-m", "streamlit", "run", sys.argv[0]])
    sys.exit(0)

# --- 設定 ---
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(BASE_DIR, "movies_data.json")
IMG_DIR = os.path.join(BASE_DIR, "images")
UNEXT_PROFILE_DIR = os.path.join(BASE_DIR, "unext_profile")
UNEXT_MYLIST_BTN = '[data-testid="videoMainSection-stage-mylist"]'
UNEXT_ADD_LABEL = "マイリストに追加"

if not os.path.exists(IMG_DIR):
    os.makedirs(IMG_DIR)

# --- ページ設定 ---
st.set_page_config(
    page_title="映像作品管理ダッシュボード",
    page_icon="🎬",
    layout="wide",
    initial_sidebar_state="expanded"
)

# --- ウィンドウ最大化のJS (ブラウザの制限内で試行) ---
import streamlit.components.v1 as components
components.html(
    """
    <script>
    setTimeout(() => {
        window.parent.moveTo(0, 0);
        window.parent.resizeTo(screen.availWidth, screen.availHeight);
    }, 200);
    </script>
    """,
    height=0,
)

# --- カスタムCSS ---
st.markdown("""
<style>
    .main .block-container {
        padding-top: 0.5rem;
        padding-bottom: 0rem;
        max-width: 1100px; /* 全体をスリム化して画像の隙間を埋める */
        margin: 0 auto;
    }
    /* --- 隙間ゼロのプロフェッショナル・カードレイアウト --- */
    .anime-card-marker { display: none; }

    /* アニメカードのみ、外枠のパディングをゼロにして画像を左・上下に密着させる */
    [data-testid="stVerticalBlockBorderWrapper"]:has(.anime-card-marker) {
        padding: 0 !important;
        overflow: hidden !important;
    }

    /* 第一カラム（画像）の幅を明確に固定し、背景を暗くしてポスター感を出す */
    div[data-testid="stHorizontalBlock"]:has(.anime-card-marker) > div:nth-child(1) {
        min-width: 145px !important;
        max-width: 145px !important;
        width: 145px !important;
        flex: 0 0 145px !important;
        background-color: #111;
    }

    /* 情報カラムとボタンカラムに手動で余白を足してテキストの窮屈さを防ぐ */
    div[data-testid="stHorizontalBlock"]:has(.anime-card-marker) > div:nth-child(2) {
        padding-top: 1.2rem !important;
        padding-bottom: 1.2rem !important;
        padding-left: 0.8rem !important;
    }
    div[data-testid="stHorizontalBlock"]:has(.anime-card-marker) > div:nth-child(3) {
        padding: 1.2rem 1.2rem 1.2rem 0 !important;
    }

    /* --- スペースを有効活用する強弱の効いたタイポグラフィ --- */
    img.zoom-thumb {
        width: 100%;
        object-fit: cover; /* 枠にぴったり合わせる */
        display: block;
        cursor: zoom-in;
        transition: opacity 0.3s ease;
    }
    img.zoom-thumb:hover {
        opacity: 0.8;
    }
    .anime-title {
        font-size: 2.3rem !important; /* さらに大きくしてインパクトを最大化 */
        font-weight: 850;
        margin-top: 0;
        margin-bottom: 0.5rem !important;
        line-height: 1.2;
        color: #fff;
    }
    .anime-meta {
        font-size: 1.25rem; /* メタデータもさらに拡大 */
        color: #ccc;
        margin-bottom: 0.8rem;
    }
    .synopsis-text {
        font-size: 1.25rem !important; /* あらすじも読みやすく拡大 */
        line-height: 1.5 !important;
        color: #ddd;
        display: -webkit-box;
        -webkit-line-clamp: 4; /* 文字が大きくなった分、4行に調整して収まりを良くする */
        -webkit-box-orient: vertical;
        overflow: hidden;
    }
    .stMarkdown p {
        margin-bottom: 0.3rem !important;
    }
    .info-card {
        background-color: #f0f2f6;
        padding: 20px;
        border-radius: 10px;
        color: #333;
    }
    .rating-star {
        color: #ffc107;
        font-weight: bold;
    }
    /* 標準の画像拡大ボタンを非表示にする */
    button[title="Enlarge image"] {
        display: none !important;
    }
    /* 画像ボタン（カスタム）のスタイル */
    div[data-testid="stColumn"] button.img-btn {
        padding: 0 !important;
        border: none !important;
        background: none !important;
        width: 100% !important;
        transition: transform 0.2s ease-in-out;
    }
    div[data-testid="stColumn"] button.img-btn:hover {
        transform: scale(1.05); /* ほんの少し浮かび上がる演出 */
    }
    /* ダイアログ内の画像ボタン（全画面クリック用） */
    div[data-testid="stDialog"] button.zoom-close-btn {
        padding: 0 !important;
        border: none !important;
        background: none !important;
        width: 100% !important;
        display: flex;
        justify-content: center;
    }
</style>
""", unsafe_allow_html=True)



# --- データ保存・読み込み関数 ---
def load_data():
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except json.JSONDecodeError:
            return []
    return []

def save_data(new_data):
    # 取得ごとに既存データをクリアして新しいデータのみを保存
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(new_data, f, ensure_ascii=False, indent=2)
    return len(new_data), 0

def render_zoomable_image(img_url, height=210):
    """画像サムネイルを表示。クリックで拡大するのは親ページに注入したスクリプトが担当する。
    （作品ごとにiframeを作ると300件で画面が固まり、ボタンが反応しなくなるため<img>で直接表示する）"""
    if not img_url:
        st.write("📷 No Image")
        return
    st.markdown(f'<img class="zoom-thumb" src="{html.escape(img_url)}" loading="lazy" style="height:{height}px">', unsafe_allow_html=True)


# --- スクレイピング関数 (Playwright / asyncio) ---
async def scrape_page(context, url):
    """1ページ分のデータをスクレイピングする"""
    page = await context.new_page()
    page_results = []
    try:
        # 画像なしで高速化（必要なら）
        await page.goto(url, wait_until="domcontentloaded", timeout=60000)

        # 画面下部へ一気にスクロール
        await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        await page.wait_for_timeout(1000)

        cards = await page.query_selector_all('.p-content-cassette')

        # 1ページ内のカードを並列でメタデータ抽出・画像ダウンロード準備
        async def process_card(card):
            title_el = await card.query_selector('.p-content-cassette__title')
            if not title_el: return None
            title = (await title_el.inner_text()).strip()

            # 画像URL取得
            img_el = await card.query_selector('.p-content-cassette__jacket img')
            image_url = await img_el.get_attribute('src') if img_el else ""

            # メタデータ
            release_date = "不明"
            info_area = await card.query_selector('.p-content-cassette__other-info')
            if info_area:
                labels = await info_area.query_selector_all('.p-content-cassette__other-info-title')
                for label in labels:
                    label_text = await label.inner_text()
                    if "公開日" in label_text or "上映日" in label_text:
                        date_val = await label.evaluate("el => el.nextElementSibling ? el.nextElementSibling.innerText : null")
                        if date_val: release_date = date_val.strip(); break

            rating_el = await card.query_selector('.c-rating__score')
            rating = await rating_el.inner_text() if rating_el else "0"

            synopsis_el = await card.query_selector('.p-content-cassette__synopsis-desc-text')
            synopsis = (await synopsis_el.inner_text()).replace(">>続きを読む", "").strip() if synopsis_el else "あらすじ情報なし"

            # U-NEXTの配信状況（リンク文言に「見放題」「レンタル」が入っている）
            unext_el = await card.query_selector('a[href*="unext.jp/title/"]')
            unext_status = "なし"
            unext_link = ""
            if unext_el:
                href = await unext_el.get_attribute('href') or ""
                sid = re.search(r'/title/(SID\d+)', href)
                # アフィリエイト用のパラメータを外した作品ページURLにする
                unext_link = f"https://video.unext.jp/title/{sid.group(1)}" if sid else href
                unext_status = "見放題" if "見放題" in await unext_el.inner_text() else "レンタル"

            return {
                "title": title, "release_date": release_date, "rating": rating,
                "image_url": image_url, "synopsis": synopsis,
                "unext_status": unext_status, "unext_link": unext_link
            }

        # 全カードを並列処理
        tasks = [process_card(c) for c in cards]
        processed = await asyncio.gather(*tasks)
        page_results = [r for r in processed if r]

    except Exception as e:
        print(f"Error on page {url}: {e}")
    finally:
        await page.close()
    return page_results

async def scrape_filmarks(year, category, limit=300, progress_callback=None):
    year_str = str(year)
    decade = f"{year_str[:3]}0s"
    cat_map = {"アニメ": "list-anime", "映画": "list", "ドラマ": "list-drama"}
    base_url = f"https://filmarks.com/{cat_map[category]}/year/{decade}/{year}"

    results = []
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36"
        )

        # 1ページ目で総数を取得
        main_page = await context.new_page()
        total_count = 0
        try:
            await main_page.goto(base_url, wait_until="domcontentloaded")
            await main_page.wait_for_timeout(2000)

            # アドウォール回避
            try:
                btn = main_page.get_by_text("短い広告を視聴して")
                if await btn.count() > 0:
                    await btn.first.click()
                    await main_page.wait_for_timeout(2000)
            except: pass

            count_selectors = ['.p-content-list-header__count span', '.p-content-list__count span']
            for sel in count_selectors:
                el = await main_page.query_selector(sel)
                if el:
                    total_count = int((await el.inner_text()).replace(",", "").strip())
                    break
            if total_count == 0:
                match = re.search(r'(\d+)作品', await main_page.title())
                if match: total_count = int(match.group(1))
        finally:
            await main_page.close()

        if total_count == 0: total_count = 24
        total_pages = (total_count + 23) // 24

        # ページごとに並列実行
        chunk_size = 3
        for i in range(1, total_pages + 1, chunk_size):
            if len(results) >= limit: break # 上限チェック

            page_tasks = []
            for p_idx in range(i, min(i + chunk_size, total_pages + 1)):
                target_url = f"{base_url}?page={p_idx}"
                page_tasks.append(scrape_page(context, target_url))

            chunk_results = await asyncio.gather(*page_tasks)
            for pr in chunk_results:
                results.extend(pr)
                # 途中でも上限に達したらカット
                if len(results) >= limit:
                    results = results[:limit]
                    break

            # 進捗報告
            if progress_callback:
                progress_callback(len(results), min(total_count, limit))

        await browser.close()
    return results

# --- U-NEXT マイリスト操作 (アプリ専用プロファイルにログイン状態を保存) ---
async def unext_login():
    """ブラウザ画面を開いてU-NEXTにログインしてもらう。画面を閉じるまで待つ"""
    async with async_playwright() as p:
        context = await p.chromium.launch_persistent_context(
            UNEXT_PROFILE_DIR, headless=False, locale="ja-JP", no_viewport=True
        )
        page = context.pages[0] if context.pages else await context.new_page()
        await page.goto("https://account.unext.jp/login", wait_until="domcontentloaded")
        await page.wait_for_event("close", timeout=0)
        try:
            await context.close()
        except Exception:
            pass

async def unext_add_mylist(url):
    """作品ページのマイリストボタンを押す。
    戻り値: "added" / "already" / "login" (未ログイン) / "unknown" """
    async with async_playwright() as p:
        context = await p.chromium.launch_persistent_context(
            UNEXT_PROFILE_DIR, headless=True, locale="ja-JP"
        )
        try:
            page = await context.new_page()
            await page.goto(url, wait_until="domcontentloaded", timeout=60000)
            btn = page.locator(UNEXT_MYLIST_BTN).first
            await btn.wait_for(timeout=30000)
            # ログイン情報の読み込みでボタンの状態が切り替わるのを待つ
            await page.wait_for_timeout(2500)
            if await btn.get_attribute("aria-label") != UNEXT_ADD_LABEL:
                return "already"
            await btn.click()
            login_modal = page.get_by_text("ログインが必要です")
            for _ in range(20):
                await page.wait_for_timeout(250)
                if await login_modal.count() > 0 and await login_modal.first.is_visible():
                    return "login"
                if await btn.get_attribute("aria-label") != UNEXT_ADD_LABEL:
                    return "added"
            return "unknown"
        finally:
            await context.close()

def run_async(coro):
    """Streamlit(同期環境)から非同期処理を実行する"""
    if sys.platform == 'win32':
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()

def add_to_unext_mylist(row, idx):
    with st.spinner(f"「{row['title']}」をU-NEXTのマイリストに追加中..."):
        try:
            result = run_async(unext_add_mylist(row["unext_link"]))
        except Exception as e:
            st.session_state.unext_msg = ("error", f"マイリスト追加に失敗しました: {e}（ログイン画面を開いたままなら閉じてください）")
            return
    if result in ("added", "already"):
        st.session_state.unext_added.add(idx)
        msg = "マイリストに追加しました" if result == "added" else "すでにマイリストに入っています"
        st.session_state.unext_msg = ("success", f"「{row['title']}」: {msg}")
    elif result == "login":
        st.session_state.unext_msg = ("warning", "U-NEXTにログインしていません。サイドバーの「U-NEXTにログイン」からログインしてください。")
    else:
        st.session_state.unext_msg = ("warning", f"「{row['title']}」: 追加できたか確認できませんでした。U-NEXTのマイリストで確かめてください。")

MONTH_ALL = "すべて"
# 月で絞り込むときは年の一覧を最後まで取得する（Filmarksに月別の一覧がないため）
MONTH_SCRAPE_LIMIT = 2000

def release_year_month(release_date):
    """「2024年04月06日」形式の公開日から (年, 月) を取り出す（取れなければ None）"""
    m = re.search(r'(\d{4})年\s*(\d{1,2})月', str(release_date))
    return (int(m.group(1)), int(m.group(2))) if m else None

def run_scraping(year, category, month=MONTH_ALL):
    # 進捗表示用のプレースホルダ
    progress_bar = st.empty()

    def update_progress(current, total):
        pct = min(100, int(current / total * 100))
        progress_bar.markdown(f"**Filmarksから {year}年 の {category} データを収集中... {pct}%取得完了 ({current}/{total})**")

    limit = 300 if month == MONTH_ALL else MONTH_SCRAPE_LIMIT
    try:
        # コールバックを渡して実行
        results = run_async(scrape_filmarks(year, category, limit=limit, progress_callback=update_progress))
    except Exception as e:
        st.error(f"非同期処理の実行エラー: {str(e)}")
        return []
    if month != MONTH_ALL:
        # Filmarksの年は製作年なので、公開日の年と月の両方が一致する作品だけ残す
        target = (int(year), int(month.rstrip("月")))
        results = [r for r in results if release_year_month(r["release_date"]) == target]
    return results


def cleanup_images():
    """画像フォルダ内の中身をすべて削除する"""
    if os.path.exists(IMG_DIR):
        import shutil
        for filename in os.listdir(IMG_DIR):
            file_path = os.path.join(IMG_DIR, filename)
            try:
                if os.path.isfile(file_path) or os.path.islink(file_path):
                    os.unlink(file_path)
                elif os.path.isdir(file_path):
                    shutil.rmtree(file_path)
            except Exception:
                pass

# --- メイン UI ---
def main():
    # -- 起動時のクリーンアップ (初回のみ実行) --
    if "app_initialized" not in st.session_state:
        # ご要望通り、初期起動時はデータをクリアします
        if os.path.exists(DATA_FILE):
            try:
                os.remove(DATA_FILE)
            except:
                pass
        cleanup_images()
        st.session_state.app_initialized = True

    if "unext_added" not in st.session_state:
        st.session_state.unext_added = set()

    # -- サイドバー: U-NEXTログイン --
    with st.sidebar:
        st.markdown("### U-NEXT")
        st.caption("マイリスト追加を使う前に一度だけログインしてください。ログインが終わったら、開いたブラウザ画面を閉じると保存されます。")
        if st.button("U-NEXTにログイン 🔑", use_container_width=True):
            with st.spinner("ブラウザ画面でログインし、終わったら画面を閉じてください..."):
                try:
                    run_async(unext_login())
                    st.success("ログイン状態を保存しました")
                except Exception as e:
                    st.error(f"ログイン画面を開けませんでした: {e}")

    # -- データ取得 --
    data = load_data()
    df = pd.DataFrame(data) if data else pd.DataFrame(columns=["title", "release_date", "rating", "synopsis", "unext_status", "unext_link"])
    if "unext_status" not in df.columns:
        df["unext_status"] = "なし"
        df["unext_link"] = ""

    # -- 上部コントロールバー --
    # -- メインコンテンツを単一のコンテナにまとめて幅を揃える --
    with st.container():
        # -- 上部コントロールバー --
        if "expander_open" not in st.session_state:
            st.session_state.expander_open = True

        with st.expander("🌐 新規データ取得", expanded=st.session_state.expander_open):
            with st.form("scrape_form"):
                col1, col_m, col2, col3 = st.columns([1, 1, 1, 1.5])
                with col1:
                    target_year = st.number_input("取得する年", min_value=1950, max_value=2050, value=2025)
                with col_m:
                    target_month = st.selectbox("公開月", [MONTH_ALL] + [f"{m}月" for m in range(1, 13)])
                with col2:
                    target_category = st.selectbox("カテゴリ", ["アニメ", "映画", "ドラマ"])
                with col3:
                    st.write("") # スペース調整用
                    st.write("")
                    submit_btn = st.form_submit_button("取得開始 🚀")

                if submit_btn:
                    # 検索開始前に古い画像をクリア
                    cleanup_images()
                    st.session_state.unext_added = set()

                    new_data = run_scraping(target_year, target_category, target_month)
                    if new_data:
                        added, updated = save_data(new_data)
                        st.success(f"取得完了: 新規 {added} 件 / 更新 {updated} 件")
                        st.session_state.expander_open = False # 検索完了後に閉じる
                        st.rerun()
                    else:
                        st.warning("データが取得できませんでした。セレクタやページ構造を確認してください。")

        if df.empty:
            st.info("データがありません。上のパネルからスクレイピングを実行してデータを取得してください。")
            return

        # --- 親ページにグローバルモーダルをiframe経由で注入（height=0で不可視）---
        import streamlit.components.v1 as components
        components.html("""
        <script>
        (function() {
            var parent = window.parent;
            var pdoc   = parent.document;

            // 二重登録防止
            if (pdoc.getElementById('zoomModal')) return;

            // モーダルDIV を親のbodyに追加
            var modal = pdoc.createElement('div');
            modal.id = 'zoomModal';
            modal.style.cssText = [
                'display:none','position:fixed','inset:0',
                'background:rgba(0,0,0,0.88)',
                'z-index:2147483647',
                'justify-content:center','align-items:center',
                'cursor:zoom-out'
            ].join(';');
            modal.addEventListener('click', function() {
                modal.style.display = 'none';
            });

            var hint = pdoc.createElement('span');
            hint.textContent = '✕  クリックして閉じる';
            hint.style.cssText = [
                'position:fixed','top:16px','right:24px',
                'color:#fff','font-size:16px',
                'font-family:sans-serif','opacity:0.85',
                'user-select:none','pointer-events:none'
            ].join(';');

            var img = pdoc.createElement('img');
            img.id = 'zoomModalImg';
            img.style.cssText = [
                'width: 95vw','height: 95vh', /* 画面いっぱいに拡大 */
                'object-fit: contain', /* アスペクト比を維持しつつ限界まで大きく */
                'border-radius:4px',
                'box-shadow:0 8px 64px rgba(0,0,0,0.9)',
                'transition: transform 0.2s ease'
            ].join(';');
            img.addEventListener('click', function(e) {
                modal.style.display = 'none';
            });

            modal.appendChild(hint);
            modal.appendChild(img);
            pdoc.body.appendChild(modal);

            // サムネイル(img.zoom-thumb)のクリックを親ページでまとめて受け取る
            pdoc.addEventListener('click', function(e) {
                var t = e.target;
                if (t && t.classList && t.classList.contains('zoom-thumb')) {
                    img.src = t.src;
                    modal.style.display = 'flex';
                }
            });
        })();
        </script>
        """, height=0)

        st.subheader("📋 作品一覧")
        counts = df["unext_status"].value_counts()
        st.markdown(f"**全 {len(df)} 作品**　（U-NEXT 見放題 {counts.get('見放題', 0)} / レンタル {counts.get('レンタル', 0)} / なし {counts.get('なし', 0)}）")

        if "unext_msg" in st.session_state:
            level, msg = st.session_state.pop("unext_msg")
            getattr(st, level)(msg)

        # リスト表示領域
        for idx, row in df.iterrows():
            disp_title = row['title']
            disp_rating = row['rating']

            with st.container(border=True):
                # 画像の大きさを維持しつつカラム比率を戻す (1.1 : 7.4 : 1.5)
                det_img_col, det_info_col, det_btn_col = st.columns([1.1, 7.4, 1.5], gap="small")

            with det_img_col:
                render_zoomable_image(row.get("image_url"))


            with det_info_col:
                # CSS装飾用のマーカーをタイトルと一体化させ、無駄な縦スペースを作らない。HTMLタグを使ってパースエラーを防ぐ
                st.markdown(f'<div class="anime-card-marker" style="display:none"></div><h3 class="anime-title">{disp_title}</h3>', unsafe_allow_html=True)
                st.markdown(f'<div class="anime-meta">⭐ <b>{disp_rating}</b> &nbsp;&nbsp;|&nbsp;&nbsp; 🗓️ <b>公開日:</b> {row["release_date"]}</div>', unsafe_allow_html=True)
                # あらすじを大きめのフォントで表示
                synopsis = row['synopsis']
                st.markdown(f'<div class="synopsis-text">{synopsis}</div>', unsafe_allow_html=True)

            with det_btn_col:
                # U-NEXT: 見放題だけマイリスト追加ボタンを出す
                unext_status = row.get('unext_status') or "なし"
                if unext_status == "見放題":
                    if idx in st.session_state.unext_added:
                        st.button("✅ マイリスト追加済み", key=f"un_done_{idx}", use_container_width=True, disabled=True)
                    elif st.button("U-NEXT 見放題 ➕ マイリスト", key=f"un_add_{idx}", use_container_width=True, type="primary"):
                        add_to_unext_mylist(row, idx)
                        st.rerun()
                else:
                    st.button(f"U-NEXT {unext_status}", key=f"un_none_{idx}", use_container_width=True, disabled=True)

if __name__ == "__main__":
    main()
