# PIS 桌面人型角色 — 圖像規格書與 AI 提示詞

> 本文檔供 KIMI K3 PRO（或同等 AI 圖像生成工具）生成 PIS 桌面管家角色圖檔使用。
> 
> 風格要求：仿3D動漫風格（cel-shading + soft lighting），真實人體比例，透明背景 PNG。

---

## 一、全局風格規範

### 1.1 畫風定義

| 項目 | 描述 |
|------|------|
| **畫風** | 仿3D動漫（Cel-shading with soft gradients） |
| **比例** | 真實人體比例，7.5~8頭身 |
| **光影** | 柔和主光（左上方45°），陰影邊界柔和不銳利，高光明顯 |
| **材質** | 布料有微妙褶皺與光澤變化，皮膚有柔和過渡 |
| **輪廓** | 細線描邊（1px黑色或深色），線條柔和不突兀 |
| **景深** | 人物清晰，無背景（純透明） |
| **基調** | 高雅管家形象，專業而不嚴肅，溫暖而不輕浮 |

### 1.2 生成格式要求

| 項目 | 要求 |
|------|------|
| **輸出格式** | PNG（無透明通道壓縮） |
| **背景** | 純透明（alpha通道100%透明） |
| **解析度** | 1024×1600 px（寬×高） |
| **人物置中** | 人物水平置中，腳底對齊底部留10%空間 |
| **動作** | 自然站姿，雙手自然下垂，微重心偏移 |

### 1.3 生成提示詞通用開頭（所有角色共用前綴）

```
Ultra detailed anime-style illustration, faux 3D rendering with cel-shading and soft gradients, highly detailed, professional character art.
```

### 1.4 通用負面提示詞（所有角色共用）

```
blurry, low quality, distorted, deformed, bad anatomy, extra limbs, missing limbs,
flat color, solid color background, gradient background, shadow on ground,
text, watermark, signature, cartoon chibi, super deformed, pixel art,
3D render, polygonal, low poly, realistic photo, photograph, real person
```

---

## 二、男管家角色規格

### 2.1 角色設定

| 項目 | 描述 |
|------|------|
| **姓名** | 管家（Butler） |
| **性別** | 男 |
| **年齡** | 約28-32歲 |
| **身高** | 178-182cm（以7.5頭身計） |
| **體型** | 修長挺拔，肩寬腰窄，不肥胖不過於消瘦 |
| **膚色** | 白皙偏暖調（#FDDCB5 範圍） |

### 2.2 各部位精確描述（由上至下逐層）

#### 【頭部】
| 層 | 元素 | 精確描述 |
|----|------|----------|
| 1 | **頭髮** | 深黑色（#1A1A2E），短髮，兩側修剪整齊貼合頭骨，頂部略蓬鬆有層次。額前左偏分（6:4比例），劉海不遮眉毛。髮絲有柔和高光線條（左上方光源所致），髮際線整齊自然。 |
| 2 | **眉毛** | 深色（#2C3E50），略帶弧度，中等濃度，眉頭略粗、眉尾自然收細，呈現溫和而專注的神態。 |
| 3 | **眼睛** | 藍色（#4A90D9），杏仁形眼型，內眼角略尖、外眼角自然上揚。瞳孔深色（#1A1A2E），虹膜漸變藍色。上眼瞼有陰影（上方光源）。眼白潔白略帶柔光。右眼內側有高光亮點（1-2px）。眼神溫和而可靠，嘴角微揚呈現從容表情。 |
| 4 | **鼻子** | 柔和的輪廓線，鼻樑細直，鼻尖微圓。右側（觀眾左側）有陰影，左側有柔和高光。 |
| 5 | **鬍子** | 上鬍（Mustache），深黑色，兩端自然向下彎曲，中等厚度，不覆蓋嘴角。輪廓線清晰。 |
| 6 | **嘴巴** | 微笑弧度，嘴角微微上揚，嘴唇自然薄度，上唇有弓形線。閉嘴狀態。 |
| 7 | **耳朵** | 標準人體比例，部分被頭髮遮蓋，可見左耳輪廓。 |
| 8 | **頸部** | 修長適中，有柔和陰影過渡到領口。 |

