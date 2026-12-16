"""One-time enrollment of this Mac with its already paired robot over USB."""
import hmac
import os
import re
import tempfile
from urllib.parse import parse_qs,urlsplit
from app import usb_robot, wifi_robot

def enroll():
    serial = usb_robot.paired_serial()
    if not serial:
        raise SystemExit("请用 USB 连接已配对的悟空并打开桥接页")
    _,pin,token = wifi_robot.pairing()
    def read(path):
        return usb_robot.run(usb_robot.adb, "-s", serial, "exec-out", "run-as",
                             "com.ubtrobot.mini.sdkdemo", "cat", path)
    record = parse_qs(urlsplit(read("files/study-pairing")).query)
    if not (hmac.compare_digest(pin, record["pin"][0]) and hmac.compare_digest(token, record["token"][0])):
        raise SystemExit("有线和无线配对记录不一致")
    key = read("no_backup/writing-camera-key")
    if not re.fullmatch("[0-9a-f]{64}",key):
        raise SystemExit("无线摄像头尚未就绪")
    target = wifi_robot.camera_key_file(pin)
    with tempfile.NamedTemporaryFile(dir=target.parent, mode="w", delete=False) as tmp:
        tmp.write(key)
    os.replace(tmp.name, target)
    print("无线摄像头已配对")
if __name__ == "__main__":
    enroll()
