#!/usr/bin/env fish
# CARLA sunucusunu ekransiz baslatir. Durdurmak icin: docker stop carla
docker run -d --rm --name carla \
    --gpus all --net=host \
    -e NVIDIA_DRIVER_CAPABILITIES=all \
    -v /usr/share/vulkan/icd.d/nvidia_icd.json:/usr/share/vulkan/icd.d/nvidia_icd.json:ro \
    carlasim/carla:0.9.16 \
    bash CarlaUE4.sh -RenderOffScreen -quality-level=Low -nosound
echo "Log icin: docker logs -f carla"