#### 【帽子】
| 層 | 元素 | 精確描述 |
|----|------|----------|
| 9 | **帽冠（Crown）** | 圓筒形，深黑色/深炭灰色（#1A252F），高度約12cm（從帽簷到頂部）。頂部平坦，正面有自然凹陷（帽冠成型痕跡）。布料質感，有細微褶皺線條。左上方有柔和高光條。 |
| 10 | **帽簷（Brim）** | 圓形平底，比帽冠寬約5cm，深黑色/深炭灰色。邊緣有細微厚度線條。 |
| 11 | **帽帶（Hatband）** | 環繞帽冠底部，皇家藍（#4A90D9），寬度約1.5cm。左右兩側有微妙褶皺。 |

#### 【軀幹/服裝】
| 層 | 元素 | 精確描述 |
|----|------|----------|
| 12 | **襯衫領口** | 白色（#ECF0F1），標準硬領，領尖微張呈V字形。領口內部陰影偏灰藍（#BDC3C7）。 |
| 13 | **領結** | 紅色/深紅色（#E74C3C），蝴蝶結造型，左右對稱，中央有收束點。表面有柔和高光。 |
| 14 | **背心（Waistcoat）** | 深炭灰色（#2C3E50），V領設計露出白色襯衫。前襟中央有3-4顆鈕扣（圓形，深色與背心同色）。肩線自然貼合。有微妙的光線過渡（左側較亮）。 |
| 15 | **西裝外套** | 深炭灰色（#34495E），比背心略淺一層以營造深度感。有標準翻領（Lapel），左胸有口袋巾（白色，簡潔折疊）。外套下擺在背心兩側微露。袖子覆蓋手臂至手腕。 |
| 16 | **西裝褲** | 與外套同色（#34495E），直筒剪裁，前中線有細微褶皺線條。褲腳覆蓋皮鞋上部。 |

#### 【四肢/配件】
| 層 | 元素 | 精確描述 |
|----|------|----------|
| 17 | **手套（右手）** | 白色禮儀手套（#FFFFFF），僅戴在右手。手套緊貼手指輪廓，手腕處有收邊線條。有柔和陰影顯示手指形狀。 |
| 18 | **左手** | 裸手（無手套），膚色與臉部一致。自然下垂於身體側邊，手指自然併攏微彎。 |
| 19 | **皮鞋（右）** | 黑色漆皮（#1A1A2E）， Oxford 款式，尖頭。表面有高亮反光（左上方光源）。鞋底有層次感。 |
| 20 | **皮鞋（左）** | 與右鞋相同，位置稍後。 |
| 21 | **腰間配件** | 細腰帶（黑色），右側有簡潔銀色/金屬色（#BDC3C7）小腰帶扣。 |

### 2.3 男管家 AI 生成提示詞（Idle 待機狀態）

```
Ultra detailed anime-style illustration, faux 3D rendering with cel-shading and soft gradients, highly detailed, professional character art.

A handsome male butler in his early 30s, standing in a natural relaxed pose, 7.5 head proportions, full body shot.

HAIR: Short jet-black hair (#1A1A2E), neatly styled with side part (6:4), smooth texture with soft highlights on the left side from top-left lighting.

FACE: Warm fair skin, sharp but gentle facial features, almond-shaped blue eyes (#4A90D9) with dark pupils, soft subtle mustache on upper lip, slight confident smile showing approachable personality.

HAT: Formal top hat, dark charcoal black (#1A252F), tall cylindrical crown with flat top and slight front indentation, wide flat brim, royal blue hatband (#4A90D9) around the base of the crown, subtle fabric texture and soft highlight on the left side.

OUTFIT - Formal butler attire:
- Crisp white dress shirt with stiff collar, V-neck opening showing chest
- Red bowtie (#E74C3C), symmetrical蝴蝶結 shape with center knot, soft highlight
- Dark charcoal waistcoat (#2C3E50), V-neck exposing white shirt, 3-4 matching buttons down center front
- Dark charcoal suit jacket (#34495E), notched lapels, white pocket square in left breast pocket, slightly lighter shade than waistcoat for depth layering
- Matching dark charcoal suit trousers, straight cut with subtle front crease
- Black Oxfords (#1A1A2E), pointed toe, glossy patent leather with bright highlight reflection on the right shoe
- Thin black belt with small metallic buckle on right side
- White礼仪 glove on right hand only, wrist band detail
- Left hand bare, relaxed at side with fingers gently curled

LIGHTING: Top-left soft directional light source, right side subtle shadow gradient on face and body, fabric folds with soft shadows and gentle highlights, cel-shading with smooth color transitions rather than hard banding.

POSE: Standing naturally with slight weight on left leg, right arm slightly forward with gloved hand relaxed, left arm hanging naturally at side, feet slightly apart in comfortable stance.

STYLING: Clean outline strokes (1px dark), anime cel-shading with soft gradient transitions, realistic fabric draping and wrinkles, soft depth and volume rendering.

Pure transparent background, no ground shadow, no background elements.
```

