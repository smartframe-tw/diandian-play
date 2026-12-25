# 縮圖排版準則

適用：標題與畫面都選定後，把字合成到圖上。

前面兩份先讀完再看這份：`thumbnail-hook.md`（標題怎麼寫）、`frame-selection.md`（畫面怎麼挑）。

---

## 安全區

平台 UI 會蓋掉縮圖的一部分。**字放進去就白做工。**

### IG Reels 封面（1080 × 1920）

```
┌─────────────────┐  ← 上方 200px：可能被狀態列／UI 蓋
│                 │
│                 │
│   ✅ 安全區      │  ← 中間 1080 × 1350 是個人檔案九宮格會顯示的範圍
│   (y 300~1400)  │     字一定放這裡
│                 │
│                 │
├─────────────────┤  ← 下方 420px：帳號名稱、文案、按鈕會蓋住
│   ❌ 不要放字    │
└─────────────────┘
```

### 其他平台

| 平台 | 尺寸 | 字的安全範圍 | 備註 |
|---|---|---|---|
| IG Reels | 1080×1920 | y 300～1400 | 九宮格只顯示中間 4:5，重點要在裡面 |
| YouTube Shorts | 1080×1920 | y 250～1500 | 右側有按鈕列，字不要貼右邊 |
| Threads | 1080×1350（4:5） | 四邊各留 80px | 直式在 Threads 會被裁 |
| 小紅書 | 1080×1440（3:4） | 四邊各留 80px | 封面字可以多一點 |
| YouTube 橫式 | 1280×720 | 四邊各留 60px | 右下角有時長標籤，避開 |

⚠️ 平台 UI 常改。**成品出來後請使用者實際上傳測一次**，不要只信這張表。

---

## 字級

中文字寬約等於字級。所以：

```
字級 ≈ (畫面寬 − 左右邊距×2) ÷ 每行字數
```

以 1080 寬、左右各留 60px 為例：

| 每行字數 | 字級 |
|---|---|
| 6 | 160 |
| 7 | 137 |
| 8 | 120 |
| 9 | 106 |
| 10 | 96 |
| 11 | 87 |
| 12 | 80 |

**下限 80px。** 低於這個在手機上讀不到，這時候該做的是砍字，不是縮字。

---

## 字體

中文縮圖一定要**粗體**，細字在小尺寸會消失。

| 字體 | 取得方式 |
|---|---|
| Noto Sans TC Black（推薦） | Google Fonts 免費，商用可 |
| 思源黑體 Heavy | 開源，同上 |
| macOS 蘋方 | `/System/Library/Fonts/PingFang.ttc`，需加 `:fontindex=` 選字重 |

⚠️ **字體授權要確認。** 用戶常用的一些「免費字體」其實禁商用。不確定就用 Noto Sans TC。

避免：明體／宋體（筆畫細）、書法體（小尺寸糊）、細黑（讀不到）。

---

## 三種襯底處理

字要跟背景分開，選一種：

### 1. 描邊（最通用）
深色描邊 6～10px。背景不太亂的時候用這個，最乾淨。

### 2. 底色塊（背景很亂時用）
半透明黑底 65%～75%，四周留 25～30px padding。可讀性最好，但比較有廣告感。

### 3. 整體遮罩（人臉在亮處時用）
畫面壓暗 35～45%，只讓臉部區域保持亮。字直接放暗區，不需要描邊。

**判斷方式**：看 `frame_score.py` 給的「留白區」。如果留白區的對比值低（平坦）→ 描邊就夠。如果整張都很亂 → 底色塊或遮罩。

---

## 位置與顏色

**位置**：
- 放在 `frame_score.py` 算出的留白區
- 他看向左邊 → 字放右邊（順著視線）
- ⛔ 不可壓到：眼睛、嘴巴、手勢的重點
- 表情很強（大笑、皺眉）→ 字更短、離臉更遠，讓臉當主角

**顏色**：
- 最多 **2 色**。主色白或黑，一個強調色用品牌色
- 強調色只上「最關鍵的 2～4 個字」，不要整句上色
- 淺背景 → 深字；深背景 → 淺字。中間色調 → 加底色塊

---

## ffmpeg drawtext 範本

先設變數（每次改這幾行就好）：

```bash
FONT="/path/to/NotoSansTC-Black.otf"
IN="_精華專案/03_成品/候選幀/f_007.jpg"
OUT="_精華專案/03_成品/縮圖.jpg"
```

### 範本 A：單行 ＋ 描邊

```bash
ffmpeg -y -i "$IN" -vf "\
drawtext=fontfile='$FONT':text='拍了三年才發現錯了':\
fontsize=120:fontcolor=white:\
borderw=8:bordercolor=black@0.9:\
shadowx=4:shadowy=4:shadowcolor=black@0.5:\
x=(w-text_w)/2:y=h*0.12" -q:v 2 "$OUT"
```

### 範本 B：雙行（每行一個 drawtext，好控制間距）

