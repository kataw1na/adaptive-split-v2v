#!/usr/bin/env fish
# proto/split.proto'dan Go ve Python kodunu uretir.
cd (dirname (status filename))/..
protoc -I proto \
    --go_out=. --go_opt=module=bitirme \
    --go-grpc_out=. --go-grpc_opt=module=bitirme \
    proto/split.proto; or exit 1
python -m grpc_tools.protoc -I proto \
    --python_out=proto --grpc_python_out=proto \
    proto/split.proto; or exit 1
echo "Uretildi: proto/splitpb/*.go, proto/split_pb2*.py"
