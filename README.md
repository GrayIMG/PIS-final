# PIS — Personal Intelligence System（個人智能守護者）

> 設計者：林以諾（小灰大人）｜開發：小河（開發總監）
>
> 核心文件：`PIS系統架構書.md`（v1.0）· `PIS_系統開發計畫書.md`（dev-plan v004）

## 目錄結構

```
D:\PIS\
├── PIS系統架構書.md           # 核心文件① — 永久在根目錄，不移動
├── PIS_系統開發計畫書.md      # 核心文件② — 永久在根目錄，不移動
├── src/pis/                   # Python 後端（結構依開發計畫書 §目錄結構）
├── tests/                     # pytest 測試
├── electron/                  # 桌面人型玩偶介面（Electron）
├── docs/
│   ├── design/                # 設計規格（桌面人型介面開發規格等）
│   └── workflow/              # 開發流程規範（development-process、acceptance-principles）
├── data/                      # 執行期資料（SQLite，不進版控）
└── 不再需要/                   # 隔離區（不進版控，驗收後清除）
```

**文件放置規則**（2026-12-10 起執行）：

1. 兩大核心文件永久在 `D:\PIS\` 根目錄，永不移動，且一律進版控
2. 代碼結構＝開發計畫書 §目錄結構（`src/pis/`、`tests/`、`electron/`、`pyproject.toml`）
3. 其餘文件一律進 `docs/` 對應子類：設計規格 → `docs/design/`、流程規範 → `docs/workflow/`
4. 根目錄只允許上述固定檔案；新檔案不符合分類即違規
5. 執行期資料（`data/`）、建置產物、快取一律不進版控

## 啟動

### 後端（Python）

```
cd D:\PIS\src
..\.venv\Scripts\python.exe -m pis.cli start
```

啟動聊天伺服器（port 8765）。其他指令：`inject`（注入測試事件）、`rest`（休息模式）、`respond`、`status`。

### 桌面玩偶（Electron）

```
cd D:\PIS\electron
npm install
npm start
```

### 測試

```
cd D:\PIS
.venv\Scripts\python.exe -m pytest
```