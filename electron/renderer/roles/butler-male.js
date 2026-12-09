/**
 * PIS 桌面玩偶 — 男管家角色模組
 *
 * 模組化角色架構：每個角色匯出 renderSVG() 函數，
 * 支援基本表情狀態（idle, talking, listening, thinking）。
 *
 * 擴充方式：新增 butler-xxx.js，匯出 renderSVG，在 roles/index.js 註冊。
 */

'use strict';

(function () {
  const ROLE_ID = 'butler-male';
  const ROLE_NAME = '男管家';
  const ROLE_DESC = '莊重可靠的男管家';

  /**
   * 生成男管家的 SVG 圖像
   *
   * @param {string} expression - 表情狀態：'idle', 'talking', 'listening', 'thinking', 'waving'
   * @returns {string} SVG 字符串
   */
  function renderSVG(expression) {
  expression = expression || 'idle';

  // 眼睛狀態
  let eyeLeft = 'eye-normal-left';
  let eyeRight = 'eye-normal-right';
  let mouthShape = 'mouth-normal';

  if (expression === 'talking') {
    mouthShape = 'mouth-talking';
  } else if (expression === 'listening') {
    eyeLeft = 'eye-listen-left';
    eyeRight = 'eye-listen-right';
  } else if (expression === 'thinking') {
    eyeLeft = 'eye-think-left';
    eyeRight = 'eye-think-right';
  } else if (expression === 'waving') {
    eyeLeft = 'eye-happy-left';
    eyeRight = 'eye-happy-right';
  }

  // 揮手的手臂
  const armWave = expression === 'waving'
    ? `<g class="arm-wave" style="transform-origin: 100px 130px;">
        <ellipse cx="105" cy="125" rx="12" ry="6" fill="#2C3E50" stroke="#2C3E50" stroke-width="1"/>
        <rect x="96" y="100" width="18" height="30" rx="8" fill="#2C3E50"/>
        <circle cx="105" cy="95" r="6" fill="#FDDCB5"/>
       </g>`
    : `<ellipse cx="96" cy="135" rx="10" ry="5" fill="#2C3E50"/>`;

  return `<svg viewBox="0 0 200 280" xmlns="http://www.w3.org/2000/svg">
    <!-- 背景光暈 -->
    <defs>
      <radialGradient id="glow-male" cx="50%" cy="40%" r="50%">
        <stop offset="0%" style="stop-color:rgba(74,144,217,0.08);stop-opacity:1"/>
        <stop offset="100%" style="stop-color:rgba(74,144,217,0);stop-opacity:1"/>
      </radialGradient>
      <filter id="shadow-male">
        <feDropShadow dx="0" dy="4" stdDeviation="6" flood-color="rgba(0,0,0,0.3)"/>
      </filter>
    </defs>

    <!-- 背景圓 -->
    <ellipse cx="100" cy="140" rx="90" ry="130" fill="url(#glow-male)"/>

    <g filter="url(#shadow-male)">
      <!-- 身體/西裝 -->
      <ellipse cx="100" cy="210" rx="45" ry="65" fill="#2C3E50"/>
      <path d="M 85 165 L 100 200 L 115 165" fill="#ECF0F1" stroke="#BDC3C7" stroke-width="1"/>
      <!-- 領結 -->
      <polygon points="95,175 105,175 100,180" fill="#E74C3C"/>
      <!-- 白色襯衫領 -->
      <path d="M 88 165 L 95 178 L 100 172 L 105 178 L 112 165" fill="#ECF0F1" stroke="#BDC3C7" stroke-width="0.5"/>

      <!-- 左手臂 -->
      <ellipse cx="55" cy="195" rx="10" ry="25" fill="#2C3E50" transform="rotate(10, 55, 195)"/>

      <!-- 右手臂（揮手時動畫） -->
      ${armWave}

      <!-- 頭部 -->
      <ellipse cx="100" cy="115" rx="42" ry="48" fill="#FDDCB5"/>

      <!-- 頭髮（後方） -->
      <ellipse cx="100" cy="90" rx="44" ry="30" fill="#2C3E50"/>

      <!-- 帽子 -->
      <ellipse cx="100" cy="70" rx="48" ry="8" fill="#1A252F"/>
      <rect x="62" y="30" width="76" height="40" rx="6" ry="6" fill="#1A252F"/>
      <rect x="62" y="60" width="76" height="8" fill="#1A252F"/>
      <rect x="62" y="58" width="76" height="3" fill="#4A90D9"/>

      <!-- 眉毛 -->
      <line x1="80" y1="100" x2="92" y2="97" stroke="#2C3E50" stroke-width="2.5" stroke-linecap="round"/>
      <line x1="108" y1="97" x2="120" y2="100" stroke="#2C3E50" stroke-width="2.5" stroke-linecap="round"/>

      <!-- 眼睛 -->
      <g class="eyes">
        <g class="eye-lid ${eyeLeft}">
          <ellipse cx="86" cy="110" rx="7" ry="7" fill="white"/>
          <circle cx="86" cy="110" r="4" fill="#2C3E50"/>
          <circle cx="87" cy="109" r="1.5" fill="white"/>
        </g>
        <g class="eye-lid ${eyeRight}">
          <ellipse cx="114" cy="110" rx="7" ry="7" fill="white"/>
          <circle cx="114" cy="110" r="4" fill="#2C3E50"/>
          <circle cx="115" cy="109" r="1.5" fill="white"/>
        </g>
      </g>

      <!-- 鬍子 -->
      <path d="M 88 130 Q 100 145 112 130" fill="none" stroke="#2C3E50" stroke-width="2" stroke-linecap="round"/>
      <path d="M 85 132 Q 100 148 115 132" fill="none" stroke="#2C3E50" stroke-width="1.5" stroke-linecap="round" opacity="0.5"/>

      <!-- 嘴巴 -->
      <g class="${mouthShape}">
        <path d="M 92 135 Q 100 142 108 135" fill="none" stroke="#2C3E50" stroke-width="2" stroke-linecap="round"/>
      </g>

      <!-- 腮紅 -->
      <ellipse cx="78" cy="125" rx="8" ry="4" fill="#FFB6C1" opacity="0.3"/>
      <ellipse cx="122" cy="125" rx="8" ry="4" fill="#FFB6C1" opacity="0.3"/>
    </g>
  </svg>`;
}

/**
 * 角色 ID
 */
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
    window.butlerMale = {
      roleId,
      roleName,
      roleDesc,
      renderSVG,
    };
  }
})();