### 2.4 男管家 AI 生成提示詞（Talking 說話狀態）

> 差異點僅在嘴巴和眼睛：嘴巴張開成微笑狀，眼睛略放大顯得更有活力

```
Ultra detailed anime-style illustration, faux 3D rendering with cel-shading and soft gradients, highly detailed, professional character art.

A handsome male butler in his early 30s, standing in a natural relaxed pose, 7.5 head proportions, full body shot, mouth open in a warm talking expression.

[same hair, face base, hat, and outfit descriptions as idle...]

FACE: Warm fair skin, sharp but gentle facial features, almond-shaped blue eyes (#4A90D9) slightly wider and more lively than neutral expression, soft subtle mustache on upper lip, MOUTH OPEN in a warm talking smile — upper and lower lips parted to show a glimpse of white teeth inside, dynamic lip shape suggesting speech, natural lip color with darker red inside mouth, corners of mouth slightly raised.

LIGHTING: Top-left soft directional light source, right side subtle shadow gradient on face and body.

[same pose, styling, background as idle...]

Pure transparent background, no ground shadow, no background elements.
```

### 2.5 男管家 AI 生成提示詞（Listening 聆聽狀態）

> 差異點：頭部微傾（約15°向右偏），眼睛呈現專注眼神

```
Ultra detailed anime-style illustration, faux 3D rendering with cel-shading and soft gradients, highly detailed, professional character art.

A handsome male butler in his early 30s, head tilted slightly right (~15 degrees), focused and attentive expression, 7.5 head proportions, full body shot.

[same hair, hat, and outfit descriptions as idle...]

FACE: Warm fair skin, sharp but gentle facial features, blue eyes (#4A90D9) looking slightly upward with focused attentive gaze, eyebrows slightly raised suggesting interest and engagement, mouth closed in a gentle neutral expression, soft subtle mustache on upper lip.

LIGHTING: Top-left soft directional light source, right side subtle shadow gradient.

POSE: Standing naturally, head tilted slightly to the right (~15 degrees), arms relaxed at sides.

[same styling, background as idle...]

Pure transparent background, no ground shadow, no background elements.
```

---

## 三、女管家角色規格

### 3.1 角色設定

| 項目 | 描述 |
|------|------|
| **姓名** | 女管家（Female Butler） |
| **性別** | 女 |
| **年齡** | 約26-30歲 |
| **身高** | 165-170cm（以7.5頭身計） |
| **體型** | 優雅勻稱，曲線自然，不誇張 |
| **膚色** | 白皙偏暖調（#FDDCB5 範圍） |

### 3.2 各部位精確描述（由上至下逐層）

