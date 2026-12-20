<!-- Transkill 應用根組件（2026-11-30 M0-4；2026-12-19 M18 全站遊戲主題：夜色底、金色主按鈕，顏色一律用下面的變量） -->
<script setup>
import { onLaunch } from '@dcloudio/uni-app'
onLaunch(() => {})
</script>

<style>
:root, page {
  --bg: #0b1226; --panel: #17203a; --sunk: #0f1830; --tint: #22305a; --line: #2f3c62; --off: #3a4768;
  --text: #eef2fb; --mut: #a9b5cd; --link: #8cc2ff; --gold: #ffd166; --gold-edge: #c98f1f; --gold-soft: #3a3222; --ink: #1a1f26;
  --ok: #6fe3a0; --ok-soft: #17402f; --bad: #ff9b8f;
}
page {
  background-color: var(--bg);
  color: var(--text);
  font-family: -apple-system, BlinkMacSystemFont, 'PingFang SC', 'Microsoft YaHei', sans-serif;
}
/* 遊戲按鈕：厚底邊，按下時壓低 */
.g-btn { min-height: 52px; padding: 6px 18px; border-radius: 16px; background: var(--gold); color: var(--ink); font-size: 17px; font-weight: 800; display: flex; align-items: center; justify-content: center; text-align: center; box-sizing: border-box; box-shadow: 0 4px 0 var(--gold-edge); }
.g-btn:active { transform: translateY(3px); box-shadow: 0 1px 0 var(--gold-edge); }
.g-btn.off { background: var(--off); color: var(--mut); box-shadow: none; }
.g-btn.line { background: transparent; color: var(--gold); border: 2px solid var(--gold); box-shadow: none; }
.g-ic { border-radius: 50%; flex-shrink: 0; display: block; }
uni-tabbar .uni-tabbar { border-top: 1px solid var(--line); }
/* 桌面寬屏：內容限寬居中 */
@media (min-width: 700px) { .g-wide > * { max-width: 620px; margin-left: auto !important; margin-right: auto !important; box-sizing: border-box; } }
</style>
