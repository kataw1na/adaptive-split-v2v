"""CARLA baglantisi ve Town03 katmanli yukleme icin ortak yardimcilar."""
import time

import carla

LAYERS = [
    carla.MapLayer.Ground, carla.MapLayer.Walls, carla.MapLayer.Buildings,
    carla.MapLayer.Decals, carla.MapLayer.StreetLights, carla.MapLayer.Props,
    carla.MapLayer.Foliage,
]


def connect(host="localhost", port=2000, timeout=120.0, wait_s=120):
    """Sunucu hazir olana kadar bekler, sonra baglanir."""
    client = carla.Client(host, port)
    client.set_timeout(5.0)
    deadline = time.time() + wait_s
    while True:
        try:
            client.get_server_version()
            break
        except RuntimeError:
            if time.time() > deadline:
                raise
            time.sleep(2.0)
    client.set_timeout(timeout)
    return client


def load_town03(client, layers=LAYERS):
    """Town03 dogrudan yuklenince cokuyor: once bos yukle, katmanlari tek tek ekle.
    Harita zaten yukluyse yeniden yuklemez."""
    world = client.get_world()
    if world.get_map().name.endswith("Town03_Opt"):
        return world
    world = client.load_world("Town03_Opt", map_layers=carla.MapLayer.NONE)
    for layer in layers:
        world.load_map_layer(layer)
        time.sleep(2.0)
    return world
