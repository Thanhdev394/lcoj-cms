#!/usr/bin/env python3
"""Apply reversible LCOJ branding to the CMS 1.6 ranking page."""
import argparse
import html
import json
from pathlib import Path
import struct
import zlib

START = '<!-- LCOJ BRAND START -->'
END = '<!-- LCOJ BRAND END -->'


def default_png():
    width, height = 200, 160
    raw = b''.join(b'\x00' + b''.join(
        bytes((30, 97, 153)) if (x - 100) ** 2 + (y - 80) ** 2 < 56 ** 2
        else bytes((245, 248, 252)) for x in range(width)) for y in range(height))
    def chunk(name, data):
        return struct.pack('>I', len(data)) + name + data + struct.pack('>I', zlib.crc32(name + data) & 0xffffffff)
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b'')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--logo', type=Path)
    p.add_argument('--title', required=True)
    p.add_argument('--top-k', type=int, required=True)
    p.add_argument('--rws-data-dir', type=Path, default=Path('/opt/cms-run/rws-data'))
    p.add_argument('--cms-dir', type=Path, default=Path('/opt/cms'))
    args = p.parse_args()
    if args.top_k < 0:
        p.error('--top-k must be nonnegative')
    page_path = args.cms_dir / 'cmsranking/static/Ranking.html'
    page = page_path.read_text(encoding='utf-8')
    if START in page:
        if page.count(START) != 1 or page.count(END) != 1:
            raise ValueError('Invalid existing branding markers')
        start = page.index(START)
        end = page.index(END, start) + len(END)
        page = page[:start] + page[end:]
    if page.count('</head>') != 1:
        raise ValueError('Unexpected Ranking.html')
    if args.logo:
        from PIL import Image
        with Image.open(args.logo) as image:
            image = image.convert('RGBA')
            image.thumbnail((200, 160))
            canvas = Image.new('RGBA', (200, 160), (255, 255, 255, 0))
            canvas.paste(image, ((200 - image.width) // 2, (160 - image.height) // 2), image)
            args.rws_data_dir.mkdir(parents=True, exist_ok=True)
            canvas.save(args.rws_data_dir / 'logo.png', format='PNG')
    else:
        args.rws_data_dir.mkdir(parents=True, exist_ok=True)
        (args.rws_data_dir / 'logo.png').write_bytes(default_png())
    # JSON string is escaped for both Javascript and the enclosing HTML script.
    title = json.dumps(args.title, ensure_ascii=True).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')
    block = '''%s
<style>#LogoPanel img { max-height:48px; width:auto; object-fit:contain; }
#Scoreboard_body tr.lcoj-top { background-color:#e0f4e5; }
#Scoreboard_body tr.lcoj-boundary { border-bottom:3px solid #16833c; }</style>
<script>
(function () {
  const title = %s, k = %d;
  function update() {
    document.title = title;
    document.querySelectorAll('#Scoreboard_body tr.user').forEach(function(row) {
      const cell = row.querySelector('td.rank');
      const rank = cell ? Number.parseInt(cell.textContent, 10) : NaN;
      row.classList.toggle('lcoj-top', k > 0 && rank > 0 && rank <= k);
      row.classList.remove('lcoj-boundary');
    });
    const rows = Array.from(document.querySelectorAll('#Scoreboard_body tr.lcoj-top'));
    if (rows.length) rows[rows.length - 1].classList.add('lcoj-boundary');
  }
  window.addEventListener('load', function () { update(); setInterval(update, 1000); });
})();
</script>
%s''' % (START, title, args.top_k, END)
    page_path.write_text(page.replace('</head>', block + '\n</head>'), encoding='utf-8')


if __name__ == '__main__':
    main()
