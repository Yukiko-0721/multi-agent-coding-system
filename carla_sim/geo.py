"""经纬度与局部东/北坐标的换算。

与 V-Pilot python-carla 提示词中固定的公式保持一致：
x_east  = (lon - lon0) * 111320 * cos(radians(lat0))
y_north = (lat - lat0)  * 110540
"""
import math

MOCK_ORIGIN = {"lat": 31.2304, "lon": 121.4737}
METERS_PER_DEG_LAT = 110540.0
METERS_PER_DEG_LON_EQUATOR = 111320.0


def to_local_xy(lat: float, lon: float, origin: dict) -> tuple[float, float]:
    """把经纬度转换为相对 origin 的局部坐标 (x_east, y_north)，单位米。"""
    lat0 = float(origin["lat"])
    lon0 = float(origin["lon"])
    x_east = (float(lon) - lon0) * METERS_PER_DEG_LON_EQUATOR * math.cos(math.radians(lat0))
    y_north = (float(lat) - lat0) * METERS_PER_DEG_LAT
    return x_east, y_north


def from_local_xy(x: float, y: float, origin: dict) -> dict:
    """把局部坐标 (x_east, y_north) 转回 {"lat", "lon"}。"""
    lat0 = float(origin["lat"])
    lon0 = float(origin["lon"])
    cos_lat = math.cos(math.radians(lat0))
    if cos_lat == 0.0:
        lon = lon0
    else:
        lon = lon0 + float(x) / (METERS_PER_DEG_LON_EQUATOR * cos_lat)
    lat = lat0 + float(y) / METERS_PER_DEG_LAT
    return {"lat": lat, "lon": lon}
