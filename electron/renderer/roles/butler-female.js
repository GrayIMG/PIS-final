/**
 * PIS 桌面玩偶 — 女管家角色模組
 *
 * 模組化角色架構：每個角色匯出 renderSVG() 函數，
 * 支援基本表情狀態（idle, talking, listening, thinking）。
 *
 * 擴充方式：新增 butler-xxx.js，匯出 renderSVG，在 roles/index.js 註冊。
 */

'use strict';

(function () {
  const ROLE_ID = 'butler-female';
  const ROLE_NAME = '女管家';
  const ROLE_DESC = '溫柔優雅的女管家';

  /**
   * 生成女管家的 SVG 圖像
   *
   * @param {string} expression - 表情狀態：'idle', 'talking', 'listening', 'thinking', 'waving'
   * @returns {string} SVG 字符串
   */
  function renderSVG(expression) {
  expression = expression || 'idle';

  // 嘴巴形狀
  let mouthPath = 'M 90 140 Q 100 150 110 140';
  let mouthOpen = '';

  if (expression === 'talking') {
    mouthPath = 'M 93 138 Q 100 152 107 138';
    mouthOpen = 'M 95 140 Q 100 147 105 140 Z';
  } else if (expression === 'waving') {
    mouthPath = 'M 88 138 Q 100 155 112 138';
  }

  return `<svg viewBox="0 0 200 280" xmlns="http://www.w3.org/2000/svg">
    <!-- 背景光暈 -->
    <defs>
      <radialGradient id="glow-female" cx="50%" cy="40%" r="50%">
        <stop offset="0%" style="stop-color:rgba(233,30,140,0.08);stop-opacity:1"/>
        <stop offset="100%" style="stop-color:rgba(233,30,140,0);stop-opacity:1"/>
      </radialGradient>
      <filter id="shadow-female">
        <feDropShadow dx="0" dy="4" stdDeviation="6" flood-color="rgba(0,0,0,0.3)"/>
      </filter>
    </defs>

    <!-- 背景圓 -->
    <ellipse cx="100" cy="140" rx="90" ry="130" fill="url(#glow-female)"/>

    <g filter="url(#shadow-female)">
      <!-- 身體/連身裙 -->
      <path d="M 75 165 Q 60 220 55 275 L 145 275 Q 140 220 125 165 Q 115 155 100 155 Q 85 155 75 165 Z" fill="#E91E8C"/>
      <!-- 裙皺褶 -->
      <path d="M 80 180 Q 75 230 70 275" stroke="#C2185B" stroke-width="1" fill="none"/>
      <path d="M 120 180 Q 125 230 130 275" stroke="#C2185B" stroke-width="1" fill="none"/>
      <path d="M 100 165 L 100 275" stroke="#C2185B" stroke-width="0.5" fill="none" opacity="0.3"/>
      <!-- 領結/蝴蝶結 -->
      <path d="M 90 158 L 100 165 L 110 158" fill="#FFF" stroke="#E91E8C" stroke-width="1"/>
      <circle cx="100" cy="162" r="3" fill="#E91E8C"/>

      <!-- 左手臂 -->
      <ellipse cx="52" cy="200" rx="10" ry="28" fill="#FDDCB5" stroke="#E8CDA8" stroke-width="0.5" transform="rotate(5, 52, 200)"/>
      <!-- 袖子 -->
      <path d="M 42 185 Q 52 178 62 185 L 60 205 Q 52 210 44 205 Z" fill="white" stroke="#E91E8C" stroke-width="1"/>

      <!-- 右手臂（揮手時動畫） -->
      <g class="arm-wave" style="transform-origin: 100px 130px;">
        <ellipse cx="105" cy="125" rx="12" ry="6" fill="#FDDCB5" stroke="#E8CDA8" stroke-width="0.5"/>
        <path d="M 96 100 Q 100 90 106 100 L 104 130 Q 100 135 96 130 Z" fill="white" stroke="#E91E8C" stroke-width="1"/>
        <circle cx="105" cy="95" r="6" fill="#FDDCB5" stroke="#E8CDA8" stroke-width="0.5"/>
      </g>

      <!-- 頭髮（後方） -->
      <ellipse cx="100" cy="95" rx="48" ry="40" fill="#5D4037"/>

      <!-- 髮飾/蝴蝶結帽子 -->
      <ellipse cx="100" cy="62" rx="35" ry="6" fill="#E91E8C"/>
      <ellipse cx="100" cy="56" rx="25" ry="10" fill="#E91E8C"/>
      <circle cx="100" cy="55" r="6" fill="#FF4081"/>
      <circle cx="100" cy="55" r="2" fill="#FFF"/>

      <!-- 頭髮（前方劉海） -->
      <path d="M 60 95 Q 65 70 85 75 Q 100 68 115 75 Q 135 70 140 95 Q 130 80 115 82 Q 100 78 85 82 Q 70 80 60 95 Z" fill="#5D4037"/>

      <!-- 長髮 -->
      <path d="M 58 95 Q 55 130 58 170" stroke="#5D4037" stroke-width="12" fill="none" stroke-linecap="round"/>
      <path d="M 142 95 Q 145 130 142 170" stroke="#5D4037" stroke-width="12" fill="none" stroke-linecap="round"/>

      <!-- 珍珠項鍊 -->
      <path d="M 82 155 Q 90 162 100 164 Q 110 162 118 155" fill="none" stroke="#FFF" stroke-width="2"/>
      <circle cx="88" cy="158" r="2" fill="white" opacity="0.9"/>
      <circle cx="95" cy="161" r="2" fill="white" opacity="0.9"/>
      <circle cx="100" cy="162" r="2.5" fill="white"/>
      <circle cx="105" cy="161" r="2" fill="white" opacity="0.9"/>
      <circle cx="112" cy="158" r="2" fill="white" opacity="0.9"/>

      <!-- 眼睛 -->
      <g class="eyes">
        <g class="eye-lid">
          <ellipse cx="84" cy="108" rx="8" ry="8" fill="white"/>
          <circle cx="84" cy="108" r="5" fill="#5D4037"/>
          <circle cx="85" cy="106" r="2" fill="white"/>
          <!-- 睫毛 -->
          <path d="M 76 103 Q 74 100 72 99" stroke="#5D4037" stroke-width="1.5" fill="none" stroke-linecap="round"/>
          <path d="M 77 106 Q 74 104 72 103" stroke="#5D4037" stroke-width="1.5" fill="none" stroke-linecap="round"/>
        </g>
        <g class="eye-lid">
          <ellipse cx="116" cy="108" rx="8" ry="8" fill="white"/>
          <circle cx="116" cy="108" r="5" fill="#5D4037"/>
          <circle cx="117" cy="106" r="2" fill="white"/>
          <!-- 睫毛 -->
          <path d="M 124 103 Q 126 100 128 99" stroke="#5D4037" stroke-width="1.5" fill="none" stroke-linecap="round"/>
          <path d="M 123 106 Q 126 104 128 103" stroke="#5D4037" stroke-width="1.5" fill="none" stroke-linecap="round"/>
        </g>
      </g>

      <!-- 眉毛 -->
      <path d="M 75 97 Q 84 93 92 96" fill="none" stroke="#5D4037" stroke-width="2" stroke-linecap="round"/>
      <path d="M 108 96 Q 116 93 125 97" fill="none" stroke="#5D4037" stroke-width="2" stroke-linecap="round"/>

      <!-- 嘴巴 -->
      <g>
        <path d="${mouthPath}" fill="none" stroke="#C62828" stroke-width="2.5" stroke-linecap="round"/>
        ${mouthOpen ? `<path d="${mouthOpen}" fill="#C62828" opacity="0.6"/>` : ''}
      </g>

      <!-- 腮紅 -->
      <ellipse cx="74" cy="125" rx="10" ry="5" fill="#FFB6C1" opacity="0.35"/>
      <ellipse cx="126" cy="125" rx="10" ry="5" fill="#FFB6C1" opacity="0.35"/>
    </g>
  </svg>`;
  }

  /**
   * 角色 ID
   */
  const roleId = ROLE_ID;

  /**
   * 角色名稱
   */
  const roleName = ROLE_NAME;

  /**
   * 角色描述
   */
  const roleDesc = ROLE_DESC;

  // 暴露到全域
  if (typeof window !== 'undefined') {
    window.butlerFemale = {
      roleId,
      roleName,
      roleDesc,
      renderSVG,
    };
  }
})();