```bash
L1="拍了三年"
L2="才發現這是錯的"
FS=137                    # 依最長那行的字數查表
Y1="h*0.10"
Y2="h*0.10+$FS*1.25"      # 行距 1.25 倍

ffmpeg -y -i "$IN" -vf "\
drawtext=fontfile='$FONT':text='$L1':fontsize=$FS:fontcolor=white:\
borderw=8:bordercolor=black@0.9:x=(w-text_w)/2:y=$Y1,\
drawtext=fontfile='$FONT':text='$L2':fontsize=$FS:fontcolor=white:\
borderw=8:bordercolor=black@0.9:x=(w-text_w)/2:y=$Y2" \
-q:v 2 "$OUT"
```

### 範本 C：底色塊（背景很亂時）

```bash
ffmpeg -y -i "$IN" -vf "\
drawtext=fontfile='$FONT':text='多數人漏掉這一步':\
fontsize=120:fontcolor=white:\
box=1:boxcolor=black@0.7:boxborderw=28:\
x=(w-text_w)/2:y=h*0.12" -q:v 2 "$OUT"
```

### 範本 D：整體遮罩 ＋ 字（人臉在亮處）

```bash
ffmpeg -y -i "$IN" -vf "\
eq=brightness=-0.18,\
drawtext=fontfile='$FONT':text='我當時真的想放棄':\
fontsize=120:fontcolor=white:borderw=6:bordercolor=black@0.7:\
x=(w-text_w)/2:y=h*0.14" -q:v 2 "$OUT"
```

### 範本 E：品牌色強調字（兩段不同顏色）

```bash
BRAND="#FF6B35"           # 換成品牌色

ffmpeg -y -i "$IN" -vf "\
drawtext=fontfile='$FONT':text='一顆鏡頭':fontsize=137:fontcolor=white:\
borderw=8:bordercolor=black@0.9:x=(w-text_w)/2:y=h*0.10,\
drawtext=fontfile='$FONT':text='拍完整支片':fontsize=137:fontcolor=$BRAND:\
borderw=8:bordercolor=black@0.9:x=(w-text_w)/2:y=h*0.10+171" \
-q:v 2 "$OUT"
```

### 範本 F：橫式原檔 → 9:16 直式封面 ＋ 字（一次做完）

```bash
ffmpeg -y -i "$IN" -vf "\
crop=ih*9/16:ih,scale=1080:1920,\
drawbox=y=ih*0.72:h=ih*0.28:c=black@0.55:t=fill,\
drawtext=fontfile='$FONT':text='這行不需要天分':\
fontsize=120:fontcolor=white:borderw=6:bordercolor=black@0.8:\
x=(w-text_w)/2:y=h*0.76" -q:v 2 "$OUT"
```

### 語法注意事項

- **冒號要轉義**：`text='時間\:金錢'`
- **單引號**：文字裡有單引號時用 `\\\'`，或改用 `textfile=標題.txt`（推薦，中文長標題更安全）
- **`.ttc` 字體**要加 `:fontindex=N` 指定字重（蘋方：0=Regular、常用 Heavy 要試）
- 直立標點（「」。）在 drawtext 不會自動轉直排。**需要直排就不要用 ffmpeg**，交給設計工具
- 用 `textfile=` 的寫法：
  ```bash
  echo -n "拍了三年才發現錯了" > /tmp/title.txt
  ffmpeg -y -i "$IN" -vf "drawtext=fontfile='$FONT':textfile=/tmp/title.txt:..." -q:v 2 "$OUT"
  ```

---

## ⛔ 常見錯誤

| 錯誤 | 後果 |
|---|---|
| 字壓到眼睛 | 表情失效，縮圖等於白做 |
| 字放太低（IG 下方 420px） | 被帳號名稱蓋掉 |
| 字太多所以縮字級 | 小尺寸讀不到。要砍字不是縮字 |
| 用細字體 | 縮圖縮小後字消失 |
| 三種以上顏色 | 雜亂，重點消失 |
| 整句上品牌色 | 沒有重點 |
| 描邊太細（<4px） | 亂背景上還是分不開 |
| 忘記做三秒測試 | 交出去才發現讀不懂 |

---

## 交付前檢查

- [ ] 縮到 100px 寬還讀得懂（三秒測試）
- [ ] 字在平台安全區內（IG 特別注意下方 420px）
- [ ] 字級 ≥ 80px
- [ ] 沒有壓到眼睛、嘴巴、關鍵手勢
- [ ] 字體是粗體，且授權可商用
- [ ] 最多 2 色，強調色只上關鍵字
- [ ] 字與背景對比夠（描邊／底色塊／遮罩選一種）
- [ ] 同時輸出直式與原比例兩版（如果需要）
- [ ] 已請使用者實際上傳到平台測過一次

---

## 交付格式

輸出 2～3 個排版版本讓使用者選，不要只給一張：

```
_精華專案/03_成品/縮圖_A_描邊.jpg
_精華專案/03_成品/縮圖_B_底色塊.jpg
_精華專案/03_成品/縮圖_C_品牌色.jpg
```

回報時說明每版的差異（一句話就好），並提醒：這是 ffmpeg 合成的，**字距與細節微調建議進設計工具**，需要的話可以交給 設計師出設計 brief。
