"""Offline webfont preparation. Requires fonttools[woff]; not a deployment step.

Source: Adobe Source Han Sans release/Variable/WOFF2/TTF/SourceHanSansSC-VF.ttf.woff2
Usage: python scripts/build_font_subsets.py /path/to/official-font.woff2
Pass --auth-only to build only the small font used on the sign-in screen.
The modified subsets use the internal family CW Diary Sans under the SIL OFL.
"""
import concurrent.futures
import hashlib
import json
from pathlib import Path
import sys

from fontTools import subset
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / 'static/fonts/source-han-sans'


def ranges(points):
    groups = []
    for point in sorted(points):
        if groups and point == groups[-1][1] + 1:
            groups[-1][1] = point
        else:
            groups.append([point, point])
    return ','.join(f'U+{a:X}' + (f'-{b:X}' if b != a else '') for a, b in groups)


def build(job):
    source, label, points = job
    output = DEST / f'{label}.woff2'
    if output.exists():
        existing = TTFont(output)
        matches = set(existing.getBestCmap()) == set(points)
        existing.close()
        if matches:
            return {'file': output.name, 'unicode_range': ranges(points), 'bytes': output.stat().st_size}
    font = TTFont(source)
    options = subset.Options()
    options.flavor = 'woff2'
    options.layout_features = ['locl', 'ccmp', 'kern', 'liga', 'vert', 'vrt2']
    options.name_IDs = ['*']
    subsetter = subset.Subsetter(options=options)
    subsetter.populate(unicodes=points); subsetter.subset(font)
    for record in font['name'].names:
        if record.nameID in (1, 4, 6, 16, 25):
            name = 'CWDiarySans' if record.nameID in (6, 25) else 'CW Diary Sans'
            record.string = name.encode(record.getEncoding(), errors='replace')
    font.flavor = 'woff2'
    font.save(output); font.close()
    return {'file': output.name, 'unicode_range': ranges(points), 'bytes': output.stat().st_size}


def main(source):
    font = TTFont(source); supported = set(font.getBestCmap()); font.close()
    text = ''.join(p.read_text() for folder, pattern in [('templates', '*.html'), ('static/js', '*.js'), ('data', '*.json')]
                   for p in (ROOT / folder).glob(pattern))
    common = ({ord(c) for c in text} | set(range(0x20, 0x250))) & supported
    rest = sorted(supported - common)
    jobs = [(source, 'ui', sorted(common))] + [(source, f'text-{i//1024:02}', rest[i:i+1024]) for i in range(0, len(rest), 1024)]
    DEST.mkdir(parents=True, exist_ok=True)
    with concurrent.futures.ProcessPoolExecutor(max_workers=3) as workers:
        parts = list(workers.map(build, jobs))
    css = '\n'.join('@font-face{font-family:"CW Diary Sans";font-style:normal;font-weight:100 900;font-display:swap;src:url("../fonts/source-han-sans/'+part['file']+'") format("woff2");unicode-range:'+part['unicode_range']+'}' for part in parts)
    css += '\n:root{--ui-font:"CW Diary Sans","Source Han Sans SC","Noto Sans CJK SC","PingFang SC","Microsoft YaHei",sans-serif;--sans:var(--ui-font);--serif:var(--ui-font);font-family:var(--ui-font)}\nbody,button,input,select,textarea,h1,h2,h3,h4,h5,h6{font-family:var(--ui-font)}\n'
    (ROOT/'static/css/fonts.css').write_text(css)
    (DEST/'manifest.json').write_text(json.dumps({'source':'https://github.com/adobe-fonts/source-han-sans/tree/release', 'source_sha256':hashlib.sha256(Path(source).read_bytes()).hexdigest(), 'parts':parts}, indent=2))
    print('Prepared',len(parts),'subsets;',sum(p['bytes'] for p in parts),'bytes total; UI:',parts[0]['bytes'],'bytes',flush=True)


def build_auth(source):
    from opencc import OpenCC

    html = (ROOT/'templates/index.html').read_text()
    auth = html.split('<dialog id="auth-dialog">', 1)[1].split('</dialog>', 1)[0]
    auth += (
        '拥有自己的小角落已有账号？登录注册关闭'
        '网络好像断了，请稍后再试确认密码不一致'
        '用户名或密码不正确密码须为8至128位用户名至少3位，密码至少8位'
        '这个用户名已经有人使用了尝试次数较多，请15分钟后再试'
        '页面已过期，请刷新后重试云端数据库尚未配置，请联系管理者。'
    )
    variants = auth + OpenCC('s2hk').convert(auth) + OpenCC('s2twp').convert(auth)
    variants += '登入登出帳戶使用者用戶名稱儲存繁體臺灣暱稱'
    with TTFont(source) as font:
        points = sorted((set(range(0x20, 0x7f)) | {ord(c) for c in variants}) & set(font.getBestCmap()))
    DEST.mkdir(parents=True, exist_ok=True)
    print(build((source, 'auth', points))['bytes'], 'bytes in the sign-in font')


if __name__ == '__main__':
    (build_auth if '--auth-only' in sys.argv[2:] else main)(sys.argv[1])