#### 【頭部】
| 層 | 元素 | 精確描述 |
|----|------|----------|
| 1 | **頭髮（後面）** | 深棕色至黑色（#5D4037 漸變至 #2C1810），長及腰際（約至臀部下方），順直髮型。兩側頭髮垂落肩前，有柔和高光線條（左上方光源）。髮梢微內彎自然弧度。 |
| 2 | **頭髮（劉海）** | 齊眉短劉海，微微弧線，右側略長遮蓋部分額頭。與後面頭髮同色。劉海間隙透出額頭皮膚。 |
| 3 | **頭髮（側邊）** | 兩側長髮自然垂落於肩膀前，髮梢至胸部下方。左側髮束有明顯高光（左上方光源）。 |
| 4 | **蝴蝶結髮飾** | 頭頂偏後位置，深粉色/紅色（#E91E8C），蝴蝶結造型。中央有圓形珍珠/寶石裝飾（白色圓球，直徑約2cm，表面有柔和高光）。蝴蝶結兩翼自然下垂。 |
| 5 | **眉毛** | 深棕色（#5D4037），柔和彎曲的細眉，眉頭略低、眉尾微揚，呈現溫柔神態。 |
| 6 | **眼睛** | 深棕色（#5D4037），大而圓的杏仁形眼型，眼角略圓潤。瞳孔深色（#2C1810），虹膜漸變棕色。上眼瞼有陰影。睫毛明顯但自然（非濃密型），眼尾有細微眼線感。眼神溫柔可靠，嘴角微揚呈現從容微笑。 |
| 7 | **鼻子** | 小巧柔和，鼻梁細直，鼻尖圓潤。右側有陰影，左側有柔和高光。 |
| 8 | **嘴巴** | 微笑弧度，嘴角自然上揚，嘴唇中等厚度，上唇有弓形線。自然唇色（淺粉色 #D4879A），閉嘴微笑。 |
| 9 | **腮紅** | 雙頰有柔和粉色腮紅（#FFB6C1，透明度約30%），圓形暈染效果。 |
| 10 | **耳朵** | 部分被頭髮遮蓋，可見左耳輪廓。佩戴小型珍珠耳環（白色圓形，直徑約0.5cm）。 |
| 11 | **頸部** | 修長，佩戴細鏈珍珠項鍊。 |

#### 【項鍊】
| 層 | 元素 | 精確描述 |
|----|------|----------|
| 12 | **珍珠項鍊** | 白色細鏈（#FFFFFF），貼合頸部曲線，頸前垂下5顆小珍珠（每顆直徑約0.4cm），排列成自然垂墜弧線。珍珠表面有柔和高光點。 |

#### 【軀幹/服裝】
| 層 | 元素 | 精確描述 |
|----|------|----------|
| 13 | **襯衫/上衣** | 白色（#FFFFFF），有領設計（V領開口），領尖微張。前襟有2-3顆小鈕扣（白色或淺粉色）。袖口有白色袖克夫（Cuff），邊緣微露於外套外。 |
| 14 | **外套/背心** | 深炭灰色（#2C3E50），V領設計露出白色襯衫和珍珠項鍊。前襟有3顆鈕扣。肩部自然貼合，袖長及肘。 |
| 15 | **裙子** | 深藍色/深炭灰色（#34495E），A字剪裁，及膝長度（膝蓋上方2-3cm）。裙面有自然垂墜褶皺線條（正面2-3條弧形褶皺）。腰部有收腰設計，突出腰線。右側有細微口袋線條。 |
| 16 | **絲襪** | 黑色透膚絲襪（#2C1810），覆蓋大腿至腳踝，有微妙的光澤過渡（腿部曲線上有柔和高光帶）。 |

#### 【四肢/配件】
| 層 | 元素 | 精確描述 |
|----|------|----------|
| 17 | **手套（右手）** | 白色禮儀手套（#FFFFFF），僅戴在右手。手套緊貼手指輪廓，手腕處有收邊。 |
| 18 | **左手** | 裸手，膚色與臉部一致。自然下垂於身體側邊。 |
| 19 | **皮鞋（右）** | 黑色（#1A1A2E），小方頭或圓頭，低跟（約3cm），表面有柔和高光。 |
| 20 | **皮鞋（左）** | 與右鞋相同。 |

### 3.3 女管家 AI 生成提示詞（Idle 待機狀態）

