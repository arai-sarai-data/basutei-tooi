"""バス停も駅も遠い人：国土数値情報の「バス停留所」「鉄道（駅）」「500mメッシュ別将来推計人口」から、
近くにバス停（500m）も駅（1km）もない場所に住む65歳以上の人数を市区町村ごとに数える。"""
import io
import re
from collections import defaultdict

import numpy as np
import shapefile  # pyshp
from scipy.spatial import cKDTree

from lib import oc

KSJ = "https://nlftp.mlit.go.jp/ksj/gml/"
P11_PAGE = KSJ + "datalist/KsjTmplt-P11-2022.html"
MESH_PAGE = KSJ + "datalist/KsjTmplt-mesh500h30.html"
N02_PAGES = [KSJ + "datalist/KsjTmplt-N02-%s.html" % v for v in ("2024", "2023", "v3_1", "v3_0")]
CODE_PAGE = "https://www.soumu.go.jp/denshijiti/code.html"
BUS_M, RAIL_M = 500, 1000


def zip_urls(page, pattern):
    html = oc.decode(oc.get(page))
    found = []
    for m in re.finditer(r"""['"]([^'"]*?%s)['"]""" % pattern, html):
        u = m.group(1)
        if not u.startswith("http"):
            u = "https://nlftp.mlit.go.jp" + (u if u.startswith("/") else "/ksj/gml/" + u.lstrip("./"))
        if u not in found:
            found.append(u)
    return found


def read_shp(zbytes, contains=""):
    files = oc.unzip(zbytes)
    shp = [k for k in files if k.lower().endswith(".shp") and contains in k]
    oc.check(shp, "ZIP内にシェープファイルがありません(%s)" % contains)
    base = shp[0][:-4]
    def f(ext):
        for k in files:
            if k.lower() == (base + ext).lower():
                return io.BytesIO(files[k])
    enc = "cp932"
    cpg = f(".cpg")
    if cpg is not None and b"UTF" in cpg.getvalue().upper():
        enc = "utf-8"
    return shapefile.Reader(shp=f(".shp"), dbf=f(".dbf"), shx=f(".shx"), encoding=enc)


def xy(lat, lon):
    lat = np.asarray(lat, float); lon = np.asarray(lon, float)
    return np.c_[lon * 111.32 * np.cos(np.radians(36.0)) * 1000, lat * 110.57 * 1000]


def city_names():
    import openpyxl
    for u in oc.links(CODE_PAGE, r"\.xlsx?$"):
        try:
            wb = openpyxl.load_workbook(io.BytesIO(oc.get(u)), read_only=True, data_only=True)
        except Exception:
            continue
        names = {}
        for r in (row for ws in wb.worksheets for row in ws.iter_rows(values_only=True)):
            if r and r[0] and re.fullmatch(r"\d{6}", str(r[0]).strip()) and r[1] and len(r) > 2 and r[2]:
                names[str(r[0])[:5]] = str(r[1]) + str(r[2])
        if len(names) > 1500:
            return names
    raise oc.DataError("全国地方公共団体コードの表が見つかりません")


