"""
自動處理角色 PNG：
1. 將黑色背景轉為透明
2. 移除左下角「AI生成」水印
使用 Pillow (PIL)
"""

from PIL import Image
import os

dir = r'D:\PIS\electron\renderer\assets\characters'

files = [
    'butler-male-idle.png',
    'butler-male-talking.png',
    'butler-male-listening.png',
    'butler-female-idle.png',
    'butler-female-talking.png',
    'butler-female-listening.png',
]

print('Processing character images...')

for filename in files:
    filepath = os.path.join(dir, filename)
    if not os.path.exists(filepath):
        print(f'  {filename}: NOT FOUND')
        continue
    
    img = Image.open(filepath)
    
    if img.mode != 'RGBA':
        img = img.convert('RGBA')
    
    w, h = img.size
    pixels = img.load()
    
    transparent_count = 0
    for y in range(h):
        for x in range(w):
            r, g, b, a = pixels[x, y]
            
            # Watermark area: bottom-left corner (~8%x~8%)
            in_watermark = x < w * 0.08 and y > h * 0.92
            
            if in_watermark:
                pixels[x, y] = (r, g, b, 0)
                transparent_count += 1
            elif r <= 15 and g <= 15 and b <= 15:
                # Near-black background -> transparent
                pixels[x, y] = (r, g, b, 0)
                transparent_count += 1
    
    img.save(filepath, 'PNG')
    print(f'  {filename}: {transparent_count} pixels made transparent ({w}x{h})')

print('Done!')