```
Ultra detailed anime-style illustration, faux 3D rendering with cel-shading and soft gradients, highly detailed, professional character art.

A beautiful female butler in her late 20s, standing in a natural elegant pose, 7.5 head proportions, full body shot.

HAIR: Long straight dark brown-to-black hair (#5D4037 to #2C1810 gradient), waist-length, smooth texture with soft highlights on the left side. Short side-swept bangs at forehead (slightly longer on right side), framing the face. Two side strands falling in front of shoulders to mid-chest level. Hair ends gently curling inward.

HAIR ACCESSORY: Bow hair accessory at back-top of head, deep pink/red (#E91E8C), symmetrical bow shape with two wings hanging naturally down. Center pearl/jewel ornament (white sphere ~2cm diameter) with soft highlight reflection.

FACE: Warm fair skin, gentle facial features, large almond-shaped brown eyes (#5D4037) with dark pupils, soft eyelashes at outer corners, natural subtle eyeliner at eye tips, gentle eyebrows (dark brown) softly curved, small delicate nose with soft shadow on right side, warm gentle smile with closed lips in natural pink (#D4879A), soft pink blush on both cheeks (#FFB6C1, 30% transparency).

NECK ACCESSORY: Fine white pearl necklace (#FFFFFF), following neck curve, 5 small pearls (~0.4cm each) hanging in a natural pendant arc at front of neck, each pearl with soft highlight dot.

OUTFIT - Elegant female butler attire:
- Crisp white blouse (#FFFFFF), V-neck opening revealing pearl necklace, stiff collar with slightly open V, 2-3 small buttons at front
- Dark charcoal waistcoat/jacket (#2C3E50), V-neck over white blouse, 3 buttons down center front, shoulder seams fitting naturally, sleeves to elbow
- Deep navy/charcoal A-line skirt (#34495E), knee-length (2-3cm above knee), natural drape with 2-3 subtle front crease lines, fitted waistline emphasizing figure
- Sheer black stockings (#2C1810), thigh to ankle, subtle sheen highlight along leg curves
- Black low-heeled shoes (~3cm heel, #1A1A2E), round-toe or square-toe design, soft highlight reflection on upper surface
- Thin black belt at waist with small metallic buckle on right side
- White etiquette glove on right hand only, wrist band detail
- Left hand bare, relaxed at side
- Small pearl earring visible on left ear (#FFFFFF, ~0.5cm sphere)

LIGHTING: Top-left soft directional light source, right side subtle shadow gradient on face and body, fabric folds with soft shadows and gentle highlights, cel-shading with smooth color transitions, soft depth and volume rendering.

POSE: Standing elegantly with slight weight on right leg, left leg slightly forward, right arm slightly forward with gloved hand relaxed, left arm hanging naturally at side, feet slightly apart in comfortable stance.

STYLING: Clean outline strokes (1px dark), anime cel-shading with soft gradient transitions, realistic fabric draping and wrinkles, soft depth and volume rendering.

Pure transparent background, no ground shadow, no background elements.
```

### 3.4 女管家 AI 生成提示詞（Talking 說話狀態）

> 差異點：嘴巴張開成說話微笑狀，眼睛略放大

```
Ultra detailed anime-style illustration, faux 3D rendering with cel-shading and soft gradients, highly detailed, professional character art.

A beautiful female butler in her late 20s, standing in a natural elegant pose, mouth open in warm talking expression, 7.5 head proportions, full body shot.

[same hair, hair accessory, face base, neck accessory, and outfit descriptions as idle...]

FACE: ...eyes slightly wider and more lively than neutral expression... MOUTH OPEN in a warm talking smile — lips parted to show a glimpse of white teeth and pink inside mouth, dynamic lip shape suggesting speech, natural lip color darker inside mouth, corners of mouth slightly raised, slightly more animated expression.

LIGHTING: Top-left soft directional light source.

[same pose, styling, background as idle...]

Pure transparent background, no ground shadow, no background elements.
```

### 3.5 女管家 AI 生成提示詞（Listening 聆聽狀態）

> 差異點：頭部微傾（約15°向左偏），眼神專注向上

```
Ultra detailed anime-style illustration, faux 3D rendering with cel-shading and soft gradients, highly detailed, professional character art.

A beautiful female butler in her late 20s, head tilted slightly left (~15 degrees), focused and attentive expression, 7.5 head proportions, full body shot.

[same hair, hair accessory, face base, neck accessory, and outfit descriptions as idle...]

FACE: ...brown eyes (#5D4037) looking slightly upward with focused attentive gaze, eyebrows slightly raised suggesting interest and engagement, mouth closed in gentle neutral expression.

LIGHTING: Top-left soft directional light source.

POSE: Standing elegantly, head tilted slightly to the left (~15 degrees).

[same styling, background as idle...]

Pure transparent background, no ground shadow, no background elements.
```

