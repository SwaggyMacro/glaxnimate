# SPDX-FileCopyrightText: 2019-2023 Mattia Basaglia <dev@dragon.best>
# SPDX-License-Identifier: GPL-3.0-or-later
import io
import re
import os
import json
import string
import base64
import zipfile
import urllib.request
from PIL import Image
from glaxnimate.io import ImportExport

import glaxnimate


def asset_data(asset):
    if asset["e"]:
        m = re.match("data:[^/]+/([^;,]+);base64,(.*)", asset["p"])
        if not m:
            return None, None
        return m.group(1), base64.b64decode(m.group(2))

    path = os.path.join(asset["u"], asset["p"])
    if not os.path.isfile(path):
        return None, None

    with open(path, "rb") as imgfile:
        return os.path.splitext(path)[1][1:], imgfile.read()


def save_dotlottie(window, document, comp, file, fname, import_export, settings):
    files = {}

    # Saving document loaded from a dotlottie file (Ctrl+S).
    settings = settings or {
        "version": "2",
        "append": False,
        "id": document.metadata["animation_id"],
        "pack_assets": False
    }

    version = settings["version"]
    if settings["append"]:
        with zipfile.ZipFile(fname, "r") as zf:
            with zf.open("manifest.json") as manifest:
                meta = json.load(manifest)

            if version == "1":
                meta["custom"].update(document.metadata)

            for name in zf.namelist():
                if name != "manifest.json":
                    files[name] = zf.read(name)
    else:
        meta = {
            "version": version,
            "generator": "Glaxnimate " + glaxnimate.__version__,
            "animations": [],
            "custom": document.metadata,
            "author": document.info.author
        }

    # Don't save redundant metadata.
    meta["custom"].pop("animation_id", None)

    if version == "2":
        anim_dir = "a"
        img_dir = "i"
    elif version == "1":
        anim_dir = "animations"
        img_dir = "images"

    id = settings["id"]
    if not id:
        if document.main.name:
            idok = string.ascii_letters + string.digits + "_-"
            id = "".join(filter(lambda x: x in idok, document.main.name.replace(" ", "_")))
        if not id:
            id = "animation_%s" % len(meta["animations"])

    meta["animations"].append({
        "id": id
    })


    direction = ImportExport.Direction.Export
    lottie_str = glaxnimate.io.registry.from_slug("lottie", direction).save(comp)
    lottie_dict = json.loads(lottie_str)

    if settings["pack_assets"]:
        image_no = 0
        for asset in lottie_dict.get("assets", []):
            if "e" not in asset or "p" not in asset:
                continue

            ext, data = asset_data(asset)
            if not ext:
                continue

            while True:
                basename = "image_%s.%s" % (image_no, ext)
                img_path = "%s/%s" % (img_dir, basename)
                image_no += 1
                if img_path not in files:
                    break

            files[img_path] = data
            asset["u"] = img_dir
            asset["p"] = basename
            asset["e"] = 0

    files["manifest.json"] = json.dumps(meta)
    files["%s/%s.json" % (anim_dir, id)] = json.dumps(lottie_dict)

    with open(fname, "wb") as fd:
        with zipfile.ZipFile(fd, "w") as zf:
            for name, data in files.items():
                zf.writestr(name, data)


def add_image_asset(asset, img):
    format = (img.format or "png").lower()
    output = io.BytesIO()
    img.save(output, format=format)

    asset["u"] = ""
    asset["p"] = ""
    asset["w"], asset["h"] = img.size
    asset["p"] = "data:image/%s;base64,%s" % (
        format,
        base64.b64encode(output.getvalue()).decode("ascii")
    )
    asset["e"] = 1


def download_image(url):
    req = urllib.request.Request(
        url,
        headers={'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64; rv:148.0) Gecko/20100101 Firefox/148.0'}
    )
    try:
        with urllib.request.urlopen(req) as res:
            return Image.open(io.BytesIO(res.read()))
    except:
        print(f"Failed to download asset: {url}")
        return None


def open_dotlottie(window, document, file, fname, import_export, settings):
    file.open("rb")
    with zipfile.ZipFile(file, "r") as lottie_zip:
        with lottie_zip.open("manifest.json") as manifest:
            meta = json.load(manifest)
            version = meta["version"]

        animations = {}
        ids = {}
        for anim in meta["animations"]:
            anim_id = anim["id"]
            if version == "1":
                animation_json = lottie_zip.getinfo("animations/%s.json" % anim_id)
            else:
                # 2 or later
                animation_json = lottie_zip.getinfo("a/%s.json" % anim_id)

            with lottie_zip.open(animation_json) as animfile:
                lottie = json.load(animfile)

            animations[anim_id] = lottie
            ids[lottie.get("nm", anim_id)] = anim_id

        chosen_id = None
        if len(meta["animations"]) > 1:
            chosen_id = window.choose_option("Animation", ids, "Open dotLottie")
        if chosen_id is None:
            chosen_id = meta["animations"][0]["id"]

        lottie = animations[chosen_id]

        for asset in lottie.get("assets", []):
            if "layers" not in asset:
                embedded = asset["e"] == 1
                if not embedded:
                    asset_fname = os.path.join(asset["u"], asset["p"])
                    if asset_fname.startswith("/"):
                        asset_fname = asset_fname[1:]

                    if asset_fname in lottie_zip.namelist():
                        with lottie_zip.open(asset_fname) as asset_file:
                            img = Image.open(asset_file)
                            add_image_asset(asset, img)

        direction = ImportExport.Direction.Import
        glaxnimate.io.registry.from_slug("lottie", direction).load(document, json.dumps(lottie).encode("utf-8"))

        if version == "1":
            custom_meta = meta.get("custom", {})
            if "author" in meta:
                custom_meta["author"] = meta["author"]
            if "revision" in meta:
                custom_meta["revision"] = meta["revision"]
            custom_meta["animation_id"] = chosen_id
            document.metadata = custom_meta

