import hashlib
import re
from pathlib import Path

from app import create_app


def test_frontend_uses_content_versions_and_revalidates_page(tmp_path):
    app = create_app({'TESTING': True, 'SECRET_KEY': 'test-assets',
                      'DATABASE': str(tmp_path / 'assets.sqlite3'),
                      'TURSO_DATABASE_URL': '', 'TURSO_AUTH_TOKEN': ''})
    client = app.test_client()
    def assets(response):
        assert response.headers['Cache-Control'] == 'no-store'
        urls = re.findall(r'(?:src|href|data-opencc)="(/static/[^"?]+)\?v=([a-f0-9]+)"', response.text)
        for path, version in urls:
            content = (Path(app.static_folder) / path.removeprefix('/static/')).read_bytes()
            assert version == hashlib.sha256(content).hexdigest()[:16]
            assert client.get(path + '?v=' + version).data == content
        return {path for path, _ in urls}

    anonymous = client.get('/')
    guest_assets = assets(anonymous)
    assert guest_assets == {'/static/css/app.css', '/static/css/peach-theme.css', '/static/js/i18n.js',
                            '/static/js/app.js', '/static/vendor/opencc-cn2t.js'}
    assert '<script defer src="/static/vendor/opencc' not in anonymous.text
    assert 'id="auth-password-hint"' in anonymous.text
    assert 'hero.webp' not in anonymous.text and 'id="games-view"' not in anonymous.text
    csrf = re.search(r'data-csrf="([a-f0-9]+)"', anonymous.text).group(1)
    # The guest form can register without a separate session request.
    register = client.post('/api/register', headers={'X-CSRF-Token': csrf},
                           json={'username':'asset-check','password':'password123'})
    assert register.status_code == 201
    authenticated = client.get('/')
    assert {'/static/js/games.js', '/static/js/relaxation-player.js', '/static/css/fonts.css',
            '/static/images/hero.webp'} <= assets(authenticated)
    assert 'width="1536" height="1024" loading="lazy"' in authenticated.text
    assert (Path(app.static_folder)/'images/hero.webp').stat().st_size < 200_000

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