def run():
    # 駅（全国1ファイル）
    st = None
    for p in N02_PAGES:
        try:
            u = zip_urls(p, r"N02-\d\d_GML\.zip")
        except oc.DataError:
            continue
        if u:
            st = u[0]; break
    zb = None
    cands = ([st] if st else []) + [KSJ + "data/N02/N02-%02d/N02-%02d_GML.zip" % (y, y) for y in range(25, 19, -1)]
    for st in cands:
        try:
            zb = oc.get(st, timeout=600, retries=1)
            break
        except oc.DataError:
            continue
    oc.check(zb, "鉄道データのZIPが見つかりません")
    r = read_shp(zb, "Station")
    pts = []
    for s in r.iterShapes():
        a = np.asarray(s.points)
        if len(a):
            pts.append(a.mean(axis=0))
    oc.check(len(pts) > 9000, "駅の数が少なすぎます(%d)" % len(pts))
    pts = np.asarray(pts)
    rail = cKDTree(xy(pts[:, 1], pts[:, 0]))

    bus_urls = {re.search(r"_(\d\d)_SHP", u).group(1): u for u in zip_urls(P11_PAGE, r"P11-22_\d\d_SHP\.zip")}
    mesh_urls = {re.search(r"_(\d\d)\.zip", u).group(1): u for u in zip_urls(MESH_PAGE, r"500m_mesh_suikei_2018_shape_\d\d\.zip")}
    for i in range(1, 48):
        k = "%02d" % i
        bus_urls.setdefault(k, KSJ + "data/P11/P11-22/P11-22_%s_SHP.zip" % k)
        mesh_urls.setdefault(k, KSJ + "data/mesh500h30/500m_mesh_suikei_2018_shape_%s.zip" % k)

    city = defaultdict(lambda: {"p65": 0.0, "far65": 0.0, "far75": 0.0, "pop": 0.0})
    geo = {}
    nbus = 0
    for i in range(1, 48):
        k = "%02d" % i
        br = read_shp(oc.get(bus_urls[k], timeout=600))
        bp = np.asarray([s.points[0] for s in br.iterShapes() if s.points])
        nbus += len(bp)
        bus = cKDTree(xy(bp[:, 1], bp[:, 0]))
        mr = read_shp(oc.get(mesh_urls[k], timeout=600))
        fields = [f[0] for f in mr.fields[1:]]
        for need in ("SHICODE", "PTN_2020", "PTC_2020", "PTD_2020"):
            oc.check(need in fields, "メッシュ人口に %s がありません" % need)
        cen, rec = [], []
        for sr in mr.iterShapeRecords():
            bb = sr.shape.bbox
            cen.append(((bb[1] + bb[3]) / 2, (bb[0] + bb[2]) / 2))
            rec.append(sr.record.as_dict())
        cen = np.asarray(cen)
        P = xy(cen[:, 0], cen[:, 1])
        db, _ = bus.query(P, k=1)
        dr, _ = rail.query(P, k=1)
        far = (db > BUS_M) & (dr > RAIL_M)
        hot = []
        for j, rc in enumerate(rec):
            code = "%05d" % int(rc["SHICODE"] or 0)
            p65 = float(rc["PTC_2020"] or 0); p75 = float(rc["PTD_2020"] or 0)
            c = city[code]
            c["p65"] += p65; c["pop"] += float(rc["PTN_2020"] or 0)
            if far[j]:
                c["far65"] += p65; c["far75"] += p75
                if p65 >= 20:
                    hot.append([round(cen[j, 0], 4), round(cen[j, 1], 4), p65, "65歳以上 約%d人" % p65,
                                "最寄りバス停 %.1fkm / 最寄り駅 %.1fkm" % (db[j] / 1000, dr[j] / 1000)])
        hot.sort(key=lambda x: -x[2])
        geo["p" + k] = {"label": oc.PREF[i - 1], "points": hot[:1500]}
        oc.log(k, oc.PREF[i - 1], "bus", len(bp), "mesh", len(rec), "far", int(far.sum()))
    oc.check(nbus > 150000, "バス停の数が少なすぎます(%d)" % nbus)

    names = city_names()
    rows = []
    for code, c in city.items():
        if c["p65"] < 300 or code == "00000":
            continue
        rows.append({"city": names.get(code, code), "pref": oc.pref_name(code), "far65": c["far65"], "far75": c["far75"],
                     "share": c["far65"] / c["p65"], "p65": c["p65"]})
    meth = ("500mメッシュ（約500m四方）ごとの2020年の推計人口（国土数値情報、2018年推計）を使い、メッシュの中心から"
            "最も近いバス停が%dm超、かつ最も近い駅が%dm超のメッシュに住む人を数えました。距離は直線距離です。"
            "バス停の運行本数（1日1本など）は考慮していないため、実際に使えるバスはもっと少ない可能性があります。"
            "デマンド交通・乗合タクシーは含みません。" % (BUS_M, RAIL_M))
    cols = [{"key": "city", "label": "市区町村"},
            {"key": "share", "label": "65歳以上のうち該当する割合", "type": "num", "fmt": "pct", "bar": True},
            {"key": "far65", "label": "該当する65歳以上（推計）", "type": "num"},
            {"key": "far75", "label": "うち75歳以上", "type": "num"},
            {"key": "p65", "label": "65歳以上人口", "type": "num"}]
    by_share = sorted(rows, key=lambda x: -x["share"])
    by_n = sorted(rows, key=lambda x: -x["far65"])
    R = [{"id": "share", "tab": "割合", "title": "バス停も駅も遠い高齢者の割合が高い市区町村",
          "desc": "65歳以上の住民のうち、近くにバス停（%dm）も駅（%dkm）もない場所に住む人の割合。" % (BUS_M, RAIL_M // 1000),
          "rows": by_share, "columns": cols, "method": meth, "trend": oc.trend(by_share, "pref", 50, "市区町村", "市区町村"),
          "share_label": "city", "share_value": "share"},
         {"id": "count", "tab": "人数", "title": "バス停も駅も遠い高齢者が多い市区町村",
          "desc": "該当する65歳以上の推計人数が多い順。", "rows": by_n, "columns": cols, "method": meth,
          "trend": oc.trend(by_n, "pref", 50, "市区町村", "市区町村"), "share_label": "city", "share_value": "far65"}]
    tot65 = sum(c["p65"] for c in city.values()); far = sum(c["far65"] for c in city.values())
    meta = {"data_period": "人口：2020年推計 / バス停：2022年度 / 駅：最新",
            "stats": [{"label": "バス停も駅も遠い65歳以上（推計）", "value": far / 10000, "unit": "万人"},
                      {"label": "65歳以上に占める割合", "value": far / tot65, "fmt": "pct"},
                      {"label": "数えたバス停", "value": nbus, "unit": "か所"}],
            "sources": [{"name": "国土数値情報（バス停留所データ）", "org": "国土交通省", "url": P11_PAGE, "license": "CC BY 4.0"},
                        {"name": "国土数値情報（鉄道データ）", "org": "国土交通省", "url": st, "license": "CC BY 4.0"},
                        {"name": "国土数値情報（500mメッシュ別将来推計人口 H30国政局推計）", "org": "国土交通省", "url": MESH_PAGE,
                         "license": "CC BY 4.0"},
                        {"name": "全国地方公共団体コード", "org": "総務省", "url": CODE_PAGE, "license": "公共データ利用規約"}]}
    oc.write(meta, R, geo=geo)


if __name__ == "__main__":
    oc.main(run)
