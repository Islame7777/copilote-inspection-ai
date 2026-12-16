"""Convertit NEU-DET (XML Pascal VOC) au format YOLO + découpage train/val stratifié.
Usage :
  python convertir_yolo.py --images data/raw/neu-det/images --annotations data/raw/neu-det/annotations --sortie data/yolo
"""
import argparse, random, shutil
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path
import cv2


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--images", required=True)
    p.add_argument("--annotations", required=True)
    p.add_argument("--sortie", default="data/yolo")
    p.add_argument("--val", type=float, default=0.2)
    p.add_argument("--seed", type=int, default=42)
    a = p.parse_args()

    images = {f.stem: f for f in Path(a.images).rglob("*") if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".bmp")}
    xmls = {x.stem: x for x in Path(a.annotations).rglob("*.xml") if x.stem in images}
    print(f"{len(xmls)} images annotées trouvées")

    classes = sorted({o.find("name").text for x in xmls.values() for o in ET.parse(x).getroot().findall("object")})
    idx = {c: i for i, c in enumerate(classes)}
    print("Classes :", classes)

    # découpage stratifié : on groupe par classe principale (premier objet de l'image)
    groupes = defaultdict(list)
    for stem, x in xmls.items():
        premier = ET.parse(x).getroot().find("object").find("name").text
        groupes[premier].append(stem)
    random.seed(a.seed)
    split = {}
    for c, stems in groupes.items():
        random.shuffle(stems)
        n_val = max(1, int(len(stems) * a.val))
        for i, s in enumerate(sorted(stems, key=lambda _: random.random())):
            split[s] = "val" if i < n_val else "train"

    sortie = Path(a.sortie)
    for part in ("train", "val"):
        (sortie / "images" / part).mkdir(parents=True, exist_ok=True)
        (sortie / "labels" / part).mkdir(parents=True, exist_ok=True)

    compte = defaultdict(int)
    for stem, x in xmls.items():
        img = cv2.imread(str(images[stem]))
        if img is None:
            continue
        h, w = img.shape[:2]
        lignes = []
        for o in ET.parse(x).getroot().findall("object"):
            bb = o.find("bndbox")
            x1, y1, x2, y2 = [float(bb.find(k).text) for k in ("xmin", "ymin", "xmax", "ymax")]
            cx, cy = (x1 + x2) / 2 / w, (y1 + y2) / 2 / h
            bw, bh = (x2 - x1) / w, (y2 - y1) / h
            lignes.append(f"{idx[o.find('name').text]} {cx:.6f} {cy:.6f} {bw:.6f} {bh:.6f}")
        part = split[stem]
        shutil.copy(images[stem], sortie / "images" / part / images[stem].name)
        (sortie / "labels" / part / f"{stem}.txt").write_text("\n".join(lignes))
        compte[part] += 1

    yaml = f"path: {sortie.resolve().as_posix()}\ntrain: images/train\nval: images/val\nnames:\n"
    yaml += "".join(f"  {i}: {c}\n" for i, c in enumerate(classes))
    (sortie / "data.yaml").write_text(yaml)
    print(f"train : {compte['train']} | val : {compte['val']}")
    print(f"Fichier créé : {sortie / 'data.yaml'}")


if __name__ == "__main__":
    main()