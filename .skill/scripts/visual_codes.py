"""Short, reversible visual records. No titles, prompts, paths or image data."""
import base64
import hashlib
import re

FONTS = "hei song kai round hand wawa xingkai weibei".split()
TITLES = "无标题 顶部 中间 左竖 右竖 自由".split()
MOTIFS = "无 动物 植物 人物 文具 自然 建筑 天空 天体 地图 几何 实验 运动 节庆 书本 其他".split()
STYLES = "简洁 水彩 手绘 剪纸 线描 拼贴 扁平 立体 国风 版画 摄影 其他".split()
TEXTURES = "gradient plain grid dots".split()
VISUAL = re.compile(r"z1[a-f0-9]{6}[a-z2-7]{24}")


def link(code):
    return hashlib.blake2s(code.encode(),digest_size=3).hexdigest()


def _index(items, item):
    if item not in items:
        raise SystemExit(f"未知的视觉分类 {item}，可选项：{'、'.join(items)}")
    return items.index(item)


def pack(code, colors, font, title, motif, style, texture, media):
    # Four RGB colors and three bytes of enumerated fields make 24 base32 chars.
    if not all(re.fullmatch(r"#[a-fA-F0-9]{6}", c) for c in colors):
        raise SystemExit("自选配色请使用 #RRGGBB。")
    data = bytes.fromhex("".join(c[1:] for c in colors)) + bytes([
        16*_index(FONTS,font)+_index(TITLES,title),
        16*_index(MOTIFS,motif)+_index(STYLES,style),
        4*_index(TEXTURES,texture)+media])
    return "z1"+link(code)+base64.b32encode(data).decode().lower()


def raw(key):
    return base64.b32decode(key[8:].upper())


def details(key):
    v = raw(key)
    rgb = " ".join("#"+v[i:i+3].hex().upper() for i in range(0,12,3))
    try:
        tags = [FONTS[v[12]//16], TITLES[v[12]%16], MOTIFS[v[13]//16],
                STYLES[v[13]%16], TEXTURES[v[14]//4],
                ("无附图","背景图","透明装饰","背景和装饰")[v[14]%4]]
    except IndexError:
        raise SystemExit("视觉记录版本不兼容，请更新 Skill。")
    return rgb+" · "+" / ".join(tags)


def check_colors(existing, additions):
    # The actual dominant colors of the generated background may differ from the brief.
    def backgrounds(values):
        return [bytes.fromhex(v[9:]) for v in values if re.fullmatch(r"y1[a-f0-9]{6}b(?:[a-f0-9]{6}){1,2}",v)]
    prior = backgrounds(existing)
    history = prior.copy()
    for colors in backgrounds(additions):
        if any(len(colors)==len(prev) and max(abs(a-b) for a,b in zip(prev,colors))<=12 for prev in prior):
            raise SystemExit("实际生成的背景配色与旧稿过近，请保留其他内容，只调整该背景。")
        prior.append(colors)
    # Compare color roles including near-identical tints, independent of the layout ID.
    past = [r for r in existing if VISUAL.fullmatch(r)]
    for current in sorted(r for r in additions if VISUAL.fullmatch(r)):
        a = raw(current)[:12]
        # Old generated backgrounds can diverge from their planned colors.
        # Catch a newly proposed pair matching those samples even before generation.
        for sampled in history:
            if len(sampled)==3:
                sampled = sampled*2
            if any(max(abs(x-y) for x,y in zip(a[:6],b)) <= 5
                   for b in (sampled, sampled[3:]+sampled[:3])):
                raise SystemExit("拟用底色与此前生图的实际背景配色过近，请先调整。")
        for previous in past:
            b = raw(previous)[:12]
            if max(abs(x-y) for x,y in zip(a,b)) <= 12:
                raise SystemExit("配色与已用或同批方案相同或过近，请先重选色组。需避开："+details(previous))
        past.append(current)
