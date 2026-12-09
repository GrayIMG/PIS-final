/**
 * PIS 桌面玩偶 — PNG 角色渲染模組
 *
 * 單一角色資料來源：男女管家各 16 種姿勢，直接做 Pose to Pose 切換。
 * 圖片保持原始素材不變；缺少或尚未載入的圖片不偽裝成已成功繪製。
 */

'use strict';

(function () {
  var POSE_NAMES = [
    'idle', 'talking', 'listening', 'thinking', 'happy', 'surprised',
    'alert', 'concerned', 'greeting', 'bowing', 'serving', 'presenting',
    'sleepy', 'working', 'wink', 'apologetic',
  ];

  function buildExpressions(roleId) {
    var expressions = {};
    POSE_NAMES.forEach(function (pose) {
      expressions[pose] = roleId + '-' + pose + '.png';
    });
    return expressions;
  }

  /** 角色定義與實際圖片映射。 */
  var ROLE_DEFS = {
    'butler-male': {
      roleId: 'butler-male',
      roleName: '男管家',
      roleDesc: '莊重可靠的男管家',
      expressions: buildExpressions('butler-male'),
    },
    'butler-female': {
      roleId: 'butler-female',
      roleName: '女管家',
      roleDesc: '溫柔優雅的女管家',
      expressions: buildExpressions('butler-female'),
    },
  };

  /** 相容舊狀態名稱；真正的 16 種姿勢不再降回 idle。 */
  function getExpressionKey(expr) {
    if (expr === 'speaking') return 'talking';
    if (expr === 'waving') return 'greeting';
    return POSE_NAMES.indexOf(expr) !== -1 ? expr : 'idle';
  }

  /** 圖片物件映射：{ 角色ID: { 姿勢: Image 物件 } }。 */
  var images = {};

  /**
   * 載入全部角色圖片，並回報每一張的真實載入結果。
   * 個別失敗會保留在結果中，不會中斷其他角色圖片載入。
   */
  function loadImages(baseDir) {
    baseDir = baseDir || './assets/characters/';
    var tasks = [];
    Object.keys(ROLE_DEFS).forEach(function (roleId) {
      var role = ROLE_DEFS[roleId];
      images[roleId] = {};
      Object.keys(role.expressions).forEach(function (expr) {
        var img = new Image();
        images[roleId][expr] = img;
        tasks.push(new Promise(function (resolve) {
          img.onload = function () {
            resolve({ roleId: roleId, expression: expr, ok: true });
          };
          img.onerror = function () {
            resolve({
              roleId: roleId,
              expression: expr,
              ok: false,
              src: baseDir + role.expressions[expr],
            });
          };
          img.src = baseDir + role.expressions[expr];
        }));
      });
    });
    return Promise.all(tasks);
  }

  /** 將目前姿勢的 PNG 繪製到 Canvas。 */
  function draw(ctx, roleId, expression, scale) {
    scale = typeof scale === 'number' ? scale : 1;
    var exprKey = getExpressionKey(expression);
    var img = images[roleId] && images[roleId][exprKey];

    ctx.clearRect(0, 0, ctx.canvas.width, ctx.canvas.height);
    if (!img || !img.naturalWidth) return;

    var w = ctx.canvas.width * scale;
    var h = ctx.canvas.height * scale;
    ctx.drawImage(img, 0, 0, w, h);
  }

  /** Doll 與外部呼叫共用同一份角色定義，避免 role.draw 介面落空。 */
  Object.keys(ROLE_DEFS).forEach(function (roleId) {
    ROLE_DEFS[roleId].draw = function (ctx, expression, scale) {
      draw(ctx, roleId, expression, scale);
    };
  });

  /** 檢查是否所有圖片已載入。 */
  function areImagesLoaded() {
    for (var roleId in images) {
      for (var expr in images[roleId]) {
        if (!images[roleId][expr].complete || images[roleId][expr].naturalWidth === 0) {
          return false;
        }
      }
    }
    return true;
  }

  if (typeof window !== 'undefined') {
    window.butlerCanvas = {
      roles: ROLE_DEFS,
      poseNames: POSE_NAMES.slice(),
      draw: draw,
      loadImages: loadImages,
      areImagesLoaded: areImagesLoaded,
      getExpressionKey: getExpressionKey,
    };
  }
})();
