import hashlib
import re
from pathlib import Path

from app import create_app


def test_frontend_uses_content_versions_and_revalidates_page(tmp_path):
    app = create_app({'TESTING': True, 'SECRET_KEY': 'test-assets',
                      'DATABASE': str(tmp_path / 'assets.sqlite3'),
                      'TURSO_DATABASE_URL': '', 'TURSO_AUTH_TOKEN': ''})
    client = app.test_client()
    response = client.get('/')
    assert response.headers['Cache-Control'] == 'no-store'
    assets = re.findall(r'(?:src|href)="(/static/(?:js|css|vendor)/[^"?]+)\?v=([a-f0-9]+)"', response.text)
    assert len(assets) == 19
    for path, version in assets:
        content = (Path(app.static_folder) / path.removeprefix('/static/')).read_bytes()
        assert version == hashlib.sha256(content).hexdigest()[:16]
        assert client.get(path + '?v=' + version).data == content

    # Same-size files and equal timestamps must still get different URLs.
    alternate = tmp_path / 'static'
    (alternate / 'js').mkdir(parents=True)
    script = alternate / 'js' / 'app.js'
    app.static_folder = str(alternate)
    with app.test_request_context():
        script.write_bytes(b'old')
        before = app.jinja_env.globals['asset_url']('js/app.js')
        script.write_bytes(b'new')
        after = app.jinja_env.globals['asset_url']('js/app.js')
    assert before != after
