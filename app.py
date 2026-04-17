import streamlit as st
import pandas as pd
import json
import os
import webbrowser
import asyncio
import sys
import subprocess
import requests
import hashlib
import re
from playwright.async_api import async_playwright
import base64
import urllib.parse


# --- セキュリティについて ---
# YouTubeの動画特定に使用しているPlaywrightは、常に「シークレットモード」と同様の
# クリーンな状態で起動されます。お使いのブラウザのCookieやGoogleアカウント情報には 
# 一切アクセスできませんので、アカウントの安全性は確保されています。

# --- 実行ボタン（再生ボタン）対応 ---
if not st.runtime.exists():
    print("Dashboard is launching...")
    subprocess.Popen([sys.executable, "-m", "streamlit", "run", sys.argv[0]])
    sys.exit(0)

# --- 設定 ---
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(BASE_DIR, "movies_data.json")
IMG_DIR = os.path.join(BASE_DIR, "images")

if not os.path.exists(IMG_DIR):
    os.makedirs(IMG_DIR)

st.set_page_config(
    page_title="映像作品管理ダッシュボード",
    page_icon="🎬",
    layout="wide",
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

@st.cache_data
def get_image_base64(path):
    """ローカル画像をBase64文字列に変換する（キャッシュ付き）"""
    if not path or not os.path.exists(path):
        return ""
    try:
        with open(path, "rb") as f:
            return base64.b64encode(f.read()).decode()
    except:
        return ""

def render_zoomable_image(img_b64, height=210):
    """画像サムネイルを表示。クリック時に親ページへpostMessageで通知する"""
    if not img_b64:
        st.write("📷 No Image")
        return

    import streamlit.components.v1 as components
    components.html(f"""
    <style>
        body {{ margin:0; padding:0; background:transparent; overflow:hidden; }}
        img {{
            width: 100%;
            height: 100%;
            max-height: {height}px;
            object-fit: cover; /* 枠にぴったり合わせる */
            display: block;
            cursor: zoom-in;
            background-color: transparent;
            transition: opacity 0.3s ease, transform 0.3s ease;
        }}
        img:hover {{ 
            opacity: 0.8;
        }}
    </style>
    <div style="display: flex; justify-content: center; align-items: center; height: {height}px; width: 100%;">
        <img src="data:image/jpeg;base64,{img_b64}"
             onclick="window.parent.postMessage({{type:'zoomImage', src:this.src}}, '*')" />
    </div>
    """, height=height, scrolling=False)



# --- スクレイピング関数 (Playwright / asyncio) ---
import aiohttp

async def download_image(session, image_url, img_dir):
    """画像を非同期でダウンロードして保存する"""
    if not image_url:
        return ""
    try:
        img_ext = image_url.split('.')[-1].split('?')[0]
        if len(img_ext) > 4: img_ext = "jpg"
        img_name = hashlib.md5(image_url.encode()).hexdigest() + "." + img_ext
        save_path = os.path.join(img_dir, img_name)
        
        if os.path.exists(save_path):
            return save_path
            
        async with session.get(image_url, timeout=10) as response:
            if response.status == 200:
                content = await response.read()
                with open(save_path, "wb") as f:
                    f.write(content)
                return save_path
    except:
        pass
    return ""

async def scrape_page(context, url, img_session):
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
            
            vod_el = await card.query_selector('a[href*="amazon.co.jp"]')
            vod_link = ""
            is_prime_unlimited = False
            if vod_el:
                vod_link = await vod_el.get_attribute('href')
                # リンク内のテキストをチェックして「見放題」が含まれているか判定
                inner_text = await vod_el.inner_text()
                if "見放題" in inner_text:
                    is_prime_unlimited = True
            
            # 画像ダウンロード
            local_path = await download_image(img_session, image_url, IMG_DIR)
            
            return {
                "title": title, "release_date": release_date, "rating": rating,
                "image_url": local_path or image_url, "synopsis": synopsis, "vod_link": vod_link,
                "is_prime_unlimited": is_prime_unlimited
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

async def scrape_filmarks(year, category, progress_callback=None):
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
        
        # --- セッション作成して画像取得を高速化 ---
        async with aiohttp.ClientSession() as img_session:
            # ページごとに並列実行
            chunk_size = 3
            for i in range(1, total_pages + 1, chunk_size):
                if len(results) >= 300: break # 上限チェック
                
                page_tasks = []
                for p_idx in range(i, min(i + chunk_size, total_pages + 1)):
                    target_url = f"{base_url}?page={p_idx}"
                    page_tasks.append(scrape_page(context, target_url, img_session))
                
                chunk_results = await asyncio.gather(*page_tasks)
                for pr in chunk_results:
                    results.extend(pr)
                    # 途中でも300件に達したらカット
                    if len(results) >= 300:
                        results = results[:300]
                        break
                
                # 進捗報告
                if progress_callback:
                    progress_callback(len(results), min(total_count, 300))
            
        await browser.close()
    return results

# YouTube自動検索ロジックはセキュリティ・プライバシー配慮のため廃止しました
# 代わりにユーザー自身のブラウザで直接検索を行うボタンを提供します

def run_scraping(year, category):
    # 進捗表示用のプレースホルダ
    progress_bar = st.empty()
    
    def update_progress(current, total):
        pct = min(100, int(current / total * 100))
        progress_bar.markdown(f"**Filmarksから {year}年 の {category} データを収集中... {pct}%取得完了 ({current}/{total})**")

    # Streamlit(同期環境)からasyncioを実行するためのラッパー
    try:
        import sys
        if sys.platform == 'win32':
            asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
            
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        # コールバックを渡して実行
        return loop.run_until_complete(scrape_filmarks(year, category, progress_callback=update_progress))
    except Exception as e:
        import traceback
        st.error(f"非同期処理の実行エラー: {str(e)}")
        return []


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
        
    # -- データ取得 --
    data = load_data()
    df = pd.DataFrame(data) if data else pd.DataFrame(columns=["title", "release_date", "rating", "synopsis", "vod_link"])

    # -- 上部コントロールバー --
    # -- メインコンテンツを単一のコンテナにまとめて幅を揃える --
    with st.container():
        # -- 上部コントロールバー --
        if "expander_open" not in st.session_state:
            st.session_state.expander_open = True
            
        with st.expander("🌐 新規データ取得", expanded=st.session_state.expander_open):
            with st.form("scrape_form"):
                col1, col2, col3 = st.columns([1, 1, 2])
                with col1:
                    target_year = st.number_input("取得する年", min_value=1950, max_value=2050, value=2025)
                with col2:
                    target_category = st.selectbox("カテゴリ", ["アニメ", "映画", "ドラマ"])
                with col3:
                    st.write("") # スペース調整用
                    st.write("")
                    submit_btn = st.form_submit_button("取得開始 🚀")
                    
                if submit_btn:
                    # 検索開始前に古い画像をクリア
                    cleanup_images()
                    
                    new_data = run_scraping(target_year, target_category)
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

            // postMessage リスナーを親ウィンドウに登録
            parent.addEventListener('message', function(e) {
                if (e.data && e.data.type === 'zoomImage') {
                    img.src = e.data.src;
                    modal.style.display = 'flex';
                }
            });
        })();
        </script>
        """, height=0)

        st.subheader("📋 作品一覧")
        st.markdown(f"**全 {len(df)} 作品**")

        # リスト表示領域
        for idx, row in df.iterrows():
            disp_title = row['title']
            disp_rating = row['rating']
            
            with st.container(border=True):
                # 画像の大きさを維持しつつカラム比率を戻す (1.1 : 7.4 : 1.5)
                det_img_col, det_info_col, det_btn_col = st.columns([1.1, 7.4, 1.5], gap="small")
            
            with det_img_col:
                img_path = row.get("image_url")
                img_b64 = get_image_base64(img_path) if img_path else ""
                render_zoomable_image(img_b64)

            
            with det_info_col:
                # CSS装飾用のマーカーをタイトルと一体化させ、無駄な縦スペースを作らない。HTMLタグを使ってパースエラーを防ぐ
                st.markdown(f'<div class="anime-card-marker" style="display:none"></div><h3 class="anime-title">{disp_title}</h3>', unsafe_allow_html=True)
                st.markdown(f'<div class="anime-meta">⭐ <b>{disp_rating}</b> &nbsp;&nbsp;|&nbsp;&nbsp; 🗓️ <b>公開日:</b> {row["release_date"]}</div>', unsafe_allow_html=True)
                # あらすじを大きめのフォントで表示
                synopsis = row['synopsis']
                st.markdown(f'<div class="synopsis-text">{synopsis}</div>', unsafe_allow_html=True)
                
            with det_btn_col:
                # Prime Videoボタンの制御
                has_amazon = (row.get('vod_link') and 'amazon' in str(row['vod_link']).lower())
                is_unlimited = row.get('is_prime_unlimited', False)

                if has_amazon and is_unlimited:
                    if st.button("Prime Video 🛒", key=f"pv_{idx}", use_container_width=True, type="primary"):
                        webbrowser.open_new(row['vod_link'])
                else:
                    st.button("Prime Video なし", key=f"pv_none_{idx}", use_container_width=True, disabled=True)
                
                # YouTube検索
                search_query = f"{disp_title} 公式 予告 PV"
                youtube_url = f"https://www.youtube.com/results?search_query={urllib.parse.quote(search_query)}"
                if st.button("YouTube検索 🔍", key=f"yt_{idx}", use_container_width=True):
                    webbrowser.open_new(youtube_url)

if __name__ == "__main__":
    main()
