async def test_widget_js_is_served(client):
    response = await client.get("/static/widget.js")
    assert response.status_code == 200
    assert "createWidget" in response.text


async def test_admin_panel_is_served(client):
    response = await client.get("/static/admin/index.html")
    assert response.status_code == 200
    assert "Zelo" in response.text
