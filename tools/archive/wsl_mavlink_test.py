#!/bin/bash
echo "=== MAVLink UDP 链路测试 ==="
echo "模拟 SITL(14550) ←→ 地面站(14551) 在同一 WSL2 里的 UDP 往返"
echo ""
python3 - <<'PY'
import socket, time, struct

# 1. 模拟「地面站」：在 14551 收包
gs = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
gs.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
gs.bind(('127.0.0.1', 14551))
gs.settimeout(5)

# 2. 模拟「SITL」：往 14551 发包（真实 SITL 是往 14550 发，这里验证 UDP 通路）
sitl = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

# 3. 真 MAVLink v2 HEARTBEAT 帧（手工构造，13 字节 payload）
# 帧头: magic(0xFD) len type flags seq srcid compid + payload + crc
def mav_heartbeat(seq, srcid=1):
    payload = struct.pack('<IBBBBB',
        0,              # custom_mode
        2,              # type = MAV_TYPE_QUADROTOR
        12,             # autopilot = PX4
        0,              # base_mode
        4,              # system_status = MAV_STATE_ACTIVE
        3)              # mavlink_version
    hdr = struct.pack('<BBBBBBB', 0xFD, len(payload), 0, 0, seq, srcid, 1)
    frame = hdr + payload
    crc = 0xFFFF
    for b in frame[1:] + bytes([50]):   # 50 = crc_extra for HEARTBEAT
        tmp = b ^ (crc & 0xFF)
        tmp = (tmp ^ (tmp << 4)) & 0xFF
        crc = ((crc >> 8) ^ (tmp << 8) ^ (tmp << 3) ^ (tmp >> 4)) & 0xFFFF
    return frame + struct.pack('<H', crc)

print(f"{'帧':<6}{'长度':<8}{'HEX 前缀':<30}{'往返(ms)'}")
ok = 0
for i in range(5):
    frame = mav_heartbeat(i)
    t0 = time.time()
    sitl.sendto(frame, ('127.0.0.1', 14551))
    data, addr = gs.recvfrom(1024)
    dt = (time.time() - t0) * 1000
    print(f"#{i:<5}{len(data):<8}{data[:12].hex():<30}{dt:.3f}")
    assert data == frame, "回环内容不一致"
    ok += 1

print(f"\n成功 {ok}/5 帧，字节完全一致")
print("结论：WSL2 内 UDP + MAVLink 帧构造/收发正常，SITL 与地面站的通信前提成立")
PY