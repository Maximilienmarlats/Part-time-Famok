def test_administration_assets_and_home(famoco):
    response = famoco.get('/')
    assert response.status_code == 200
    assert response.url.path == '/admin/'
    assert 'Administration' in response.text
    for name in ('styles.css', 'app.js', 'data.js', 'demo.js', 'favicon.svg'):
        assert famoco.get('/admin/' + name).status_code == 200
    assert famoco.get('/admin/../famoco_api/main.py').status_code == 404
