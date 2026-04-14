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
        padding-top: 0rem;
        padding-bottom: 0rem;
        max-width: 95%;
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
    # 要望に基づき、取得ごとに既存データをクリアして新しいデータのみを保存
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(new_data, f, ensure_ascii=False, indent=2)
    return len(new_data), 0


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
            vod_link = await vod_el.get_attribute('href') if vod_el else ""
            
            # 画像ダウンロード
            local_path = await download_image(img_session, image_url, IMG_DIR)
            
            return {
                "title": title, "release_date": release_date, "rating": rating,
                "image_url": local_path or image_url, "synopsis": synopsis, "vod_link": vod_link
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
        if os.path.exists(DATA_FILE):
            try:
                os.remove(DATA_FILE)
            except:
                pass
        # 画像もクリア
        cleanup_images()
        
        st.session_state.app_initialized = True
        st.session_state.selected_movie = None
        
    # -- データ取得 --
    data = load_data()
    df = pd.DataFrame(data) if data else pd.DataFrame(columns=["title", "release_date", "rating", "synopsis", "vod_link"])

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
                    st.session_state.selected_movie = None
                    st.session_state.expander_open = False # 検索完了後に閉じる
                    st.rerun()
                else:
                    st.warning("データが取得できませんでした。セレクタやページ構造を確認してください。")

    # st.divider() は削除 (上に詰めるため)

    # -- 情報が無い場合 --
    if df.empty:
        st.info("データがありません。上のパネルからスクレイピングを実行してデータを取得してください。")
        return

    # メンテナンス機能は削除されました
            
    # -- 左右2ペインのレイアウト --
    left_col, right_col = st.columns([1.2, 1.5], gap="large")

    # --- データの表示 ---
    # フィルタリング機能は削除し、現在のデータファイルをそのまま表示（取得時にリセットされるため）
    
    # ----- 左側: 一覧 -----
    with left_col:
        st.subheader("📋 作品一覧")
        
        # 簡易的なテーブルリスト表示
        st.markdown(f"**全 {len(df)} 作品**")
        
        # 高さが伸びすぎるのを防ぐためのコンテナ (高さを400に抑えて全体を上に寄せる)
        list_container = st.container(height=450)
        with list_container:
            for idx, row in df.iterrows():
                # カード風のボタン表示
                disp_title = row['title']
                disp_rating = row['rating']
                
                # 選択状態のハイライト
                btn_type = "primary" if st.session_state.selected_movie and st.session_state.selected_movie['title'] == disp_title else "secondary"
                
                if st.button(f"⭐{disp_rating} | {disp_title}", key=f"btn_{idx}", use_container_width=True, type=btn_type):
                    st.session_state.selected_movie = row.to_dict()
                    st.rerun()

    # ----- 右側: 詳細レイアウト -----
    with right_col:
        selected = st.session_state.selected_movie
        
        if selected:
            # 詳細エリア内を2カラムに分割 (左:画像, 右:情報)
            det_img_col, det_info_col = st.columns([1, 1.5], gap="medium")
            
            with det_img_col:
                # 作品画像の表示 (ローカルキャッシュ)
                if selected.get("image_url") and os.path.exists(selected["image_url"]):
                    st.image(selected["image_url"], use_container_width=True)
                elif selected.get("image_url"):
                    st.image(selected["image_url"], use_container_width=True)
            
            with det_info_col:
                # タイトル
                st.markdown(f"## {selected['title']}")
                
                # 公開日・評価
                st.markdown(f"🗓️ 公開日: {selected['release_date']}　|　<span class='rating-star'>⭐ 評価: {selected['rating']}</span>", unsafe_allow_html=True)
                
                # あらすじ (カード枠なしでシンプルに)
                st.markdown("<br>**📖 あらすじ**", unsafe_allow_html=True)
                st.write(selected['synopsis'])
                
                st.markdown("<br>", unsafe_allow_html=True)
                
                # アクションボタンを縦に並べる
                # PrimeVideo
                if selected.get('vod_link') and 'amazon' in selected['vod_link'].lower():
                    if st.button("Prime Video で開く 🛒", use_container_width=True, type="primary"):
                        webbrowser.open_new(selected['vod_link'])
                else:
                    st.button("Prime Video 配信なし", use_container_width=True, disabled=True)
                
                # YouTube
                if st.button("YouTube で検索 🔍", use_container_width=True):
                    import urllib.parse
                    q = urllib.parse.quote(f"{selected['title']} 公式 PV")
                    webbrowser.open_new(f"https://www.youtube.com/results?search_query={q}")
                
                # Google
                if st.button("Google で検索 🌐", use_container_width=True):
                    import urllib.parse
                    q = urllib.parse.quote(f"アニメ {selected['title']} 公式 PV")
                    webbrowser.open_new(f"https://www.google.com/search?q={q}")
                    
        else:
            st.markdown("""
            <div style="height: 300px; display: flex; align-items: center; justify-content: center; border: 2px dashed #ccc; border-radius: 10px; color: #888;">
                左側のリストから作品を選択してください
            </div>
            """, unsafe_allow_html=True)

if __name__ == "__main__":
    main()
