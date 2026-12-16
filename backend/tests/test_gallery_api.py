from PIL import Image

from app import main


def test_gallery_ne_liste_que_les_images_des_sources_autorisees(client, monkeypatch, tmp_path):
    root = tmp_path / "mvtec-ad"
    image_path = root / "metal_nut" / "test" / "crack" / "000.png"
    image_path.parent.mkdir(parents=True)
    Image.new("RGB", (640, 480), "white").save(image_path)
    monkeypatch.setattr(main, "_gallery_roots", lambda: [("MVTec AD", root.resolve())])
    result = client.get("/gallery?dataset=MVTec%20AD&limit=10").json()
    assert result["count"] == 1
    item = result["items"][0]
    assert item["name"] == "000.png"
    assert item["category"] == "metal_nut"
    assert item["image_type"] == "test/crack"
    assert item["provenance"] == "demo_dataset"
    thumbnail = client.get("/gallery/thumbnail", params={"path": item["path"]})
    assert thumbnail.status_code == 200
    assert thumbnail.headers["content-type"] == "image/jpeg"
    assert thumbnail.content[:2] == b"\xff\xd8"


def test_gallery_refuse_les_chemins_hors_dataset(client, monkeypatch, tmp_path):
    root = tmp_path / "allowed"
    root.mkdir()
    monkeypatch.setattr(main, "_gallery_roots", lambda: [("Dataset", root.resolve())])
    response = client.get("/gallery/thumbnail", params={"path": "../../secret.png"})
    assert response.status_code == 404