---

## 四、角色圖片檔案命名與規格

### 4.1 所需圖片清單

| # | 檔案名稱 | 角色 | 狀態 | 尺寸 |
|---|----------|------|------|------|
| 1 | `butler-male-idle.png` | 男管家 | 待機 | 1024×1600 |
| 2 | `butler-male-talking.png` | 男管家 | 說話 | 1024×1600 |
| 3 | `butler-male-listening.png` | 男管家 | 聆聽 | 1024×1600 |
| 4 | `butler-female-idle.png` | 女管家 | 待機 | 1024×1600 |
| 5 | `butler-female-talking.png` | 女管家 | 說話 | 1024×1600 |
| 6 | `butler-female-listening.png` | 女管家 | 聆聽 | 1024×1600 |

### 4.2 存放路徑

生成的圖片應存放於：
```
electron/renderer/assets/characters/
├── butler-male-idle.png
├── butler-male-talking.png
├── butler-male-listening.png
├── butler-female-idle.png
├── butler-female-talking.png
└── butler-female-listening.png
```

### 4.3 圖片品質檢查清單

生成後請逐一確認：
- [ ] 背景純透明（無白色/灰色/藍色底板）
- [ ] 人物邊緣無鋸齒或雜色像素
- [ ] 腳底與底部邊緣留有約10%空間（不貼邊）
- [ ] 人物水平居中对齊
- [ ] 服裝顏色與規格書一致（男：深炭灰+白襯衫；女：深炭灰外套+白襯衫）
- [ ] 男管家有上鬍、禮帽、右手套
- [ ] 女管家有長髮、蝴蝶結髮飾、珍珠項鍊
- [ ] 說話狀態嘴巴張開可見內部
- [ ] 聆聽狀態頭部有明顯傾斜
- [ ] 圖片解析度 1024×1600
- [ ] PNG 格式無損

---

## 五、後續擴充（可選，非立即需要）

### 5.1 揮手動作幀

若需要揮手動畫，額外生成以下檔案：
| # | 檔案名稱 | 描述 |
|---|----------|------|
| 7 | `butler-male-waving.png` | 男管家右手舉起揮手（手臂向上約45°） |
| 8 | `butler-female-waving.png` | 女管家右手舉起揮手（手臂向上約45°） |

### 5.2 思考/驚訝表情（未來擴展）

| # | 檔案名稱 | 描述 |
|---|----------|------|
| 9 | `butler-male-thinking.png` | 男管家手指輕觸下巴，若有所思 |
| 10 | `butler-female-thinking.png` | 女管家手指輕觸下巴，若有所思 |
| 11 | `butler-male-surprised.png` | 男管家眼睛微睜，眉毛上揚 |
| 12 | `butler-female-surprised.png` | 女管家眼睛微睜，嘴巴微張 |

---

## 六、使用方式摘要

### 給 AI 圖像生成工具（KIMI K3 PRO）的操作指引：

1. **每張圖片獨立生成** — 一次只生成一個角色一個狀態
2. **使用對應提示詞** — 將規格書中的提示詞完整複製貼上
3. **確認背景透明** — 生成後確認圖片背景完全透明
4. **檢查比例** — 確認人物是真實人體比例（非Q版）
5. **檔案命名** — 按照 4.1 節的命名規則保存
6. **存放路徑** — 存放至 `electron/renderer/assets/characters/`

### 生成順序建議：
1. 男管家 - Idle（優先，基礎角色）
2. 女管家 - Idle（基礎角色）
3. 男管家 - Talking
4. 女管家 - Talking
5. 男管家 - Listening
6. 女管家 - Listening
7. （可選）揮手幀

---

> 本文檔由 PIS 開發團隊編寫，版本 1.0（2026-12-07）
> 任何修改需經產品負責人（小灰大人）確認
